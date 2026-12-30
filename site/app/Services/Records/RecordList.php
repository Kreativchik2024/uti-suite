<?php

namespace App\Services\Records;

use App\Http\Controllers\ReportController;
use App\Services\RecordListFilters;
use App\Support\RecordPeriod;
use App\Support\SqlColumn;
use Illuminate\Http\Request;

/**
 * Список записей вкладки: запрос со всеми фильтрами страницы и выгрузка выборки в Excel.
 * Вынесено из RecordController.
 */
class RecordList
{
    /** Больше строк в одну выгрузку не кладём — для архива есть выгрузки статистики по периодам. */
    public const EXPORT_LIMIT = 20000;

    public function __construct(private RecordListFilters $filters) {}

    /** Поля, по которым ищет поиск списка (текстовые). */
    private static function searchableFields(array $cfg): array
    {
        return array_keys(array_filter($cfg['fields'], fn ($fc) => in_array($fc['type'], ['text', 'textarea', 'string', 'combo', 'ip_suffix'], true)));
    }

    /**
     * Поиск по номеру: запрос из цифр (можно с «-», «/», «.», «№», «#») ищется только в полях-номерах
     * (борт, фюзеляж, S/N, IP…) и по № записи — а не во всех текстовых колонках (примечания, дефекты),
     * то есть без перебора всей таблицы по десятку LIKE. Нет полей-номеров — обычный поиск.
     * @return array{0: string, 1: list<string>}|null [номер без «№»/«#», поля]
     */
    private static function numberSearch(array $cfg, string $q): ?array
    {
        if (! preg_match('/^[№#]?\s*(\d[\d\-\/.]*)$/u', $q, $m)) return null;
        $fields = array_values(array_filter(self::searchableFields($cfg),
            fn ($f) => preg_match('/(number|serial|_no$|^seq$|ip_address)/', $f) === 1));

        return $fields ? [$m[1], $fields] : null;
    }

    /**
     * Запрос списка записей со всеми фильтрами страницы: поиск, вкладки (тип борта и т. п.), период,
     * особые списки ПГП / исследований, «одна строка на S/N». Общий для страницы и выгрузки в Excel.
     * @return array{query: \Illuminate\Database\Eloquent\Builder, q: string, listFilter: ?array, special: array, groupedHidden: int, period: ?string}
     */
    public function query(Request $request, string $sheet, array $cfg): array
    {
        // 'list_with' — связи для колонок списка (кронштейн → прошивка камеры)
        $query = $cfg['model']::query()->with(array_merge(['creator'], $cfg['list_with'] ?? []));

        $q = mb_substr(trim((string) $request->input('q', '')), 0, 100);
        if ($q !== '') {
            if ($num = self::numberSearch($cfg, $q)) {
                [$n, $fields] = $num;
                $query->where(function ($w) use ($fields, $n) {
                    if (ctype_digit($n)) $w->orWhere($w->getModel()->getQualifiedKeyName(), (int) $n);
                    foreach ($fields as $f) $w->orWhere($f, 'like', "%{$n}%");
                });
            } elseif ($searchable = self::searchableFields($cfg)) {
                $query->where(function ($w) use ($searchable, $q) {
                    foreach ($searchable as $f) $w->orWhere($f, 'like', "%{$q}%");
                });
            }
        }

        // Период над списком: сегодня / текущая смена / неделя
        $period = RecordPeriod::normalize($request->query('period'));
        RecordPeriod::apply($query, $cfg, $period);

        // Вкладки-фильтры над списком (ПГП: «Все / УМН / МН / СОН / Без типа») — 'list_filter' в config/sheets.php
        $listFilter = null;
        if ($lf = $cfg['list_filter'] ?? null) {
            $field   = SqlColumn::of($cfg['model'], $lf['field']);
            $current = (string) $request->query($field, '');
            if ($current !== '' && $current !== '_none' && !in_array($current, $lf['options'], true)) $current = '';

            if ($current === '_none') {
                $query->where(fn ($w) => $w->whereNull($field)->orWhere($field, ''));
            } elseif ($current !== '') {
                $query->where($field, $current);
            }

            // Сколько записей в каждой вкладке (без учёта поиска)
            $counts = $cfg['model']::query()
                ->selectRaw("COALESCE(NULLIF(`$field`, ''), '_none') as k, COUNT(*) as c")
                ->groupBy('k')->pluck('c', 'k')->map(fn ($c) => (int) $c)->all();

            $listFilter = $lf + ['current' => $current, 'counts' => $counts, 'total' => array_sum($counts)];
        }

        // ПГП и исследования: рекламации, борта после ремонта, списки ремонтника и технолога, подкатегории
        $special = $this->filters->apply($sheet, $cfg, $query, $request);

        // Один модуль — одна строка (config 'group_by', кронштейн): показываем последнее заведение каждого S/N,
        // прошлые — в карточке («История заведений»). При поиске и с ?all=1 — все записи.
        $groupedHidden = 0;
        if (! empty($cfg['group_by']) && $q === '' && ! $request->boolean('all')) {
            $key = SqlColumn::of($cfg['model'], $cfg['group_by']);
            $allCount = (clone $query)->count();
            $query->where(fn ($w) => $w->whereRaw("TRIM(COALESCE(`$key`, '')) = ''")
                ->orWhereIn('id', $cfg['model']::query()->selectRaw('MAX(id)')
                    ->whereRaw("TRIM(COALESCE(`$key`, '')) <> ''")->groupByRaw("LOWER(TRIM(`$key`))")));
            $groupedHidden = $allCount - (clone $query)->count();
        }

        if (array_key_exists('record_date', $cfg['fields'])) {
            $query->orderByDesc('record_date')->orderByDesc('id');
        } else {
            $query->orderByDesc('id');
        }

        return compact('query', 'q', 'listFilter', 'special', 'groupedHidden', 'period');
    }

    /** Колонки страницы списка: из конфига + исполнители, автор, код, индикатор исправности. */
    public static function columns(array $cfg): array
    {
        $listColumns = $cfg['list_columns'];
        if (array_key_exists('worker1', $cfg['fields']) && !in_array('worker1', $listColumns)) $listColumns[] = 'worker1';
        if (!in_array('created_by', $listColumns)) $listColumns[] = 'created_by';
        if (array_key_exists('fault_code', $cfg['fields']) && !in_array('fault_code', $listColumns)) $listColumns[] = 'fault_code';

        $listColumns = array_values(array_filter($listColumns, fn($col) => $col !== 'health_indicator'));
        if (!empty($cfg['health_fields']) || !empty($cfg['fault_marks'])) $listColumns[] = 'health_indicator';

        return $listColumns;
    }

    /** Строкам страницы: исполнители через запятую и цвет исправности (зелёный / жёлтый). */
    public static function decorate(iterable $records, array $cfg): void
    {
        $goodValues = $cfg['health_good_values'] ?? ['Работает'];
        foreach ($records as $record) {
            $record->workers_list = RecordWorkers::listOf($record);
            if (!empty($cfg['health_fields'])) {
                $record->health = self::health($record, $cfg['health_fields'], $goodValues);
            }
            // Указан код неисправности — «Внимание» и «Неисправен»
            $record->is_faulty = \App\Support\RecordHealth::faulty($cfg, $record);
            if ($record->is_faulty) $record->health = 'yellow';
        }
    }

    private static function health($record, array $fields, array $goodValues): string
    {
        foreach ($fields as $field) {
            $val = $record->{$field} ?? null;
            if ($val === null || $val === '' || !in_array($val, $goodValues, true)) return 'yellow';
        }
        return 'green';
    }

    /**
     * Выгрузка текущей выборки списка в Excel (поиск, вкладка, период, особые списки — как на странице).
     * Оформление и защита от формул — общий механизм выгрузок (App\Exports\Support\Workbook / TableSheet).
     */
    public function export(Request $request, string $sheet, array $cfg)
    {
        ['query' => $query, 'q' => $q, 'period' => $period, 'listFilter' => $listFilter] = $this->query($request, $sheet, $cfg);

        $columns = ReportController::listColumns($cfg);
        $hasWorkers = array_key_exists('worker1', $cfg['fields']);
        $hasCode = array_key_exists('fault_code', $cfg['fields']);

        $rows = [];
        $total = (clone $query)->count();
        foreach ($query->limit(self::EXPORT_LIMIT)->lazy(500) as $rec) {
            $row = [$rec->id];
            foreach ($columns as $col) {
                $v = $rec->{$col} ?? null;
                if ($v instanceof \DateTimeInterface) $v = $v->format($col === 'record_date' ? 'd.m.Y' : 'd.m.Y H:i');
                elseif (is_bool($v)) $v = $v ? 'Да' : 'Нет';
                $row[] = $v === '' ? null : $v;
            }
            if ($hasWorkers) $row[] = RecordWorkers::listOf($rec) ?: null;
            if ($hasCode) $row[] = $rec->fault_code ?: null;
            $row[] = $rec->creator?->name;
            $row[] = $rec->created_at?->format('d.m.Y H:i');
            $rows[] = $row;
        }

        $colDefs = array_merge(
            [['title' => '№', 'width' => 8, 'type' => 'int']],
            array_map(fn ($c) => ['title' => $cfg['fields'][$c]['label'] ?? $c, 'width' => 20], $columns),
            $hasWorkers ? [['title' => 'Исполнители', 'width' => 30, 'wrap' => true]] : [],
            $hasCode ? [['title' => 'Код неисправности', 'width' => 22]] : [],
            [['title' => 'Автор', 'width' => 22], ['title' => 'Внесено', 'width' => 16]],
        );

        $filtersText = array_filter([
            $q !== '' ? 'поиск «' . $q . '»' : null,
            $listFilter && $listFilter['current'] !== '' ? ($listFilter['label'] ?? 'Вкладка') . ': ' . ($listFilter['current'] === '_none' ? ($listFilter['empty_label'] ?? 'без значения') : $listFilter['current']) : null,
        ]);
        $info = [
            ['Вкладка', $cfg['title'] ?? $sheet],
            ['Участок', app(\App\Services\SectionContext::class)->current()?->name ?? '—'],
            ['Период', $period ? RecordPeriod::OPTIONS[$period] . ($period === 'shift' ? ' (' . RecordPeriod::shiftLabel() . ')' : '') : 'Весь список'],
            ['Отбор', $filtersText ? implode('; ', $filtersText) : '—'],
            ['Записей', $total > self::EXPORT_LIMIT ? $total . ' (выгружены первые ' . self::EXPORT_LIMIT . ')' : (string) $total],
            \App\Exports\Support\Workbook::stamp(),
        ];

        $filename = 'uti-' . $sheet . ($period ? '-' . $period : '') . '-' . now()->format('Ymd-His') . '.xlsx';

        return \Maatwebsite\Excel\Facades\Excel::download(new \App\Exports\Support\Workbook([
            \App\Exports\Support\TableSheet::make('Записи', $cfg['title'] ?? $sheet, $info, [[
                'columns' => $colDefs, 'rows' => $rows, 'empty' => 'Записей нет',
            ]]),
        ]), $filename);
    }
}
