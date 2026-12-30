<?php

declare(strict_types=1);

namespace App\Services;

use App\Models\PgpRecord;
use App\Models\ResearchRecord;
use App\Support\Pulse;
use App\Support\StatsCache;
use Illuminate\Database\Query\Builder;
use Illuminate\Pagination\LengthAwarePaginator;
use Illuminate\Support\Facades\DB;

class RepairOutcomes
{
    public const STATUSES = ['all' => 'Все', 'ok' => 'Успешно', 'wait' => 'Ожидание', 'bad' => 'Повторный брак', 'check' => 'Нужна сверка'];

    private const SLOTS = ['comm_module' => 'manet_number', 'cross3' => 'cross3_number', 'camera_bracket' => 'bracket_serial', 'frame' => 'frame_serial'];

    public function __construct(private readonly StatsService $stats, private readonly SectionContext $sections) {}

    private static function key(?string $value): string
    {
        return mb_strtolower(trim((string) $value));
    }

    /** Дата проверки задаётся отдельно. Время ввода уточняет порядок только в день проверки. */
    private static function time(object $row): string
    {
        $day = substr($row->record_date, 0, 10);

        return str_starts_with((string) $row->created_at, $day) ? $row->created_at : $day;
    }

    /** @return array{counts: array<string,int>, rows: LengthAwarePaginator, selected: ?object, history: array} */
    public function journal(string $search, string $status, int $page, ?int $id): array
    {
        Pulse::flushDirty();
        $key = 'repair-outcomes.v4.'.$this->sections->cacheKey().'.'.Pulse::version('stats');
        $results = StatsCache::remember($key, 60, fn () => $this->resolve());
        $search = self::key($search);
        $counts = array_fill_keys(array_keys(self::STATUSES), 0);
        $matched = [];
        $offset = ($page - 1) * 20;
        $authors = DB::table('research_repair_items as i')
            ->join('users as u', 'u.id', '=', 'i.repaired_by')
            ->leftJoin('employees as e', 'e.user_id', '=', 'u.id')
            ->selectRaw('i.research_record_id, GROUP_CONCAT(DISTINCT COALESCE(e.short_name, u.name)) AS names')
            ->groupBy('i.research_record_id');
        $query = $this->researches()->where('repair_status', 'conveyor')
            ->leftJoinSub($authors, 'a', 'a.research_record_id', '=', 'r.id')
            ->select('r.id', 'category', 'module_serial', 'record_date', 'names')
            ->orderByDesc('record_date')->orderByDesc('r.id');
        foreach ($query->cursor() as $row) {
            $result = $results[$row->id] ?? [];
            $row->status = $result['status'] ?? 'check';
            $row->board = $result['board'] ?? null;
            if ($search !== '' && ! str_contains(self::key("$row->category $row->module_serial $row->names $row->board №$row->id"), $search)) {
                continue;
            }
            $counts['all']++;
            $counts[$row->status]++;
            if (($status === 'all' || $status === $row->status) && $counts[$status] > $offset && count($matched) < 20) {
                $matched[] = $row;
            }
        }
        $rows = new LengthAwarePaginator($matched, $counts[$status], 20, $page, [
            'path' => route('repair-outcomes.index'), 'query' => ['q' => $search, 'status' => $status],
        ]);
        $selected = $rows->getCollection()->firstWhere('id', $id) ?? $rows->getCollection()->first();
        $history = $selected ? $this->history($selected->id, $results[$selected->id] ?? []) : [];

        return compact('counts', 'rows', 'selected', 'history');
    }

    private function researches(): Builder
    {
        return DB::table('research_records as r')->whereNull('pgp_record_id')
            ->where(fn ($q) => $q->whereNull('category')->orWhere('category', '<>', config('sheets.map.pgp.title')));
    }

    /** Один цикл на исследование, даже если в нём несколько операций. */
    private function resolve(): array
    {
        $categories = ['моторама' => 'frame', 'моторама с аппаратурой' => 'frame'];
        foreach (array_keys(self::SLOTS) as $slug) {
            if ($slug !== 'frame') {
                $categories[self::key(config("sheets.map.$slug.title"))] = $slug;
            }
        }
        $categories[self::key(config('sheets.map.night_camera_assembly.title'))] = 'night_camera_assembly';
        $repairs = DB::table('research_repair_items')->groupBy('research_record_id')
            ->selectRaw('research_record_id, MAX(COALESCE(repaired_at, created_at)) AS repaired');
        $records = $this->researches()->leftJoinSub($repairs, 'i', 'i.research_record_id', '=', 'r.id')
            ->select('r.id', 'category', 'module_serial', 'record_date', 'created_at', 'repair_status', 'repair_action', 'repaired');
        $events = [];
        foreach ($records->cursor() as $r) {
            $slug = $categories[self::key($r->category)] ?? null;
            $serial = self::key($r->module_serial);
            if (! $slug || in_array($serial, ['', '-', '—', 'б/н', 'нет', '0'], true)) {
                continue;
            }
            $events[$slug][$serial][] = [self::time($r), 'research', $r->id];
            if ($r->repair_status === 'conveyor' && ($r->repaired || $r->repair_action)) {
                $events[$slug][$serial][] = [max(substr($r->record_date, 0, 10), $r->repaired ?: self::time($r)), 'sent', $r->id];
            }
        }
        $this->addChecks($events);
        $out = [];
        foreach ($events as $slug => $units) {
            foreach ($units as $timeline) {
                $this->evaluate($timeline, $slug, $out);
            }
        }

        return $out;
    }

    private function addChecks(array &$events): void
    {
        $mounts = [];
        foreach (['comm_module', 'cross3', 'camera_bracket', 'night_camera_assembly'] as $slug) {
            if (empty($events[$slug]) && ($slug !== 'camera_bracket' || empty($events['night_camera_assembly']))) {
                continue;
            }
            $cfg = config("sheets.map.$slug");
            $field = $slug === 'night_camera_assembly' ? 'camera_serial' : 'serial_number';
            $rule = $this->stats->defectSql($cfg)['defect'];
            $query = $cfg['model']::query()->toBase()->select('id', 'record_date', 'created_at', $field)
                ->selectRaw("CASE WHEN {$rule['sql']} THEN 1 ELSE 0 END AS bad", $rule['bindings']);
            if ($slug === 'camera_bracket') {
                $query->addSelect('camera_serial')->orderBy('record_date')->orderBy('created_at')->orderBy('id');
            }
            foreach ($query->cursor() as $row) {
                $serial = self::key($row->$field);
                if ($slug === 'camera_bracket' && $serial !== '' && ! empty($events['night_camera_assembly'])) {
                    $mounts[] = [self::time($row), $serial, self::key($row->camera_serial), $row->id];
                }
                if (isset($events[$slug][$serial])) {
                    $events[$slug][$serial][] = [self::time($row), $row->bad ? 'bad' : 'tested', $row->id];
                }
            }
        }
        $this->addBoards($events, $mounts);
    }

    private function addBoards(array &$events, array $mounts): void
    {
        $position = 0;
        $pending = [];
        $cameras = $brackets = [];
        $boards = PgpRecord::query()->toBase()->select('id', 'record_date', 'created_at', 'board_number', 'fuselage_number', 'status', ...array_values(self::SLOTS))
            ->orderBy('record_date')->orderBy('created_at')->orderBy('id');
        foreach ($boards->cursor() as $board) {
            $time = self::time($board);
            $fuselage = self::key($board->fuselage_number);
            $event = [$time, $board->status === 'Сдан' ? 'passed' : 'board', $board->id,
                'board' => $board->board_number, 'fuselage' => $fuselage];
            foreach (self::SLOTS as $slug => $field) {
                $serial = self::key($board->$field);
                $previous = $pending[$fuselage][$slug] ?? null;
                if ($previous !== null && $board->status === 'Сдан' && $previous !== $serial) {
                    $events[$slug][$previous][] = [1 => 'changed'] + $event;
                }
                if (isset($events[$slug][$serial])) {
                    $events[$slug][$serial][] = $event;
                    if ($fuselage !== '' && $board->status !== 'Сдан') {
                        $pending[$fuselage][$slug] = $serial;
                    }
                }
            }
            if ($board->status === 'Сдан') {
                unset($pending[$fuselage]);
            }
            // Состав кронштейна на дату ПГП, с учётом перестановки камеры.
            while (isset($mounts[$position]) && $mounts[$position][0] <= $time) {
                [$at, $bracket, $camera, $mount] = $mounts[$position++];
                if (isset($brackets[$camera])) {
                    unset($cameras[$brackets[$camera]]);
                }
                if (isset($cameras[$bracket])) {
                    unset($brackets[$cameras[$bracket][0]]);
                }
                $cameras[$bracket] = [$camera, $mount, $at];
                if ($camera !== '') {
                    $brackets[$camera] = $bracket;
                }
            }
            $pair = $cameras[self::key($board->bracket_serial)] ?? null;
            if ($pair && isset($events['night_camera_assembly'][$pair[0]])) {
                $events['night_camera_assembly'][$pair[0]][] = $event + ['mount' => $pair[1], 'mountedAt' => $pair[2]];
            }
        }
    }

    /** Первое подтверждение закрывает цикл. Брак борта не является браком каждого узла. */
    private function evaluate(array $timeline, string $slug, array &$out): void
    {
        $order = ['research' => 0, 'sent' => 1, 'bad' => 2, 'tested' => 3, 'board' => 4, 'changed' => 5, 'passed' => 6];
        usort($timeline, static fn (array $a, array $b): int => ($a[0] <=> $b[0]) ?: ($order[$a[1]] <=> $order[$b[1]]) ?: ($a[2] <=> $b[2]));
        $active = null;
        $lastStart = null;
        foreach ($timeline as $event) {
            [$at, $kind, $id] = $event;
            if ($kind === 'sent') {
                if ($active !== null) {
                    $out[$active]['status'] = 'check';
                    $out[$active]['reason'] = 'Есть пересекающиеся ремонты одного узла.';
                }
                if ($lastStart === $at) {
                    $out[$id] = ['status' => 'check', 'reason' => 'Одновременно отмечено несколько ремонтов одного узла.'];
                    $active = null;

                    continue;
                }
                $active = $id;
                $lastStart = $at;
                $out[$id] = ['status' => 'wait'];

                continue;
            }
            if ($active === null || ($active === $id && $kind === 'research')) {
                continue;
            }
            $result = &$out[$active];
            $firstStep = $event['mountedAt'] ?? $at;
            $ambiguous = $firstStep <= $lastStart || ($event['mountedAt'] ?? null) === $at
                || (strlen($lastStart) === 10 && str_starts_with($firstStep, $lastStart));
            if ($kind === 'research' || $ambiguous) {
                $result['status'] = 'check';
                $result['reason'] = $kind === 'research' ? "Есть новое исследование №$id. Исход предыдущего ремонта не подтверждён." : 'Не подтверждён порядок ремонта, сборки и проверки.';
                $active = null;
            } elseif ($kind === 'changed') {
                if (($result['fuselage'] ?? null) === $event['fuselage']) {
                    $result['status'] = 'check';
                    $result['reason'] = 'При сдаче борта серийный номер узла изменился или отсутствует.';
                    $result['events'][] = ['pgp', $id, 'changed'];
                }
            } elseif ($kind === 'tested' || $kind === 'bad') {
                $result['events'][] = [$slug, $id, $kind];
                if ($kind === 'bad') {
                    $result['status'] = 'bad';
                    unset($result['reason']);
                    $active = null;
                }
            } else {
                $result['fuselage'] = $event['fuselage'];
                $result['board'] = $event['board'];
                if (isset($event['mount']) && ($result['mount'] ?? null) !== $event['mount']) {
                    $result['mount'] = $event['mount'];
                    $result['events'][] = ['camera_bracket', $event['mount'], 'mount'];
                }
                $result['events'][] = ['pgp', $id, $kind];
                if ($kind === 'passed') {
                    $result['status'] = 'ok';
                    unset($result['reason']);
                    $active = null;
                }
            }
            unset($result);
        }
    }

    private function history(int $id, array $result): array
    {
        $research = ResearchRecord::with('repairItems')->findOrFail($id);
        $events = [];
        $ids = $records = [];
        foreach ($result['events'] ?? [] as [$slug, $recordId]) {
            $ids[$slug][] = $recordId;
        }
        foreach ($ids as $slug => $keys) {
            $records[$slug] = config("sheets.map.$slug.model")::findMany($keys)->keyBy('id');
        }
        foreach ($result['events'] ?? [] as [$slug, $recordId, $kind]) {
            $record = $records[$slug]->get($recordId);
            if (! $record) {
                continue;
            }
            $title = match ($kind) {
                'bad' => 'Повторная проверка: брак',
                'tested' => 'Проверка узла без брака',
                'mount' => 'Кронштейн '.$record->serial_number,
                'changed' => 'ПГП: состав изменился · борт '.($record->board_number ?: 'без номера'),
                default => 'ПГП: '.$record->status.' · борт '.($record->board_number ?: 'без номера'),
            };
            $events[] = ['date' => $record->record_date->format('d.m.Y'), 'title' => $title, 'slug' => $slug, 'id' => $record->id,
                'note' => $slug === 'pgp' ? $record->defect_reason : $record->fault_code];
        }
        $reason = $result['reason'] ?? match ($result['status'] ?? 'check') {
            'ok' => 'Борт с этим узлом сдан на ПГП. Ремонт засчитан один раз.',
            'bad' => 'На повторной проверке зафиксирован брак именно этого узла.',
            'wait' => isset($result['fuselage']) ? 'Борт не сдан. Отказ этого узла не подтверждён.' : 'Ждём сдачи борта с этим серийным номером.',
            default => 'Проверьте категорию, серийный номер и сведения о ремонте. Для части узлов в ПГП нет отдельного номера.',
        };

        return compact('research', 'events', 'reason');
    }
}
