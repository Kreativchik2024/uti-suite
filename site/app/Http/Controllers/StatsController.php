<?php

namespace App\Http\Controllers;

use App\Exports\StatsExport;
use App\Exports\Support\TableSheet;
use App\Exports\Support\Workbook;
use App\Models\User;
use App\Services\FaultCodeDescriptions;
use App\Services\FaultCodes;
use App\Services\SectionContext;
use App\Services\StatsService;
use App\Support\Permissions;
use App\Support\StatsCache;
use Illuminate\Http\Request;
use Illuminate\Pagination\LengthAwarePaginator;
use Illuminate\Support\Facades\Schema;
use Maatwebsite\Excel\Facades\Excel;

class StatsController extends Controller
{
    use Concerns\StatsScope;

    /** Ключи основных фильтров страницы статистики, которые храним в сессии. */
    private const MAIN_FILTER_KEYS = ['from', 'to', 'worker', 'mode'];

    /** Зоны с собственными фильтрами по дате (сохраняются через saveFilters). */
    private const ZONE_FILTER_KEYS = ['zone2', 'zone4', 'zone5', 'zone6', 'zone7', 'zone8'];

    private function sessionKey(string $suffix): string
    {
        // Без версии кеша (sectionKey): она меняется при каждом сохранении записи — фильтры бы «терялись»
        return 'stats.filters.'.app(SectionContext::class)->cacheKey().'.'.$suffix;
    }

    private function cleanDate($v): string
    {
        $v = trim((string) $v);

        return preg_match('/^\d{4}-\d{2}-\d{2}$/', $v) ? $v : '';
    }

    /**
     * Фильтры статистики живут в сессии: переживают обновление и уход со страницы,
     * сбрасываются при выходе из учётной записи (session()->invalidate()) или истечении сессии.
     */
    public function saveFilters(Request $r)
    {
        $zone = (string) $r->input('zone');
        if (! in_array($zone, self::ZONE_FILTER_KEYS, true)) {
            return response()->json(['ok' => false], 422);
        }

        $r->session()->put($this->sessionKey($zone), [
            'from' => $this->cleanDate($r->input('from')),
            'to' => $this->cleanDate($r->input('to')),
        ]);

        return response()->json(['ok' => true]);
    }

    public function index(Request $r, StatsService $s)
    {
        $mainKey = $this->sessionKey('main');

        // «Сбросить» — очищаем сохранённые фильтры (основные и зон)
        if ($r->boolean('reset')) {
            $r->session()->forget($mainKey);
            foreach (self::ZONE_FILTER_KEYS as $z) {
                $r->session()->forget($this->sessionKey($z));
            }

            return redirect()->route('stats.index');
        }

        if ($r->hasAny(self::MAIN_FILTER_KEYS)) {
            // Сменили общий период — блоки снова считают за него (свой период блока забываем)
            $prev = (array) $r->session()->get($mainKey, []);
            if ((string) ($prev['from'] ?? '') !== (string) $r->input('from', '') || (string) ($prev['to'] ?? '') !== (string) $r->input('to', '')) {
                foreach (self::ZONE_FILTER_KEYS as $z) {
                    $r->session()->forget($this->sessionKey($z));
                }
            }
            // Пришли явные фильтры — запоминаем
            $r->session()->put($mainKey, array_filter(
                $r->only(self::MAIN_FILTER_KEYS),
                fn ($v) => $v !== null && $v !== ''
            ));
        } elseif ($saved = $r->session()->get($mainKey)) {
            // Чистый заход на страницу — восстанавливаем сохранённые
            return redirect()->route('stats.index', $saved);
        }

        $zoneFilters = [];
        foreach (self::ZONE_FILTER_KEYS as $z) {
            $zoneFilters[$z] = $r->session()->get($this->sessionKey($z));
        }

        [$from, $to] = $this->resolveDateRange($r);
        $targetUser = $this->resolveTargetUser($r);

        $canSeeWorkersStats = auth()->user()->can('stats.workers');

        $worker = $canSeeWorkersStats ? trim((string) $r->input('worker', '')) : '';
        $workersList = $canSeeWorkersStats ? $s->listWorkers() : [];

        $cacheKey = 'stats.index.v6.'.$this->sectionKey().'.'.md5(json_encode([
            $from?->toDateString(), $to?->toDateString(), $targetUser?->id, $worker,
        ]));

        $summary = $r->header('X-Stats-Block') !== 'techs';
        $perSheet = $summary ? StatsCache::remember($cacheKey.'.summary', 60, fn () => $s->forPeriod($from, $to, $targetUser, $worker)) : [];
        $boardTypes = $summary ? StatsCache::remember($cacheKey.'.boards', 60, fn () => $s->boardTypes($from, $to, $targetUser, $worker)) : null;
        $boardTechs = $canSeeWorkersStats && self::canSeeTechnologistStats($r->user())
            ? StatsCache::remember($cacheKey.'.techs', 60, fn () => $s->boardTechnologists($from, $to, $targetUser, $worker))
            : null;

        $periodLabel = $this->periodLabel($from, $to);

        return view('stats.index', compact(
            'from', 'to', 'periodLabel',
            'perSheet', 'boardTypes', 'boardTechs',
            'targetUser', 'worker', 'workersList', 'canSeeWorkersStats', 'zoneFilters'
        ));
    }

    /**
     * Записи за цифрой карточки вкладки в сводке (выпуск / исправные / брак) — с теми же фильтрами,
     * что у сводки: период, исполнитель (только мастеру/админу), «мои записи» для исполнителя.
     */
    /**
     * Выборка страницы списка (вкладка, даты, исполнитель, борта, технолог, пост, вид) — общая для списка и выгрузки.
     *
     * @return array{slug: string, cfg: array, query: mixed, kind: string, board: ?string, tech: ?string, post: ?int, from: ?Carbon, to: ?Carbon, worker: string}
     */
    private function listScope(Request $r, StatsService $s): array
    {
        $r->validate(['sheet' => ['required', 'string', 'max:60'], 'kind' => ['nullable', 'in:all,good,defect,repaired,first_defect'],
            'from' => ['nullable', 'date'], 'to' => ['nullable', 'date'], 'worker' => ['nullable', 'string', 'max:200'],
            'board' => ['nullable', 'string', 'max:20'], 'post' => ['nullable', 'integer', 'min:0'],
            'tech' => ['nullable', 'string', 'max:120']]);
        $slug = (string) $r->input('sheet');
        $cfg = $this->sheetCfg($slug);
        abort_unless($cfg && ! empty($cfg['model']), 404);

        [$from, $to] = $this->resolveDateRange($r);
        $targetUser = $this->resolveTargetUser($r);
        $canSeeWorkersStats = auth()->user()->can('stats.workers');
        $worker = $canSeeWorkersStats ? trim((string) $r->input('worker', '')) : '';
        $kind = $r->input('kind', 'all');

        // board — карточки «Борта по типам» (ПГП): код типа, '_none' или '_all'; там ✓/✕ — «сдан / не сдан»
        $board = $slug === 'pgp' && $r->filled('board') ? (string) $r->input('board') : null;
        // «Сдано после ремонта» — только у бортов ПГП
        // и у модулей по S/N (кронштейн, 'group_by'): исправен, а раньше у этого S/N был брак
        if ($kind === 'repaired') {
            if ($slug === 'pgp') {
                $board ??= '_all';
            } elseif (empty($cfg['group_by'])) {
                $kind = 'all';
            }
        }
        // «Брак с первого раза» — только у бортов ПГП
        if ($kind === 'first_defect') {
            if ($slug === 'pgp') {
                $board ??= '_all';
            } else {
                $kind = 'all';
            }
        }
        // tech — карточки «Борта по технологам» (ПГП): имя технолога или '_none'; видят мастер, технолог, админ
        $tech = $slug === 'pgp' && $r->filled('tech') ? (string) $r->input('tech') : null;
        if ($tech !== null) {
            abort_unless(self::canSeeTechnologistStats($r->user()), 403);
            $board ??= '_all';
        }
        $post = $r->filled('post') && isset($cfg['fields']['post_number']) ? (int) $r->input('post') : null;
        $query = $board !== null
            ? $s->boardRecords($board === '_all' ? null : $board, $from, $to, $targetUser, $worker ?: null, $kind, $tech, onePerBoard: $post === null)
            : $s->periodRecords($slug, $from, $to, $targetUser, $worker ?: null, $kind, onePerBoard: $post === null);
        abort_if($board !== null && ! $query, 404);
        // post — клик по цифре в «Детализации по постам»: только записи этого поста
        if ($query && $post !== null) {
            $query->where('post_number', $post);
        }

        return compact('slug', 'cfg', 'query', 'kind', 'board', 'tech', 'post', 'from', 'to', 'worker');
    }

    /** Выгрузка страницы списка в Excel: те же записи, что на странице, + расшифровка кода неисправности. */
    public function recordsExport(Request $r, StatsService $s)
    {
        abort_unless(self::canSeeTechnologistStats($r->user()), 403);
        $sc = $this->listScope($r, $s);
        $describe = app(FaultCodeDescriptions::class);
        $columns = ReportController::listColumns($sc['cfg']);

        $rows = [];
        $byCode = [];
        $total = 0;
        $withoutCode = 0;
        // Только нужные колонки и порциями по 500 — большая выборка не держит в памяти все модели целиком
        $records = collect();
        if ($sc['query']) {
            $q = clone $sc['query'];
            $table = $q->getModel()->getTable();
            $need = array_merge(['id', 'created_at', 'fault_code', 'worker1', 'worker2', 'worker3', 'worker4', 'worker5'], $columns);
            $cols = array_values(array_intersect(array_unique($need), Schema::getColumnListing($table)));
            $records = $q->select(array_map(fn ($c) => "$table.$c", $cols))->lazy(500);
        }
        foreach ($records as $rec) {
            $codes = array_values(array_unique(FaultCodes::split($rec->fault_code ?? null)));
            $workers = collect(range(1, 5))->map(fn ($i) => trim((string) $rec->getAttribute("worker$i")))
                ->filter(fn ($v) => $v !== '' && $v !== '—')->unique()->implode(', ');
            $row = [$rec->created_at?->format('d.m.Y H:i')];
            foreach ($columns as $col) {
                $v = $rec->$col ?? null;
                if ($col === 'record_date' && $v) {
                    $v = \Carbon\Carbon::parse($v)->format('d.m.Y');
                }
                $row[] = $v === '' ? null : $v;
            }
            $row[] = $workers;
            $row[] = $rec->fault_code ?: null;
            $row[] = $codes ? implode('; ', array_filter(array_map(fn ($c) => ($d = $describe->describe($c)) ? "{$c} — {$d}" : $c, $codes))) : null;
            $rows[] = $row;

            $total++;
            if (! $codes) {
                $withoutCode++;

                continue;
            }
            foreach ($codes as $c) {
                $byCode[$c] = [$c, $describe->describe($c), ($byCode[$c][2] ?? 0) + 1];
            }
        }
        usort($byCode, fn ($a, $b) => $b[2] <=> $a[2] ?: strnatcasecmp($a[0], $b[0]));

        $info = [['Вкладка', $sc['cfg']['title'] ?? $sc['slug']], ['Участок', app(SectionContext::class)->current()?->name ?? '—'],
            ['Период', $this->periodLabel($sc['from'], $sc['to'])], Workbook::stamp()];
        $colDefs = array_merge(
            [['title' => 'Внесено', 'width' => 16]],
            array_map(fn ($c) => ['title' => $sc['cfg']['fields'][$c]['label'] ?? $c, 'width' => 20], $columns),
            [['title' => 'Исполнители', 'width' => 30], ['title' => 'Код неисправности', 'width' => 22],
                ['title' => 'Расшифровка кода неисправности', 'width' => 60, 'wrap' => true]]
        );

        $filename = 'uti-stats-'.$sc['slug'].'-'.now()->format('Ymd-His').'.xlsx';

        return Excel::download(new Workbook([
            TableSheet::make('Записи', 'Статистика', $info, [[
                'columns' => $colDefs, 'rows' => $rows, 'empty' => 'Записей нет',
            ]]),
            TableSheet::make('Неисправности', 'Коды неисправностей', $info, [[
                'columns' => [['title' => 'Код неисправности', 'width' => 26], ['title' => 'Расшифровка', 'width' => 60, 'wrap' => true], ['title' => 'Записей', 'width' => 12, 'type' => 'int']],
                'rows' => $byCode, 'empty' => 'Кодов нет',
                'total' => $byCode ? ['Всего (без кода: '.$withoutCode.' из '.$total.')', null, array_sum(array_column($byCode, 2))] : null,
            ]]),
        ]), $filename);
    }

    public function records(Request $r, StatsService $s)
    {
        $sc = $this->listScope($r, $s);
        ['slug' => $slug, 'cfg' => $cfg, 'query' => $query, 'kind' => $kind, 'board' => $board,
            'tech' => $tech, 'post' => $post, 'from' => $from, 'to' => $to, 'worker' => $worker] = $sc;
        $targetUser = $this->resolveTargetUser($r);

        $records = $query
            ? $query->with('creator')->paginate(100, total: $slug === 'pgp' ? StatsCache::pgpTotal($query) : null)->withQueryString()
            : new LengthAwarePaginator([], 0, 100);

        // какие записи на странице — брак (для отметки в таблице)
        $defectIds = [];
        if ($kind === 'defect' && $board === null) {
            $defectIds = array_fill_keys($records->pluck('id')->all(), true);
        } elseif ($records->count()) {
            $defectIds = array_fill_keys(
                $s->periodRecords($slug, $from, $to, $targetUser, $worker ?: null, 'defect', onePerBoard: false)
                    ->whereIn('id', $records->pluck('id'))->pluck('id')->all(), true);
        }

        // Статистика неисправностей выбранной выборки: код, расшифровка, сколько записей (по всем страницам)
        $faultStats = null;
        if ($kind === 'defect' && $query) {
            $describe = app(FaultCodeDescriptions::class);
            $total = 0;
            $withoutCode = 0;
            $byCode = [];
            // Нужен только код неисправности — без моделей, одной колонкой
            $faultTable = $query->getModel()->getTable();
            foreach ((clone $query)->reorder()->toBase()->pluck("$faultTable.fault_code") as $faultCode) {
                $total++;
                $codes = array_values(array_unique(FaultCodes::split($faultCode)));
                if (! $codes) {
                    $withoutCode++;

                    continue;
                }
                foreach ($codes as $c) {
                    $byCode[$c]['code'] = $c;
                    $byCode[$c]['desc'] = $describe->describe($c);
                    $byCode[$c]['count'] = ($byCode[$c]['count'] ?? 0) + 1;
                }
            }
            usort($byCode, fn ($a, $b) => $b['count'] <=> $a['count'] ?: strnatcasecmp($a['code'], $b['code']));
            $faultStats = ['total' => $total, 'withoutCode' => $withoutCode, 'rows' => array_values($byCode)];
        }

        return view('stats.records', [
            'slug' => $slug,
            'cfg' => $cfg,
            'columns' => ReportController::listColumns($cfg),
            'records' => $records,
            'defectIds' => $defectIds,
            'faultStats' => $faultStats,
            'kind' => $kind,
            'board' => $board,
            'tech' => $tech,
            'boardLabel' => implode(' · ', array_filter([
                $post !== null ? 'пост '.$post : null,
                $tech !== null ? ($tech === '_none' ? 'технолог не указан' : 'технолог '.$tech) : null,
                $board === null || ($board === '_all' && ($post !== null || $tech !== null)) ? null
                    : ($board === '_all' ? 'все борта' : ($board === '_none' ? 'тип не указан' : 'тип '.$board)),
            ])) ?: null,
            'post' => $post,
            'worker' => $worker,
            'periodLabel' => $this->periodLabel($from, $to),
            'filters' => array_filter($r->only(['from', 'to', 'worker', 'mode']), fn ($v) => $v !== null && $v !== ''),
        ]);
    }

    public function export(Request $r, StatsService $s)
    {
        [$from, $to] = $this->resolveDateRange($r);
        $targetUser = $this->resolveTargetUser($r);
        $canSeeWorkersStats = auth()->user()->can('stats.workers');

        $worker = $canSeeWorkersStats ? trim((string) $r->input('worker', '')) : '';

        $perSheet = $s->forPeriod($from, $to, $targetUser, $worker !== '' ? $worker : null);
        $totals = $s->totals($perSheet);

        $label = ! $from && ! $to
            ? 'all'
            : (($from && $to && $from->isSameDay($to))
                ? $from->format('Ymd')
                : ($from ? $from->format('Ymd') : 'start').'-'.($to ? $to->format('Ymd') : 'now'));

        $filename = "uti-stats-{$label}-".now()->format('Ymd-His').'.xlsx';

        $section = app(SectionContext::class)->current()?->name ?? '—';

        return Excel::download(new StatsExport($this->periodLabel($from, $to), $section, $perSheet, $totals), $filename);
    }

    /** Статистику по технологам видят только мастер, технолог и администратор. */
    public static function canSeeTechnologistStats(?User $u): bool
    {
        return Permissions::allows($u, 'stats.technologists');
    }
}
