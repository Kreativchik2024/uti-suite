<?php

namespace App\Services;

use App\Models\CameraBracketRecord;
use App\Models\Employee;
use App\Models\PgpRecord;
use App\Models\User;
use App\Support\BoardTypes;
use App\Support\PgpKey;
use App\Support\Pulse;
use App\Support\SqlColumn;
use App\Support\StatsCache;
use App\Support\WorkerNames;
use Carbon\Carbon;
use Illuminate\Support\Facades\DB;

class StatsService
{
    private const WORKER_FIELDS = ['worker1', 'worker2', 'worker3', 'worker4', 'worker5'];

    /** Значения select-полей, означающие брак. */
    public const DEFECT_VALUES = [
        'Не сдан', 'Неисправен', 'В ремонт',
        'Не работает', 'Требует ремонта', 'Требует замены',
    ];

    private ?array $workersIndex = null;

    private ?string $indexKey = null;

    private ?WorkerNames $names = null;

    /** Вкладки учёта текущего участка (статистика считается только по ним). */
    private function sheets(): array
    {
        return app(SectionContext::class)->sheets();
    }

    /**
     * Единое правило «что считать браком» для вкладки (используется в сводке,
     * в зоне «Брак по категориям» и её графике — цифры везде совпадают).
     *
     * defect — брак (не исправлен); fixed — был брак, но изделие сдано.
     * Каждый элемент: ['sql' => '(...)', 'bindings' => [...]] или null, если правил нет.
     *
     * @return array{defect: ?array{sql: string, bindings: array}, fixed: ?array{sql: string, bindings: array}}
     */
    public function defectSql(array $cfg): array
    {
        $fields = $cfg['fields'] ?? [];
        $hasStatus = isset($fields['status']);

        // Вкладка сама называет поля, по которым определяется брак (Кросс 3 — только «Статус проверки»)
        if (isset($cfg['defect_fields'])) {
            $fields = array_intersect_key($fields, array_flip($cfg['defect_fields']));
            $hasStatus = false;
            unset($fields['fault_code']);
        }

        $defect = [];
        $defectBindings = [];
        $fixed = [];

        $notEmpty = function (string $field) use ($hasStatus, &$defect, &$fixed) {
            if ($hasStatus) {
                $defect[] = "(`$field` IS NOT NULL AND `$field` != '' AND (`status` IS NULL OR `status` != 'Сдан'))";
                $fixed[] = "(`$field` IS NOT NULL AND `$field` != '' AND `status` = 'Сдан')";
            } else {
                $defect[] = "(`$field` IS NOT NULL AND `$field` != '')";
            }
        };

        if (isset($fields['fault_code'])) {
            $notEmpty('fault_code');
        }

        foreach ($fields as $name => $f) {
            $type = $f['type'] ?? '';

            if ($type === 'select' && ! empty($f['options'])) {
                $matched = array_values(array_intersect($f['options'], self::DEFECT_VALUES));
                if ($matched) {
                    $defect[] = "`$name` IN (".implode(',', array_fill(0, count($matched), '?')).')';
                    array_push($defectBindings, ...$matched);
                }
            } elseif ($type === 'textarea' && preg_match('/(defect|дефект|брак)/iu', $name)) {
                $notEmpty($name);
            }
        }

        return [
            'defect' => $defect ? ['sql' => '('.implode(' OR ', $defect).')', 'bindings' => $defectBindings] : null,
            'fixed' => $fixed ? ['sql' => '('.implode(' OR ', $fixed).')',  'bindings' => []] : null,
        ];
    }

    /**
     * Метаданные таблицы берём из config/sheets.php, а не из information_schema:
     * раньше каждый вызов Schema::hasColumn() был отдельным SQL-запросом
     * (до ~95 запросов на страницу статистики).
     */
    private function metaFor(array $cfg): array
    {
        $fields = $cfg['fields'] ?? [];

        $workerFields = [];
        foreach (self::WORKER_FIELDS as $field) {
            if (isset($fields[$field])) {
                $workerFields[] = $field;
            }
        }

        return [
            'dateField' => isset($fields['record_date']) ? 'record_date' : 'created_at',
            'workerFields' => $workerFields,
            'hasQty' => isset($fields['qty']),
            'hasPost' => isset($fields['post_number']),
            'hasStatus' => isset($fields['status']),
            'hasFault' => isset($fields['fault_code']),
        ];
    }

    /**
     * Сравнение по «сырому» полю даты вместо DATE(column) — так работает индекс.
     */
    private function applyRange($query, string $dateField, ?Carbon $from, ?Carbon $to): void
    {
        if ($from !== null) {
            $query->where($dateField, '>=', $from->copy()->startOfDay());
        }
        if ($to !== null) {
            $query->where($dateField, '<=', $to->copy()->endOfDay());
        }
    }

    private function applyWorkerFilter($query, array $workerFields, array $variants): void
    {
        $query->where(function ($w) use ($workerFields, $variants) {
            foreach ($workerFields as $field) {
                $w->orWhereIn($field, $variants);
            }
        });
    }

    /** Все написания ФИО исполнителя (для фильтра по worker1..5); [] — фильтра нет. */
    private function workerVariants(?string $worker): array
    {
        if ($worker === null || $worker === '') {
            return [];
        }
        $index = $this->workersIndex();

        return $index[$this->normalizeName($worker)]['variants'] ?? [$worker];
    }

    /**
     * Записи вкладки за период с фильтрами сводки (свои записи исполнителя, ФИО исполнителя).
     * null — вкладка не подходит под фильтр (нет модели или нет полей исполнителей при фильтре по ФИО).
     */
    private function periodQuery(array $cfg, ?Carbon $from, ?Carbon $to, ?User $user, array $workerVariants, bool $onePerBoard = true)
    {
        if (empty($cfg['model']) || ! class_exists($cfg['model'])) {
            return null;
        }
        $meta = $this->metaFor($cfg);

        $q = $cfg['model']::query();
        $this->applyRange($q, $meta['dateField'], $from, $to);
        $scoped = $user && $user->isWorker();
        if ($scoped) {
            $this->applyUserScope($q, $cfg, $user);
        }
        if ($workerVariants) {
            if (empty($meta['workerFields'])) {
                return null;
            }
            $this->applyWorkerFilter($q, $meta['workerFields'], $workerVariants);
        }
        // Борт ПГП — одна единица за период, по последней проверке. Работа исполнителя — все его проверки.
        if ($onePerBoard && ! $scoped && ! $workerVariants && self::isBoardSheet($cfg)) {
            $this->rankChecks($q, $meta['dateField'], false, $from, $to);
        }
        if (! empty($cfg['group_by'])) {
            if (! $scoped && ! $workerVariants && ($cfg['model'] === CameraBracketRecord::class)
                && StatsDaily::ready(['camera_bracket' => $cfg])) {
                return $q->whereIn('id', StatsDaily::range('stats_board_history', 'camera_bracket', $from, $to, true)->select('record_id'));
            }
            $key = SqlColumn::of($q->getModel(), $cfg['group_by']);
            $date = $meta['dateField'];
            $ranked = (clone $q)->whereRaw("TRIM(`$key`) <> ''")
                ->selectRaw("id, ROW_NUMBER() OVER (PARTITION BY LOWER(TRIM(`$key`)) ORDER BY `$date` DESC, id DESC) AS rn");
            $latest = DB::query()->fromSub($ranked, 'ranked')->select('id')->where('rn', 1);
            $q->where(fn ($w) => $w->whereRaw("TRIM(COALESCE(`$key`, '')) = ''")->orWhereIn('id', $latest));
        }

        return $q;
    }

    /** Вкладка проверок бортов (ПГП): повторная проверка — новая запись с тем же номером фюзеляжа. */
    private static function isBoardSheet(array $cfg): bool
    {
        return ($cfg['model'] ?? null) === PgpRecord::class;
    }

    /**
     * Первая проверка — за всю историю, последняя — внутри периода.
     * Фильтры исполнителя, типа и результата применяются уже после ранжирования.
     */
    private function rankChecks($query, string $dateField, bool $first, ?Carbon $from = null, ?Carbon $to = null): void
    {
        $t = $query->getModel()->getTable();
        $key = PgpKey::Fuselage->sql($t);
        $order = $first ? 'ASC' : 'DESC';
        if ($first) {
            $query->whereNull('after_research_id');
        }
        if (StatsDaily::ready(['pgp' => $this->sheets()['pgp']])) {
            $checks = StatsDaily::range('stats_board_history', 'pgp', $from, $to, ! $first);
            if ($first) {
                $checks->where('first_check', true);
            }
            $query->whereIn('id', $checks->select('record_id'));

            return;
        }
        $ranked = DB::table($t)->whereRaw("$key <> ''")
            ->selectRaw("id, ROW_NUMBER() OVER (PARTITION BY $key ORDER BY `$dateField` $order, id $order) AS rn");
        if (! $first) {
            $this->applyRange($ranked, $dateField, $from, $to);
        }

        // Записи без номера не объединяются в один борт.
        $query->whereRaw("($key IS NULL OR $key = '' OR `$t`.id IN (
            WITH ranked AS ({$ranked->toSql()}) SELECT id FROM ranked WHERE rn = 1
        ))", $ranked->getBindings());
    }

    /**
     * Записи, из которых сложены цифры карточки вкладки в сводке (forPeriod): $kind = all | good | defect.
     * null — вкладки нет или она не попадает под фильтр.
     */
    public function periodRecords(string $slug, ?Carbon $from, ?Carbon $to, ?User $user, ?string $worker, string $kind = 'all', bool $onePerBoard = true)
    {
        $cfg = $this->sheets()[$slug] ?? null;
        if (! $cfg) {
            return null;
        }
        $q = $this->periodQuery($cfg, $from, $to, $user, $this->workerVariants($worker), $onePerBoard);
        if (! $q) {
            return null;
        }

        $rule = $this->defectSql($cfg)['defect'];
        if ($kind === 'defect') {
            $rule ? $q->whereRaw("({$rule['sql']})", $rule['bindings']) : $q->whereRaw('1 = 0');
        } elseif (($kind === 'good' || $kind === 'repaired') && $rule) {
            $q->whereRaw("(CASE WHEN {$rule['sql']} THEN 1 ELSE 0 END) = 0", $rule['bindings']);
        }
        // «После ремонта» (модуль по S/N, кронштейн): исправен сейчас, а раньше у этого S/N был брак
        if ($kind === 'repaired') {
            ($hist = $this->hadDefectBeforeSql($cfg)) ? $q->whereRaw($hist['sql'], $hist['bindings']) : $q->whereRaw('1 = 0');
        }

        $dateField = $this->metaFor($cfg)['dateField'];

        return $q->orderByDesc($dateField)->orderByDesc('id');
    }

    /** Запись с S/N — одна единица, у старых сводных записей без номера сохраняем количество. */
    public static function amountSql(array $cfg): string
    {
        if (! isset($cfg['fields']['qty'])) {
            return '1';
        }
        if (isset($cfg['group_by'])) {
            $key = SqlColumn::of($cfg['model'], $cfg['group_by']);

            return "CASE WHEN TRIM(`$key`) <> '' THEN 1 ELSE COALESCE(qty, 0) END";
        }

        return 'COALESCE(qty, 0)';
    }

    public function forPeriod(?Carbon $from, ?Carbon $to = null, ?User $user = null, ?string $worker = null): array
    {
        $map = $this->sheets();
        $result = [];

        $workerVariants = $this->workerVariants($worker);
        $users = [];   // id автора => имя, на все вкладки
        $ready = ! $workerVariants && ! $user?->isWorker() ? StatsDaily::ready($map) : [];

        foreach ($map as $slug => $cfg) {
            $meta = $this->metaFor($cfg);
            $hasQty = $meta['hasQty'];
            $rule = $this->defectSql($cfg)['defect'];
            if (isset($ready[$slug])) {
                $q = StatsDaily::range('stats_daily', $slug, $from, $to, true)
                    ->selectRaw('created_by, SUM(total) AS c, SUM(defects) AS d, SUM(after_repair) AS r')->groupBy('created_by');
            } else {
                $q = $this->periodQuery($cfg, $from, $to, $user, $workerVariants);
                if (! $q) {
                    continue;
                }
                $amount = self::amountSql($cfg);
                $q->select('created_by')->selectRaw("SUM($amount) as c")->groupBy('created_by');
                if ($rule) {
                    $q->selectRaw("SUM(CASE WHEN {$rule['sql']} THEN $amount ELSE 0 END) as d", $rule['bindings']);
                }
                if ($hist = $this->hadDefectBeforeSql($cfg)) {
                    $q->selectRaw("SUM(CASE WHEN {$rule['sql']} THEN 0 WHEN {$hist['sql']} THEN 1 ELSE 0 END) as r",
                        [...$rule['bindings'], ...$hist['bindings']]);
                }
            }
            $rows = $q->orderBy('created_by')->get();

            $total = (int) $rows->sum('c');
            $defects = $rule ? (int) $rows->sum('d') : 0;

            // Имена авторов — общим запасом на все вкладки: догружаются только новые id
            $missing = array_diff($rows->pluck('created_by')->filter()->unique()->all(), array_keys($users));
            if ($missing) {
                $users += User::whereIn('id', $missing)->pluck('name', 'id')->all();
            }

            $perUser = [];
            foreach ($rows as $row) {
                $perUser[] = ['name' => $users[$row->created_by] ?? 'Удалён', 'count' => (int) $row->c];
            }
            usort($perUser, fn ($a, $b) => $b['count'] <=> $a['count']);

            $result[$slug] = [
                'title' => $cfg['title'],
                'total' => $total,
                'good' => $total - $defects,
                'defects' => $defects,
                'hasDefects' => $rule !== null, // есть ли у вкладки критерий брака
                // из исправных — после ремонта (только модули по S/N: раньше у того же номера был брак); null — не считается
                'afterRepair' => ! empty($cfg['group_by']) && $rule ? (int) $rows->sum('r') : null,
                'unit' => $hasQty ? 'шт.' : 'записей',
                'perUser' => $perUser,
            ];
        }

        return $result;
    }

    /**
     * Условие на запись модуля ('group_by', кронштейн): у того же S/N раньше (за всё время, не только за период)
     * была запись с браком — по тому же правилу брака, что и в сводке. null — у вкладки нет S/N или правила брака.
     *
     * @return array{sql: string, bindings: array}|null
     */
    private function hadDefectBeforeSql(array $cfg): ?array
    {
        $key = $cfg['group_by'] ?? null;
        $rule = $this->defectSql($cfg)['defect'];
        if (! $key || ! $rule || empty($cfg['model'])) {
            return null;
        }
        $t = (new $cfg['model'])->getTable();
        if ($t === 'camera_bracket_records' && StatsDaily::ready(['camera_bracket' => $cfg])) {
            return [
                'sql' => "`$t`.id IN (SELECT record_id FROM stats_board_history WHERE sheet = ? AND previous_defect = 1)",
                'bindings' => ['camera_bracket'],
            ];
        }

        $date = $this->metaFor($cfg)['dateField'];

        return [
            'sql' => "`$t`.id IN (SELECT id FROM (
                SELECT id, MAX(CASE WHEN {$rule['sql']} THEN 1 ELSE 0 END) OVER (
                    PARTITION BY LOWER(TRIM(`$key`)) ORDER BY `$date`, id
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                ) AS had_defect FROM `$t` WHERE TRIM(`$key`) <> ''
            ) AS history WHERE had_defect = 1)",
            'bindings' => $rule['bindings'],
        ];
    }

    public function totals(array $perSheet): array
    {
        $total = 0;
        $perUser = [];
        foreach ($perSheet as $data) {
            $total += $data['total'];
            foreach ($data['perUser'] as $u) {
                $perUser[$u['name']] = ($perUser[$u['name']] ?? 0) + $u['count'];
            }
        }
        arsort($perUser);

        return ['total' => $total, 'perUser' => $perUser];
    }

    /**
     * Борта ПГП за период: всего и по типам (УМН / МН / СОН / … из config/board_types.php).
     * null — если на участке нет ПГП. Фильтры те же, что у сводки (период, исполнитель, свои записи).
     *
     * @return array{total:int, delivered:int, types: array<string, array{label:string,total:int,delivered:int}>, none: array{total:int,delivered:int}}|null
     */
    /**
     * «Сдан после ремонта»: у того же фюзеляжа была более ранняя бракованная проверка.
     * Исследование необязательно — ремонт мог быть выполнен без его оформления.
     */
    private function afterRepairSql(string $table, string $dateField): string
    {
        if (StatsDaily::ready(['pgp' => $this->sheets()['pgp']])) {
            return "(`$table`.`status` = 'Сдан' AND (`$table`.after_research_id IS NOT NULL OR `$table`.id IN
                (SELECT record_id FROM stats_board_history WHERE sheet = 'pgp' AND previous_defect = 1)))";
        }
        $key = PgpKey::Fuselage->sql($table);
        $bad = self::NOT_DELIVERED_SQL;

        return "(`$table`.`status` = 'Сдан' AND (`$table`.after_research_id IS NOT NULL OR `$table`.id IN (
            WITH history AS (
                SELECT id, MAX(CASE WHEN $bad THEN 1 ELSE 0 END) OVER (
                    PARTITION BY $key ORDER BY `$dateField`, id
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
                ) AS had_defect FROM `$table` WHERE $key <> ''
            ) SELECT id FROM history WHERE had_defect = 1
        )))";
    }

    /** Записи ПГП с фильтрами карточек «Борта по типам». */
    private function boardQuery(array $cfg, ?Carbon $from, ?Carbon $to, ?User $user, ?string $worker, bool $onePerBoard = true)
    {
        // без полей исполнителей фильтр по ФИО не применяется (как и раньше в boardTypes)
        return $this->periodQuery($cfg, $from, $to, $user, $this->workerVariants($worker), $onePerBoard)
            ?? $this->periodQuery($cfg, $from, $to, $user, [], $onePerBoard);
    }

    private const NOT_DELIVERED_SQL = "(`status` IS NULL OR `status` <> 'Сдан')";

    /**
     * Борта за цифрой карточки «Борта по типам»: $type — код типа, '_none' (не указан) или null (все);
     * $kind = all | good (сдано) | defect (не сдано). null — на участке нет ПГП с типами.
     */
    public function boardRecords(?string $type, ?Carbon $from, ?Carbon $to, ?User $user, ?string $worker, string $kind = 'all', ?string $tech = null, bool $onePerBoard = true)
    {
        $cfg = $this->sheets()['pgp'] ?? null;
        if (! $cfg || empty($cfg['model']) || ! isset($cfg['fields']['board_type'])) {
            return null;
        }

        // «Брак с первого раза» — все первые проверки периода, даже если борт потом сдан после ремонта
        $first = $kind === 'first_defect';
        $q = $this->boardQuery($cfg, $from, $to, $user, $worker, $onePerBoard && ! $first);
        $table = $q->getModel()->getTable();
        $dateField = $this->metaFor($cfg)['dateField'];
        if ($first) {
            $this->rankChecks($q, $dateField, true);
            $q->whereRaw(self::NOT_DELIVERED_SQL);
        }
        if ($type === '_none') {
            $q->where(fn ($w) => $w->whereNull('board_type')->orWhere('board_type', ''));
        } elseif ($type !== null && $type !== '') {
            $q->where('board_type', $type);
        }

        // Карточки «Борта по технологам»: имя технолога или '_none' (не указан)
        if ($tech !== null && isset($cfg['fields']['technologist'])) {
            if ($tech === '_none') {
                $q->where(fn ($w) => $w->whereNull('technologist')->orWhere('technologist', ''));
            } else {
                $q->where('technologist', $tech);
            }
        }

        if ($kind === 'good') {
            $q->where('status', 'Сдан');
        } elseif ($kind === 'repaired') {
            $q->whereRaw($this->afterRepairSql($table, $dateField));
        } elseif ($kind === 'defect') {
            $q->where(fn ($w) => $w->whereNull('status')->orWhere('status', '<>', 'Сдан'));
        }

        return $q->orderByDesc($dateField)->orderByDesc('id');
    }

    /**
     * Борта ПГП за период по технологам (кто принял): всего и сдано, по убыванию числа бортов.
     * Фильтры те же, что у «Бортов по типам». null — на участке нет ПГП с полем технолога.
     *
     * @return array{techs: array<string, array{label:string,total:int,delivered:int}>, none: array{total:int,delivered:int}}|null
     */
    public function boardTechnologists(?Carbon $from, ?Carbon $to, ?User $user, ?string $worker = null): ?array
    {
        $cfg = $this->sheets()['pgp'] ?? null;
        if (! $cfg || empty($cfg['model']) || ! isset($cfg['fields']['technologist'])) {
            return null;
        }

        $daily = ! $user?->isWorker() && ($worker === null || $worker === '') && StatsDaily::ready(['pgp' => $cfg]);
        $rows = $daily ? StatsDaily::range('stats_daily', 'pgp', $from, $to, true)
            ->selectRaw("COALESCE(NULLIF(technologist, ''), '_none') AS t, SUM(total) AS total, SUM(delivered) AS delivered")
            ->groupBy('t')->get() : $this->boardQuery($cfg, $from, $to, $user, $worker)
            ->selectRaw("COALESCE(NULLIF(technologist, ''), '_none') as t")
            ->selectRaw('COUNT(*) as total')
            ->selectRaw("SUM(CASE WHEN status = 'Сдан' THEN 1 ELSE 0 END) as delivered")
            ->groupBy('t')
            ->get();

        $techs = [];
        $none = ['total' => 0, 'delivered' => 0];
        foreach ($rows as $row) {
            $item = ['total' => (int) $row->total, 'delivered' => (int) $row->delivered];
            if ($row->t === '_none') {
                $none = $item;
            } else {
                $techs[(string) $row->t] = ['label' => (string) $row->t] + $item;
            }
        }
        uasort($techs, fn ($a, $b) => [$b['total'], $a['label']] <=> [$a['total'], $b['label']]);

        return ['techs' => $techs, 'none' => $none];
    }

    public function boardTypes(?Carbon $from, ?Carbon $to, ?User $user, ?string $worker = null): ?array
    {
        $cfg = $this->sheets()['pgp'] ?? null;
        if (! $cfg || empty($cfg['model']) || ! isset($cfg['fields']['board_type'])) {
            return null;
        }

        if (! $user?->isWorker() && ($worker === null || $worker === '') && StatsDaily::ready(['pgp' => $cfg])) {
            $type = "COALESCE(NULLIF(board_type, ''), '_none')";
            $rows = StatsDaily::range('stats_daily', 'pgp', $from, $to, true)
                ->selectRaw("$type AS t, SUM(total) AS total, SUM(delivered) AS delivered, SUM(after_repair) AS after_repair")
                ->groupBy('t')->get()->keyBy('t');
            $firstRows = StatsDaily::range('stats_daily', 'pgp', $from, $to)
                ->selectRaw("$type AS t, SUM(first_total) AS total, SUM(first_defect) AS bad")
                ->where('first_total', '>', 0)->groupBy('t')->get()->keyBy('t');
        } else {
            $q = $this->boardQuery($cfg, $from, $to, $user, $worker);

            $table = (new $cfg['model'])->getTable();
            $dateField = $this->metaFor($cfg)['dateField'];
            $rows = $q->selectRaw("COALESCE(NULLIF(board_type, ''), '_none') as t")
                ->selectRaw('COUNT(*) as total')
                ->selectRaw("SUM(CASE WHEN status = 'Сдан' THEN 1 ELSE 0 END) as delivered")
                ->selectRaw('SUM(CASE WHEN '.$this->afterRepairSql($table, $dateField).' THEN 1 ELSE 0 END) as after_repair')
                ->groupBy('t')
                ->get()
                ->keyBy('t');

            // Первые проверки периода (без повторных после ремонта) и не сданные из них — «брак с первого раза»
            $firstQuery = $this->boardQuery($cfg, $from, $to, $user, $worker, false);
            $this->rankChecks($firstQuery, $dateField, true);
            $firstRows = $firstQuery
                ->selectRaw("COALESCE(NULLIF(board_type, ''), '_none') as t")
                ->selectRaw('COUNT(*) as total')
                ->selectRaw('SUM(CASE WHEN '.self::NOT_DELIVERED_SQL.' THEN 1 ELSE 0 END) as bad')
                ->groupBy('t')
                ->get()
                ->keyBy('t');

        }
        $row = fn ($k) => ['total' => (int) ($rows[$k]->total ?? 0), 'delivered' => (int) ($rows[$k]->delivered ?? 0), 'after_repair' => (int) ($rows[$k]->after_repair ?? 0),
            'first_total' => (int) ($firstRows[$k]->total ?? 0), 'first_defect' => (int) ($firstRows[$k]->bad ?? 0)];

        $types = [];
        foreach (BoardTypes::labels() as $code => $label) {
            $types[$code] = ['label' => $label] + $row($code);
        }
        // Тип, которого уже нет в справочнике, но он остался в записях, — тоже показываем
        foreach ($rows->keys()->merge($firstRows->keys())->unique() as $k) {
            if ($k !== '_none' && ! isset($types[$k])) {
                $types[$k] = ['label' => (string) $k] + $row($k);
            }
        }

        return [
            'total' => (int) $rows->sum('total'),
            'delivered' => (int) $rows->sum('delivered'),
            'after_repair' => (int) $rows->sum('after_repair'),   // из сданных — после ремонта
            'first_total' => (int) $firstRows->sum('total'),      // первых проверок за период
            'first_defect' => (int) $firstRows->sum('bad'),        // из них не сдано с первого раза
            'types' => $types,
            'none' => $row('_none'),
        ];
    }

    /**
     * Детализация по постам — считается в SQL (GROUP BY), без выгрузки всех записей в память.
     */
    public function byPosts(?Carbon $from, ?Carbon $to, ?User $user): array
    {
        $cfg = $this->sheets()['pgp'] ?? null;   // детализация по постам — только где есть ПГП
        if (! $cfg || empty($cfg['model'])) {
            return [];
        }

        $model = $cfg['model'];
        $table = (new $model)->getTable();
        $meta = $this->metaFor($cfg);

        $q = $model::query();
        $this->applyRange($q, $meta['dateField'], $from, $to);
        if ($user && $user->isWorker()) {
            $this->applyUserScope($q, $cfg, $user);
        }

        $rows = ! $user?->isWorker() && StatsDaily::ready(['pgp' => $cfg])
            ? StatsDaily::range('stats_posts_daily', 'pgp', $from, $to)->selectRaw('post_number, SUM(total) AS total, SUM(delivered) AS delivered')->groupBy('post_number')->get()
            : $q->select(
                'post_number',
                DB::raw('COUNT(*) as total'),
                DB::raw("SUM(CASE WHEN `status` = 'Сдан' THEN 1 ELSE 0 END) as delivered")
            )->groupBy('post_number')->get();

        $result = [];
        foreach ($rows as $row) {
            $post = $row->post_number ?? 'Без поста';
            $result[$post] = ['total' => (int) $row->total, 'delivered' => (int) $row->delivered];
        }

        uasort($result, function ($a, $b) {
            if ($b['delivered'] !== $a['delivered']) {
                return $b['delivered'] <=> $a['delivered'];
            }

            return $b['total'] <=> $a['total'];
        });

        return $result;
    }

    public function workerSummary(string $name, ?Carbon $from = null, ?Carbon $to = null): array
    {
        $key = $this->normalizeName($name);
        if ($key === '') {
            return [];
        }

        $sheets = $this->sheets();
        $ready = StatsDaily::ready($sheets);
        $out = [];
        foreach ($sheets as $slug => $cfg) {
            if (empty($cfg['model']) || ! class_exists($cfg['model'])) {
                continue;
            }

            $meta = $this->metaFor($cfg);
            if (empty($meta['workerFields'])) {
                continue;
            }

            $model = $cfg['model'];
            $hasQty = $meta['hasQty'];

            if (isset($ready[$slug])) {
                $total = StatsDaily::range('stats_workers_daily', $slug, $from, $to)->where('worker', $key)->sum('quantity');
            } else {
                $variants ??= $this->variantsForName($name);
                $q = $model::query();
                $this->applyRange($q, $meta['dateField'], $from, $to);
                $this->applyWorkerFilter($q, $meta['workerFields'], $variants);
                $total = $hasQty ? $q->sum(DB::raw(self::amountSql($cfg))) : $q->count();
            }
            if ($total > 0) {
                $out[$slug] = ['title' => $cfg['title'], 'total' => (int) $total, 'unit' => $hasQty ? 'шт.' : 'записей'];
            }
        }

        return $out;
    }

    public function workerBySheet(string $worker, ?Carbon $from = null, ?Carbon $to = null): array
    {
        return $this->workerSummary($worker, $from, $to);
    }

    public function workerRecords(
        string $worker,
        string $slug,
        ?Carbon $from = null,
        ?Carbon $to = null,
        int $limit = 500
    ): array {
        $cfg = $this->sheets()[$slug] ?? null;
        if (! $cfg || empty($cfg['model']) || ! class_exists($cfg['model'])) {
            return [];
        }

        $variants = $this->variantsForName($worker);
        if (empty($variants)) {
            return [];
        }

        $meta = $this->metaFor($cfg);
        if (empty($meta['workerFields'])) {
            return [];
        }

        $model = $cfg['model'];
        $key = $this->normalizeName($worker);

        $q = $model::query();
        $this->applyRange($q, $meta['dateField'], $from, $to);
        $this->applyWorkerFilter($q, $meta['workerFields'], $variants);

        $rows = $q->orderByDesc($meta['dateField'])->limit($limit)->get();

        $out = [];
        foreach ($rows as $row) {
            $matchedFields = [];
            foreach ($meta['workerFields'] as $field) {
                $value = trim((string) ($row->$field ?? ''));
                if ($value === '') {
                    continue;
                }
                foreach (WorkerNames::split($value) as $name) {
                    if ($this->normalizeName($name) === $key) {
                        $matchedFields[] = $field;
                        break;
                    }
                }
            }

            $dateVal = $row->{$meta['dateField']} ?? null;
            if ($dateVal instanceof \DateTimeInterface) {
                $dateStr = $dateVal->format('Y-m-d');
            } elseif ($dateVal) {
                $dateStr = substr((string) $dateVal, 0, 10);
            } else {
                $dateStr = null;
            }

            $out[] = [
                'id' => $row->id,
                'date' => $dateStr,
                'post' => $meta['hasPost'] ? ($row->post_number ?? null) : null,
                'status' => $meta['hasStatus'] ? ($row->status ?? null) : null,
                'qty' => $meta['hasQty'] ? ($row->qty ?? null) : null,
                'fault_code' => $meta['hasFault'] ? ($row->fault_code ?? null) : null,
                'fault_desc' => $meta['hasFault'] ? app(FaultCodeDescriptions::class)->describe($row->fault_code ?? null) : null,
                'worker_field' => implode(',', $matchedFields),
            ];
        }

        return $out;
    }

    /**
     * Зона 3 «Сводка по исполнителю» — по ВСЕМ вкладкам участка (раньше считалась только ПГП).
     * Имена сравниваются так же, как в детализации (App\Support\WorkerNames): разные написания
     * одного ФИО и несколько ФИО в одном поле считаются правильно. В список попадают только
     * активные сотрудники справочника.
     *
     * @return array{rows: list<array{name: string, cnt: int}>, total: int, days: array<string,int>, workerDays: array<string, array<string,int>>}
     */
    public function executorsOverview(?Carbon $from, ?Carbon $to): array
    {
        $key = 'stats.executors.v2.'.app(SectionContext::class)->cacheKey().'.'.Pulse::version('stats').'.'.($from?->toDateString() ?? '-').'_'.($to?->toDateString() ?? '-');

        return StatsCache::remember($key, 120, function () use ($from, $to) {
            $directory = [];
            foreach ($this->listWorkers() as $name) {
                $workerId = $this->normalizeName((string) $name);
                if ($workerId !== '') {
                    $directory[$workerId] = $name;
                }
            }

            $counts = [];
            $workerDays = [];
            $parsed = ['' => []];
            $days = [];
            $total = 0;
            $sheets = $this->sheets();
            $ready = StatsDaily::ready($sheets);
            foreach ($sheets as $slug => $cfg) {
                if (isset($ready[$slug])) {
                    $daily = StatsDaily::range('stats_workers_daily', $slug, $from, $to)
                        ->whereNotNull('worker')->select(['record_date', 'worker', 'participations']);
                    foreach ($daily->cursor() as $row) {
                        $date = $row->record_date;
                        $count = (int) $row->participations;
                        if ($row->worker === '') {
                            $total += $count;
                            $days[$date] = ($days[$date] ?? 0) + $count;
                        } elseif (isset($directory[$row->worker])) {
                            $name = $directory[$row->worker];
                            $counts[$name] = ($counts[$name] ?? 0) + $count;
                            $workerDays[$name][$date] = ($workerDays[$name][$date] ?? 0) + $count;
                        }
                    }

                    continue;
                }
                if (empty($cfg['model']) || ! class_exists($cfg['model'])) {
                    continue;
                }
                $meta = $this->metaFor($cfg);
                if (empty($meta['workerFields'])) {
                    continue;
                }

                $model = $cfg['model'];
                $dateField = $meta['dateField'];
                $base = $model::query()->toBase();
                $this->applyRange($base, $dateField, $from, $to);
                // Группируем по всей бригаде, чтобы повтор одного ФИО в разных полях не удваивал участие.
                $groups = $base->where(function ($w) use ($meta) {
                    foreach ($meta['workerFields'] as $f) {
                        $w->orWhere(fn ($x) => $x->whereNotNull($f)->where($f, '!=', ''));
                    }
                })->select($meta['workerFields'])->selectRaw("DATE($dateField) AS d, COUNT(*) AS c")
                    ->groupBy('d', ...$meta['workerFields'])->cursor();
                foreach ($groups as $row) {
                    $date = substr((string) $row->d, 0, 10);
                    $count = (int) $row->c;
                    $days[$date] = ($days[$date] ?? 0) + $count;
                    $total += $count;
                    $seen = [];
                    foreach ($meta['workerFields'] as $field) {
                        $value = (string) $row->$field;
                        $parsed[$value] ??= array_map($this->normalizeName(...), WorkerNames::split($value));
                        foreach ($parsed[$value] as $workerId) {
                            if (isset($seen[$workerId]) || ! isset($directory[$workerId])) {
                                continue;
                            }
                            $seen[$workerId] = true;
                            $name = $directory[$workerId];
                            $counts[$name] = ($counts[$name] ?? 0) + $count;
                            $workerDays[$name][$date] = ($workerDays[$name][$date] ?? 0) + $count;
                        }
                    }
                }
            }

            ksort($counts, SORT_STRING);
            arsort($counts);
            $rows = [];
            foreach ($counts as $name => $cnt) {
                $rows[] = ['name' => (string) $name, 'cnt' => $cnt];
            }

            return ['rows' => $rows, 'total' => $total, 'days' => $days, 'workerDays' => $workerDays];
        });
    }

    public function listWorkers(): array
    {
        return Employee::query()
            ->active()
            ->orderBy('short_name')
            ->pluck('short_name')
            ->all();
    }

    /** Личный доступ ограничен точным ФИО: нормализация может объединить однофамильцев. */
    public function workerVariantsForUser(?User $user): array
    {
        if (! $user) {
            return [];
        }

        $name = trim((string) (Employee::query()->where('user_id', $user->id)->value('short_name') ?? ''));

        return $name === '' ? [] : [$name];
    }

    /**
     * Ограничить выборку записями, где пользователь указан исполнителем
     * (worker1..5). Если привязки к сотруднику нет — откат на created_by.
     */
    public function applyUserScope($query, array $cfg, User $user): void
    {
        $variants = $this->workerVariantsForUser($user);
        $meta = $this->metaFor($cfg);

        if (empty($variants) || empty($meta['workerFields'])) {
            $query->where('created_by', $user->id);

            return;
        }

        $this->applyWorkerFilter($query, $meta['workerFields'], $variants);
    }

    /**
     * SQL-фрагмент (с ведущим " AND ") для тех же условий в сырых запросах.
     *
     * @return array{sql: string, bindings: array}
     */
    public function workerScopeSql(array $cfg, ?User $user): array
    {
        if (! $user || ! $user->isWorker()) {
            return ['sql' => '', 'bindings' => []];
        }

        $variants = $this->workerVariantsForUser($user);
        $fields = $this->metaFor($cfg)['workerFields'];

        if (empty($variants) || empty($fields)) {
            return ['sql' => ' AND `created_by` = ?', 'bindings' => [$user->id]];
        }

        $parts = [];
        $bindings = [];
        foreach ($fields as $field) {
            $parts[] = "`$field` IN (".implode(',', array_fill(0, count($variants), '?')).')';
            foreach ($variants as $variant) {
                $bindings[] = $variant;
            }
        }

        return ['sql' => ' AND ('.implode(' OR ', $parts).')', 'bindings' => $bindings];
    }

    private function variantsForName(string $name): array
    {
        $index = $this->workersIndex();
        $key = $this->normalizeName($name);
        if ($key === '') {
            return [];
        }

        return $index[$key]['variants'] ?? [$name];
    }

    /** Одно ФИО в разных написаниях → один ключ (App\Support\WorkerNames). */
    private function normalizeName(string $name): string
    {
        return ($this->names ??= new WorkerNames)->id($name) ?? '';
    }

    /**
     * Индекс написаний ФИО по всем таблицам — тяжёлый, поэтому кешируется.
     */
    private function workersIndex(): array
    {
        $key = 'stats.workers_index.v4.'.app(SectionContext::class)->cacheKey().'.'.Pulse::version('stats');
        if ($this->indexKey === $key && $this->workersIndex !== null) {
            return $this->workersIndex;
        }
        $this->indexKey = $key;
        $this->names = new WorkerNames;

        return $this->workersIndex = StatsCache::remember($key, 120, function () {
            $index = [];
            $seen = ['' => true];

            foreach ($this->sheets() as $cfg) {
                if (empty($cfg['model']) || ! class_exists($cfg['model'])) {
                    continue;
                }

                $fields = $this->metaFor($cfg)['workerFields'];
                if (empty($fields)) {
                    continue;
                }

                $model = $cfg['model'];
                foreach ($model::query()->toBase()->select($fields)->cursor() as $row) {
                    foreach ($fields as $f) {
                        $fullValue = (string) ($row->$f ?? '');
                        if (isset($seen[$fullValue])) {
                            continue;
                        }
                        $seen[$fullValue] = true;
                        foreach (WorkerNames::split($fullValue) as $part) {
                            $key = $this->normalizeName($part);
                            if ($key === '') {
                                continue;
                            }
                            $index[$key]['variants'][$fullValue] = true;
                        }
                    }
                }
            }

            foreach ($index as $key => $data) {
                $index[$key]['variants'] = array_keys($data['variants']);
            }

            return $index;
        });
    }
}
