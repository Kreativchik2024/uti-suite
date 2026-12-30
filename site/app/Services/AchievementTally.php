<?php

namespace App\Services;

use App\Models\Employee;
use App\Support\ImportedRecords;
use App\Support\PgpKey;
use App\Support\WorkerNames;
use Carbon\Carbon;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\DB;

/**
 * Выработка сотрудников за период для достижений — по дате записи (record_date).
 *
 * - Загруженное из файлов (App\Support\ImportedRecords) не участвует.
 * - Выработка — как в статистике исполнителя: всё количество каждой проверки, включая брак.
 * - Норма в изделиях считается отдельно: количество делится между исполнителями, номер один раз в день.
 * - Брак — по правилу статистики (StatsService::defectSql); на ПГП найденный брак — заслуга, а не вина проверяющего.
 */
class AchievementTally
{
    private const WORKERS = ['worker1', 'worker2', 'worker3', 'worker4', 'worker5'];

    private const SERIALS = ['serial_number', 'camera_serial', 'mac_address'];

    /** @var array<string, int>|null ключ ФИО => id сотрудника, которому можно выдавать достижения */
    private ?array $people = null;

    private ?WorkerNames $names = null;

    /** @var array<string, list<string>> значение поля => ключи исполнителей */
    private array $parsed = [];

    public function __construct(private StatsService $stats) {}

    /** Вкладки, по которым считаются достижения: [slug => cfg]. */
    public static function sheets(): array
    {
        $skip = config('achievements.skip_sheets', []);

        return array_filter(config('sheets.map', []),
            fn ($cfg, $slug) => ! empty($cfg['model']) && ! in_array($slug, $skip, true), ARRAY_FILTER_USE_BOTH);
    }

    /**
     * @return array<int, array> id сотрудника => [
     *                           sheets => [slug => [items, operations, days => [дата => [units, items, operations, defects?]]]], records, defects,
     *                           first, passed, recheck, found, repaired, repair_days, streak,
     *                           partners => [id напарника => общих записей], notes => [хеш подробного примечания => true]]
     */
    public function build(?Carbon $from, Carbon $to, bool $useDaily = false): array
    {
        $this->loadPeople();
        $out = [];
        $sheets = self::sheets();
        $ready = $useDaily ? StatsDaily::ready($sheets) : [];
        foreach ($sheets as $slug => $cfg) {
            if (isset($ready[$slug])) {
                self::mergeSheet($out, $slug, $this->dailyPeriod($slug, $from, $to));
            } else {
                $this->addSheet($out, $slug, $cfg, $from, $to);
            }
        }
        $this->addRepairs($out, $from, $to);

        return $out;
    }

    /** Кеш по вкладкам — только для текущих рейтингов. */
    public function live(Carbon $from, Carbon $to): array
    {
        $this->loadPeople();
        $sheets = self::sheets();
        $ready = StatsDaily::ready($sheets);
        $versions = Cache::many(array_map(self::revisionKey(...), array_column($sheets, 'model')));
        $directory = hash('xxh128', serialize($this->people));
        $prefix = 'achievements.sheet.worker-quantity.'.$from->toDateString().'.'.$to->toDateString().'.';
        $cached = Cache::many(array_map(fn ($slug) => $prefix.$slug, array_keys($sheets)));
        $out = [];
        foreach ($sheets as $slug => $cfg) {
            $key = $prefix.$slug;
            $version = $directory.'.'.($versions[self::revisionKey($cfg['model'])] ?? '0').(isset($ready[$slug]) ? '.daily' : '.raw');
            if (($cached[$key]['version'] ?? null) === $version) {
                $rows = $cached[$key]['rows'];
            } else {
                if (isset($ready[$slug])) {
                    $rows = $this->dailyPeriod($slug, $from, $to);
                } else {
                    $rows = [];
                    $this->addSheet($rows, $slug, $cfg, $from, $to);
                }
                Cache::put($key, compact('version', 'rows'), 1800);
            }
            self::mergeSheet($out, $slug, $rows);
        }
        $this->addRepairs($out, $from, $to);

        return $out;
    }

    private static function mergeSheet(array &$out, string $slug, array $rows): void
    {
        foreach ($rows as $id => $row) {
            $out[$id] ??= self::blank();
            $out[$id]['sheets'][$slug] = $row['sheets'][$slug];
            self::mergeMetrics($out[$id], $row);
            $out[$id]['streak'] = max($out[$id]['streak'], $row['streak']);
        }
    }

    private static function mergeMetrics(array &$target, array $row): void
    {
        $target['notes'] += $row['notes'] ?? [];
        foreach ($row['partners'] ?? [] as $partner => $count) {
            $target['partners'][$partner] = ($target['partners'][$partner] ?? 0) + $count;
        }
        foreach (['records', 'defects', 'first', 'passed', 'recheck', 'found', 'delivered'] as $metric) {
            $target[$metric] += $row[$metric] ?? 0;
        }
    }

    private function dailyPeriod(string $slug, ?Carbon $from, Carbon $to): array
    {
        $rows = $carry = [];
        $query = StatsDaily::range('stats_workers_daily', $slug, $from, $to)
            ->whereNotNull('employee_id')->orderBy('record_date');
        foreach ($query->cursor() as $row) {
            $id = (int) $row->employee_id;
            $rows[$id] ??= self::blank();
            $p = &$rows[$id];
            $p['sheets'][$slug] ??= ['operations' => 0, 'items' => 0.0, 'days' => []];
            $p['sheets'][$slug]['operations'] += $row->operations;
            $metrics = json_decode($row->metrics, true, flags: JSON_THROW_ON_ERROR);
            $items = (float) $row->quantity - ($metrics['imported_quantity'] ?? 0);
            $p['sheets'][$slug]['days'][$row->record_date] = ['units' => (float) $row->units, 'operations' => (int) $row->operations, 'items' => $items];
            if (! empty($metrics['defects'])) {
                $p['sheets'][$slug]['days'][$row->record_date]['defects'] = $metrics['defects'];
            }
            $p['sheets'][$slug]['items'] += $items;
            self::mergeMetrics($p, $metrics);
            $continuous = ($carry[$id] ?? 0) + ($metrics['prefix'] ?? 0);
            $p['streak'] = max($p['streak'], $metrics['streak'] ?? 0, $continuous);
            $carry[$id] = empty($metrics['defects']) ? $continuous : ($metrics['suffix'] ?? 0);
            unset($p);
        }

        return $rows;
    }

    private static function revisionKey(string $model): string
    {
        return 'achievements.revision.'.class_basename($model);
    }

    public static function invalidateSheet(string $model): void
    {
        Cache::put(self::revisionKey($model), bin2hex(random_bytes(8)), 86400);
    }

    private static function blank(): array
    {
        return ['sheets' => [], 'records' => 0, 'defects' => 0, 'first' => 0, 'passed' => 0,
            'recheck' => 0, 'found' => 0, 'delivered' => 0, 'repaired' => 0, 'repair_days' => [], 'streak' => 0, 'partners' => [], 'notes' => []];
    }

    /** Дневные доли и операции считаются тем же проходом, что и при выдаче наград. */
    public function daily(string $slug, array $cfg, array $dates): array
    {
        if (! isset(self::sheets()[$slug])) {
            return [];
        }
        $this->loadPeople();
        $days = [];
        $this->addSheet($days, $slug, $cfg, Carbon::parse(min($dates)), Carbon::parse(max($dates)), $dates);

        return $days;
    }

    private function addSheet(array &$out, string $slug, array $cfg, ?Carbon $from, Carbon $to, ?array $dates = null): void
    {
        $fields = $cfg['fields'] ?? [];
        $wf = array_values(array_filter(self::WORKERS, fn ($f) => isset($fields[$f])));
        if (! $wf || ! isset($fields['record_date'])) {
            return;
        }

        $isPgp = $slug === 'pgp';
        $hasQty = isset($fields['qty']);
        $hasNotes = isset($fields['notes']);
        $serial = $isPgp ? 'fuselage_number' : (array_values(array_intersect(self::SERIALS, array_keys($fields)))[0] ?? null);
        $rule = $this->stats->defectSql($cfg)['defect'];

        $q = $cfg['model']::query()->toBase()
            ->select(array_merge(['id', 'record_date'], $wf, $hasQty ? ['qty'] : [], $hasNotes ? ['notes'] : [], $serial ? [$serial] : [],
                $isPgp ? ['status', 'after_research_id'] : []))
            ->where('record_date', '<', $to->copy()->addDay()->toDateString());
        ImportedRecords::exclude($q, $slug, (new $cfg['model'])->getTable());
        if ($isPgp && $dates !== null) {
            $q->selectRaw('h.serial AS board_key, h.previous_site_defect AS previous_defect')
                ->joinSub(DB::table('stats_board_history')->where('sheet', 'pgp')->select('record_id', 'serial', 'previous_site_defect'),
                    'h', 'h.record_id', '=', 'pgp_records.id');
        } elseif ($isPgp) {
            // Сначала история по фюзеляжу, потом граница периода: ремонт мог быть в прошлом месяце.
            $key = PgpKey::Fuselage->sql((new $cfg['model'])->getTable());
            $q->selectRaw("$key AS board_key, MAX(CASE WHEN status = 'Сдан' THEN 0 ELSE 1 END)
                OVER (PARTITION BY $key ORDER BY record_date, id
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS previous_defect");
            $q = DB::query()->fromSub($q, 'checks');
        }
        if ($from) {
            $q->where('record_date', '>=', $from->toDateString());
        }
        if ($dates !== null) {
            $q->whereIn(DB::getDriverName() === 'sqlite' ? DB::raw('DATE(record_date)') : 'record_date', $dates);
        }
        if ($rule && ! $isPgp) {
            $q->selectRaw("CASE WHEN {$rule['sql']} THEN 1 ELSE 0 END AS is_defect", $rule['bindings']);
        }

        $seen = [];
        $streak = [];
        $currentDay = null;
        $noteLength = config('achievements.note_length');
        foreach ($q->orderBy('record_date')->orderBy('id')->cursor() as $r) {
            $day = substr((string) $r->record_date, 0, 10);
            $sn = $serial ? mb_strtolower(trim((string) ($isPgp ? $r->board_key : $r->{$serial}))) : '';
            if ($day !== $currentDay) {
                $currentDay = $day;
                $seen = [];
                if ($dates !== null) {
                    $streak = [];
                }
            }
            $ids = [];
            foreach ($wf as $f) {
                foreach ($this->parse((string) $r->{$f}) as $key) {
                    $ids[$key] = true;
                }
            }
            if (! $ids) {
                continue;
            }

            $note = $hasNotes && $r->notes ? mb_strtolower(trim(preg_replace('/\s+/u', ' ', $r->notes) ?? '')) : '';
            $note = mb_strlen($note) >= $noteLength ? md5($note) : null;
            $previous = $isPgp && $sn !== '' ? $r->previous_defect : null;
            $bad = $isPgp ? $r->status !== 'Сдан' : (bool) ($r->is_defect ?? 0);
            $items = $hasQty ? (int) $r->qty : 1;
            $share = max(1, $items) / count($ids);
            $team = [];
            foreach ($ids as $key => $_) {
                if (isset($this->people[$key])) {
                    $team[$key] = $this->people[$key];
                }
            }
            foreach ($team as $key => $id) {
                if ($dates === null) {
                    $p = &$out[$id];
                } else {
                    $p = &$out[$day][$id];
                }
                $p ??= self::blank();
                foreach ($team as $mate) {
                    if ($mate !== $id) {
                        $p['partners'][$mate] = ($p['partners'][$mate] ?? 0) + 1;
                    }
                }
                if ($note) {
                    $p['notes'][$note] = true;
                }
                $s = &$p['sheets'][$slug];
                $s ??= ['operations' => 0, 'items' => 0.0, 'days' => []];
                $d = &$s['days'][$day];
                $d ??= ['units' => 0.0, 'operations' => 0, 'items' => 0.0];
                $s['operations']++;
                $d['operations']++;

                if ($sn === '' || ! isset($seen[$id][$sn])) {
                    $d['units'] += $share;
                    $seen[$id][$sn] = true;
                }
                if ($dates !== null) {
                    $p['worker'] = $key;
                } else {
                    $s['items'] += $items;
                    $d['items'] += $items;
                }
                if ($isPgp) {
                    $weight = 1 / count($ids);
                    if ($r->after_research_id !== null || $previous) {
                        $p['recheck'] += $weight;
                    } elseif ($previous === null) {
                        $p['first'] += $weight;
                        if (! $bad) {
                            $p['passed'] += $weight;
                        }
                    }
                    $p[$bad ? 'found' : 'delivered'] += $weight;
                } else {
                    $p['records']++;
                    if ($bad) {
                        $p['defects']++;
                        if ($dates === null) {
                            $d['defects'] = ($d['defects'] ?? 0) + 1;
                        }
                    } elseif ($dates !== null && ! $p['defects']) {
                        $p['prefix'] = ($p['prefix'] ?? 0) + $items;
                    }
                    $streak[$id] = $bad ? 0 : ($streak[$id] ?? 0) + $items;
                    $p['streak'] = max($p['streak'], $streak[$id]);
                    if ($dates !== null) {
                        $p['suffix'] = $streak[$id];
                    }
                }
                unset($p, $s, $d);
            }
        }
    }

    /** Ремонты: исследование — один ремонт тому, кто указал, что сделано (repaired_by), по дате ремонта. */
    private function addRepairs(array &$out, ?Carbon $from, Carbon $to): void
    {
        $allowed = array_flip($this->people);
        $q = DB::table('research_repair_items as ri')
            ->join('employees as e', 'e.user_id', '=', 'ri.repaired_by')
            ->where('ri.repaired_at', '<', $to->copy()->startOfDay()->addDay());
        if ($from) {
            $q->where('ri.repaired_at', '>=', $from->copy()->startOfDay());
        }

        $seen = [];
        foreach ($q->get(['e.id', 'ri.research_record_id as research', 'ri.repaired_at']) as $r) {
            if (! isset($allowed[$r->id])) {
                continue;
            }
            $out[$r->id] ??= self::blank();
            $out[$r->id]['repair_days'][substr((string) $r->repaired_at, 0, 10)] = true;
            if (isset($seen["$r->id|$r->research"])) {
                continue;
            }
            $seen["$r->id|$r->research"] = true;
            $out[$r->id]['repaired']++;
        }
    }

    /** @return list<string> ключи исполнителей в значении поля */
    private function parse(string $value): array
    {
        if (trim($value) === '') {
            return [];
        }

        if (isset($this->parsed[$value])) {
            return $this->parsed[$value];
        }

        $workerIds = [];
        foreach (WorkerNames::split($value) as $name) {
            $workerId = $this->names->id($name);
            if ($workerId) {
                $workerIds[] = $workerId;
            }
        }

        return $this->parsed[$value] = $workerIds;
    }

    /**
     * Кому выдаём: действующие сотрудники, кроме представителей ОТК. Двое с одинаковой фамилией
     * и инициалами в записях неразличимы — не выдаём ни одному, чтобы не наградить не того.
     */
    private function loadPeople(): void
    {
        $this->names = new WorkerNames;
        $this->parsed = [];
        $this->people = [];
        $twice = [];
        foreach (Employee::query()->where('is_active', true)->get(['id', 'short_name', 'last_name', 'first_name', 'middle_name', 'role']) as $e) {
            $key = WorkerNames::key(trim((string) $e->short_name) ?: trim("{$e->last_name} {$e->first_name} {$e->middle_name}"));
            if ($key === '' || $e->role === 'otk') {
                continue;
            }
            if (isset($this->people[$key])) {
                $twice[$key] = true;
            }
            $this->people[$key] = (int) $e->id;
        }
        $this->people = array_diff_key($this->people, $twice);
    }
}
