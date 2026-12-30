<?php

namespace App\Services;

use App\Support\PgpKey;
use App\Support\StatsCache;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Query\JoinClause;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\DB;

/**
 * Рекламации ПГП текущего участка: записи, которые по общему правилу брака (StatsService::defectSql)
 * считаются браком, и которые технолог ещё не отметил как обработанные.
 */
class PgpComplaints
{
    public function __construct(private SectionContext $sections, private StatsService $stats) {}

    /** Вкладка ПГП текущего участка или null, если её нет. */
    public function cfg(): ?array
    {
        return $this->sections->sheets()['pgp'] ?? null;
    }

    public function openQuery(): ?Builder
    {
        $cfg = $this->cfg();
        if (! $cfg) return null;

        $query = $cfg['model']::query()->where('tech_processed', false);
        $rule = $this->stats->defectSql($cfg)['defect'];
        if (! $rule) return $query->whereRaw('1 = 0');

        $query->whereRaw($rule['sql'], $rule['bindings']);

        return $this->withoutPassedLater($query);
    }

    /**
     * Убирает брак, после которого борт уже прошёл ПГП: есть более поздняя запись «Сдан»
     * с тем же № моторамы или № фюзеляжа (как в App\Services\BoardHistory — номер борта не учитывается,
     * он при ремонте переходит на другой борт). «Позже» — по дате записи, в один день — по id.
     */
    private function withoutPassedLater(Builder $query): Builder
    {
        $table = $query->getModel()->getTable();
        // «Настоящий» номер: от 4 знаков и есть цифра (переносимо для MySQL и SQLite — без REGEXP)
        $real = fn (string $col) => "p.`$col` IS NOT NULL AND LENGTH(p.`$col`) >= 4 AND ("
            . implode(' OR ', array_map(fn ($d) => "p.`$col` LIKE '%$d%'", range(0, 9))) . ')';

        $query->from("$table as p")->select('p.*');
        foreach (PgpKey::cases() as $key) {
            $column = $key->value;
            $norm = $key->sql($table);
            $current = $key->sql('p');
            $alias = "passed_$column";
            // Сохраняем точное совпадение исходного номера: разные пробелы не закрывают чужой брак.
            $ranked = DB::table($table)->where('status', 'Сдан')->whereRaw("$norm <> ''")
                ->selectRaw("$norm AS norm, `$column` AS original_number, id AS passed_id, record_date AS passed_date,
                    ROW_NUMBER() OVER (PARTITION BY $norm, `$column` ORDER BY record_date DESC, id DESC) AS rn");

            $query->leftJoinSub($ranked, $alias, function (JoinClause $join) use ($alias, $column, $current, $real) {
                $join->where("$alias.rn", 1)
                    ->whereRaw("$alias.norm = $current")
                    ->on("$alias.original_number", '=', "p.$column")
                    ->whereRaw($real($column))
                    ->whereRaw("($alias.passed_date > p.record_date OR
                        ($alias.passed_date = p.record_date AND $alias.passed_id > p.id))");
            })->whereNull("$alias.passed_id");
        }

        return $query;
    }

    /**
     * Число для меню кешируется на минуту по участку; при сохранении / удалении записи ПГП кеш сбрасывается.
     */
    public function openCount(): int
    {
        if (! $this->cfg()) return 0;
        $key = 'pgp-complaints:' . Cache::get(self::VERSION_KEY, 0) . ':' . ($this->sections->current()?->id ?? 0);

        return (int) StatsCache::remember($key, 60, fn () => $this->openQuery()?->count() ?? 0);
    }

    private const VERSION_KEY = 'pgp-complaints:ver';

    /** Сбросить кеш числа рекламаций (на всех участках сразу — новой версией ключа). */
    public static function flushCount(): void
    {
        Cache::forever(self::VERSION_KEY, (int) Cache::get(self::VERSION_KEY, 0) + 1);
    }
}
