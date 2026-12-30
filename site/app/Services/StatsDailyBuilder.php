<?php

declare(strict_types=1);

namespace App\Services;

use App\Support\PgpKey;
use App\Support\WorkerNames;
use Illuminate\Database\Query\Builder;
use Illuminate\Support\Facades\DB;

final class StatsDailyBuilder
{
    public function __construct(private StatsService $stats, private AchievementTally $tally) {}

    /** @return array<string,int> Вкладка => число изменившихся дней. */
    public function refresh(bool $verify = false): array
    {
        $result = [];
        foreach (config('sheets.map') as $slug => $cfg) {
            if (! isset($cfg['model'], $cfg['fields']['record_date'])) {
                continue;
            }
            $version = StatsDaily::version($cfg);
            $versions = DB::table('stats_versions')->where('sheet', $slug);
            $current = $versions->value('version');
            $pending = DB::table('stats_pending')->where('sheet', $slug)->pluck('revision', 'record_date')->all();
            $full = $verify || $version !== $current || isset($pending['1000-01-01']);
            if (! $full && ! $pending) {
                continue;
            }
            if ($current === null) {
                DB::table('stats_versions')->insertOrIgnore(['sheet' => $slug, 'version' => 'building']);
            }
            $result[$slug] = DB::transaction(function () use ($slug, $cfg, $pending, $versions, $version, $full) {
                $changed = $this->sheet($slug, $cfg, $full ? null : array_keys($pending));
                // Правка во время расчёта не должна потеряться.
                foreach ($pending as $date => $revision) {
                    DB::table('stats_pending')->where('sheet', $slug)->where('record_date', $date)->where('revision', $revision)->delete();
                }
                $versions->update(['version' => $version]);

                return $changed;
            }, 3);
        }

        return $result;
    }

    private function sheet(string $slug, array $cfg, ?array $dates): int
    {
        $table = (new $cfg['model'])->getTable();
        $rules = $this->stats->defectSql($cfg);
        $board = $slug === 'pgp';
        $serial = $board || isset($cfg['group_by']);
        $changed = $serial ? $this->history($slug, $table, $cfg, $rules['defect'], $dates) : [];
        if ($dates === null) {
            $dates = DB::table($table)->selectRaw('DISTINCT DATE(record_date) AS d')->pluck('d')->all();
            foreach (['stats_daily', 'stats_workers_daily', 'stats_defects_daily', 'stats_posts_daily', 'stats_repairs_daily'] as $target) {
                $dates = array_merge($dates, DB::table($target)->where('sheet', $slug)->distinct()->pluck('record_date')->all());
            }
        }
        $dates = array_unique([...$dates, ...array_keys($changed)]);
        sort($dates);
        foreach (array_chunk($dates, 14) as $days) {
            $source = DB::table($table)->whereIn($this->dayColumn($table), $days);
            $rows = (clone $source)->selectRaw("DATE(`$table`.record_date) AS record_date, created_by")
                ->groupByRaw("DATE(`$table`.record_date), created_by");
            $amount = StatsService::amountSql($cfg);
            $bad = $rules['defect']['sql'] ?? '0';
            $rows->selectRaw("SUM($amount) AS total, SUM(CASE WHEN $bad THEN $amount ELSE 0 END) AS defects", $rules['defect']['bindings'] ?? []);
            if ($serial) {
                $rows->join('stats_board_history AS h', fn ($j) => $j->on('h.record_id', '=', "$table.id")->where('h.sheet', $slug))
                    ->addSelect('h.next_date')->groupBy('h.next_date');
                if ($board) {
                    $rows->addSelect('board_type', 'technologist')->groupBy('board_type', 'technologist')
                        ->selectRaw("SUM(CASE WHEN status = 'Сдан' THEN 1 ELSE 0 END) AS delivered,
                            SUM(CASE WHEN status = 'Сдан' AND (after_research_id IS NOT NULL OR h.previous_defect = 1) THEN 1 ELSE 0 END) AS after_repair,
                            SUM(CASE WHEN after_research_id IS NULL THEN h.first_check ELSE 0 END) AS first_total,
                            SUM(CASE WHEN after_research_id IS NULL AND h.defect = 1 THEN h.first_check ELSE 0 END) AS first_defect");
                } else {
                    $rows->selectRaw('SUM(CASE WHEN h.defect = 0 THEN h.previous_defect ELSE 0 END) AS after_repair');
                }
            }
            $changed += $this->sync('stats_daily', $slug, $days, $rows->cursor());
            $fixed = $rules['fixed']['sql'] ?? '0';
            $codes = (clone $source)->selectRaw("DATE(record_date) AS record_date, COUNT(*) AS total,
                SUM(CASE WHEN $bad THEN 1 ELSE 0 END) AS defects, SUM(CASE WHEN $fixed THEN 1 ELSE 0 END) AS fixed",
                [...($rules['defect']['bindings'] ?? []), ...($rules['fixed']['bindings'] ?? [])])->groupByRaw('DATE(record_date)');
            if (isset($cfg['fields']['fault_code'])) {
                $codes->addSelect('fault_code')->groupBy('fault_code');
            }
            $changed += $this->sync('stats_defects_daily', $slug, $days, $codes->cursor());
            if ($board) {
                $posts = (clone $source)->selectRaw("DATE(record_date) AS record_date, post_number, COUNT(*) AS total,
                    SUM(CASE WHEN status = 'Сдан' THEN 1 ELSE 0 END) AS delivered")->groupByRaw('DATE(record_date), post_number');
                $changed += $this->sync('stats_posts_daily', $slug, $days, $posts->cursor());
            }
            if ($slug === 'research') {
                $changed += $this->sync('stats_repairs_daily', $slug, $days, $this->repairs($source));
            }
            $changed += $this->sync('stats_workers_daily', $slug, $days, $this->workers($source, $slug, $cfg, $days, $amount));
        }

        return count($changed);
    }

    private function dayColumn(string $table): mixed
    {
        return DB::getDriverName() === 'sqlite' ? DB::raw("DATE(`$table`.record_date)") : "$table.record_date";
    }

    /** При переносе и смене номера пересчитываются обе цепочки, включая прежнего соседа. */
    private function history(string $slug, string $table, array $cfg, ?array $rule, ?array $dates): array
    {
        $key = $slug === 'pgp' ? PgpKey::Fuselage->sql($table) : "LOWER(TRIM(`{$cfg['group_by']}`))";
        $source = DB::table($table);
        $old = DB::table('stats_board_history')->where('sheet', $slug);
        if ($dates !== null && count($dates) <= 14) {
            $keys = (clone $source)->whereIn($this->dayColumn($table), $dates)->selectRaw("$key AS serial")->pluck('serial')
                ->merge((clone $old)->whereIn('record_date', $dates)->pluck('serial'))->filter(fn ($v) => $v !== null && $v !== '')->all();
            $keys = array_values(array_unique($keys, SORT_STRING));
            if (count($keys) < 30000) {
                $source->where(fn ($q) => $q->whereIn($this->dayColumn($table), $dates)->orWhereIn(DB::raw($key), $keys));
                $old->where(fn ($q) => $q->whereIn('record_date', $dates)->orWhereIn('serial', $keys));
            }
        }
        $bad = $slug === 'pgp' ? "status IS NULL OR status <> 'Сдан'" : $rule['sql'];
        $window = "PARTITION BY $key ORDER BY record_date, id";
        if ($slug === 'pgp') {
            $source->leftJoin('imported_records AS imp', fn ($j) => $j->on('imp.record_id', '=', "$table.id")->where('imp.sheet', 'pgp'))
                ->selectRaw("MAX(CASE WHEN imp.record_id IS NOT NULL THEN NULL WHEN $bad THEN 1 ELSE 0 END)
                    OVER ($window ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS previous_site_defect");
        }
        $source->selectRaw("id AS record_id, DATE(record_date) AS record_date, $key AS serial,
            CASE WHEN $key <> '' THEN LEAD(DATE(record_date)) OVER ($window) END AS next_date,
            CASE WHEN $key <> '' AND ROW_NUMBER() OVER ($window) > 1 THEN 0 ELSE 1 END AS first_check,
            CASE WHEN $key <> '' THEN COALESCE(MAX(CASE WHEN $bad THEN 1 ELSE 0 END)
                OVER ($window ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) ELSE 0 END AS previous_defect,
            CASE WHEN $bad THEN 1 ELSE 0 END AS defect", $slug === 'pgp' ? [] : [...$rule['bindings'], ...$rule['bindings']]);
        $changed = $batch = $remove = [];
        $existing = $old->orderBy('record_id')->cursor()->getIterator();
        $incoming = $source->orderBy('id')->cursor()->getIterator();
        while ($existing->valid() || $incoming->valid()) {
            $before = $existing->current();
            $row = $incoming->current();
            if ($before && (! $row || $before->record_id < $row->record_id)) {
                $changed[$before->record_date] = true;
                $remove[] = $before->record_id;
                $existing->next();
            } else {
                $data = ['sheet' => $slug] + (array) $row;
                $incoming->next();
                if ($before && $before->record_id == $row->record_id) {
                    $existing->next();
                    if ($this->fingerprint((array) $before) === $this->fingerprint($data)) {
                        continue;
                    }
                    $changed[$before->record_date] = true;
                }
                $changed[$row->record_date] = true;
                $batch[] = $data;
            }
            if (count($batch) === 100) {
                DB::table('stats_board_history')->upsert($batch, ['sheet', 'record_id']);
                $batch = [];
            }
        }
        if ($batch) {
            DB::table('stats_board_history')->upsert($batch, ['sheet', 'record_id']);
        }
        foreach (array_chunk($remove, 500) as $ids) {
            DB::table('stats_board_history')->where('sheet', $slug)->whereIn('record_id', $ids)->delete();
        }

        return $changed;
    }

    private function workers(Builder $source, string $slug, array $cfg, array $days, string $amount): iterable
    {
        $fields = array_values(array_intersect(['worker1', 'worker2', 'worker3', 'worker4', 'worker5'], array_keys($cfg['fields'])));
        if (! $fields) {
            return;
        }
        $names = new WorkerNames;
        $parsed = $counts = [];
        $table = (new $cfg['model'])->getTable();
        $groups = (clone $source)->leftJoin('imported_records as imp', fn ($join) => $join
            ->on('imp.record_id', '=', "$table.id")->where('imp.sheet', $slug))
            ->select($fields)->selectRaw("DATE(record_date) AS d, COUNT(*) AS c, SUM($amount) AS qty,
                SUM(CASE WHEN imp.record_id IS NOT NULL THEN $amount ELSE 0 END) AS imported_qty")
            ->where(function ($q) use ($fields) {
                foreach ($fields as $field) {
                    $q->orWhere($field, '<>', '');
                }
            })->groupBy('d', ...$fields);
        foreach ($groups->cursor() as $row) {
            $team = ['' => true];
            foreach ($fields as $field) {
                $raw = (string) $row->$field;
                $parsed[$raw] ??= array_map($names->id(...), WorkerNames::split($raw));
                foreach ($parsed[$raw] as $key) {
                    if ($key) {
                        $team[$key] = true;
                    }
                }
            }
            foreach ($team as $key => $_) {
                $counts[$row->d][$key] ??= [0, 0, 0];
                $counts[$row->d][$key][0] += (int) $row->c;
                $counts[$row->d][$key][1] += (int) $row->qty;
                $counts[$row->d][$key][2] += (int) $row->imported_qty;
            }
        }
        // Статистика и достижения читают одну строку исполнителя за день и одно поле quantity.
        foreach ($this->tally->daily($slug, $cfg, $days) as $date => $workers) {
            foreach ($workers as $id => $metrics) {
                $name = $metrics['worker'];
                [$participations, $quantity, $metrics['imported_quantity']] = $counts[$date][$name];
                unset($counts[$date][$name], $metrics['worker']);
                $values = $metrics['sheets'][$slug]['days'][$date];
                unset($values['items']);
                // PDO приводит float к строке с precision=14. Для долей бригады сохраняем все значащие цифры.
                $values['units'] = json_encode($values['units'], JSON_THROW_ON_ERROR);
                unset($metrics['sheets'], $metrics['repair_days'], $metrics['repaired']);
                yield ['record_date' => $date, 'worker' => $name, 'participations' => $participations, 'quantity' => $quantity,
                    'employee_id' => $id, 'metrics' => json_encode(array_filter($metrics), JSON_THROW_ON_ERROR)] + $values;
            }
        }
        foreach ($counts as $date => $workers) {
            foreach ($workers as $name => [$participations, $quantity]) {
                yield ['record_date' => $date, 'worker' => $name, 'participations' => $participations, 'quantity' => $quantity];
            }
        }
    }

    private function repairs(Builder $source): iterable
    {
        yield from (clone $source)->where('repair_status', 'conveyor')
            ->selectRaw("DATE(record_date) AS record_date, DATE(record_date) AS repair_date, 'conveyor' AS action, category, COUNT(*) AS total")
            ->groupByRaw('1, 2, 4')->cursor();
        $items = (clone $source)->join('research_repair_items as ri', 'ri.research_record_id', '=', 'research_records.id')
            ->where('ri.label', '<>', '')->whereIn('ri.action', ['repair', 'replacement'])
            ->selectRaw('DATE(record_date) AS record_date, DATE(COALESCE(ri.repaired_at, ri.created_at)) AS repair_date,
                ri.label, ri.action, category, COUNT(*) AS total')->groupByRaw('1, 2, 3, 4, 5');
        yield from $items->cursor();
        $legacy = (clone $source)->whereNotExists(fn ($q) => $q->from('research_repair_items')->whereColumn('research_record_id', 'research_records.id'));
        yield from (clone $legacy)->where('repair_item', '<>', '')->whereIn('repair_action', ['repair', 'replacement'])
            ->selectRaw('DATE(record_date) AS record_date, DATE(record_date) AS repair_date, repair_item AS label, repair_action AS action, category, COUNT(*) AS total')
            ->groupByRaw('1, 2, 3, 4, 5')->cursor();
        yield from $legacy->where('repair_status', 'conveyor')
            ->where(fn ($q) => $q->whereNull('repair_action')->orWhereNull('repair_item')->orWhere('repair_item', ''))
            ->selectRaw("DATE(record_date) AS record_date, DATE(record_date) AS repair_date, 'unspecified' AS action, COUNT(*) AS total")
            ->groupByRaw('1, 2')->cursor();
    }

    /** Сверка множеств строк за каждый день; совпавшие дни не перезаписываем. */
    private function sync(string $table, string $slug, array $days, iterable $source): array
    {
        $query = DB::table($table)->where('sheet', $slug);
        $actual = $expected = $changed = [];
        foreach ((clone $query)->whereIn('record_date', $days)->cursor() as $row) {
            $actual[$row->record_date][] = $this->fingerprint((array) $row);
        }
        foreach ($source as $row) {
            $data = ['sheet' => $slug] + (array) $row;
            $expected[$data['record_date']][] = $data;
        }
        foreach ($days as $date) {
            $rows = $expected[$date] ?? [];
            $before = $actual[$date] ?? [];
            $after = array_map($this->fingerprint(...), $rows);
            sort($before);
            sort($after);
            if ($before === $after) {
                continue;
            }
            $changed[$date] = true;
            (clone $query)->where('record_date', $date)->delete();
            $groups = [];
            foreach ($rows as $data) {
                $groups[implode(',', array_keys($data))][] = $data;
            }
            foreach ($groups as $group) {
                foreach (array_chunk($group, 80) as $batch) {
                    DB::table($table)->insert($batch);
                }
            }
        }

        return $changed;
    }

    private function fingerprint(array $row): string
    {
        if (isset($row['units'])) {
            $row['units'] = json_encode((float) $row['units'], JSON_THROW_ON_ERROR);
        }
        foreach (['total', 'defects', 'after_repair', 'first_total', 'first_defect', 'delivered', 'participations', 'quantity', 'operations', 'units'] as $field) {
            if (isset($row[$field]) && (float) $row[$field] === 0.0) {
                unset($row[$field]);
            }
        }
        ksort($row);

        return hash('xxh128', serialize(array_map('strval', array_filter($row, fn ($v) => $v !== null))));
    }
}
