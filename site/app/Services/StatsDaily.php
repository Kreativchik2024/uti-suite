<?php

declare(strict_types=1);

namespace App\Services;

use Carbon\Carbon;
use Illuminate\Database\Query\Builder;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

final class StatsDaily
{
    public static function version(array $cfg): string
    {
        return hash('sha256', serialize(['daily-v4-worker-quantity', $cfg['model'], $cfg['group_by'] ?? null,
            $cfg['defect_fields'] ?? null, array_map(fn ($f) => [$f['type'] ?? null, $f['options'] ?? null], $cfg['fields']),
            StatsService::DEFECT_VALUES, config('achievements.note_length'), config('achievements.skip_sheets')]));
    }

    /** При первом запуске, незаконченной сборке или правке исходников читаем оригиналы. */
    public static function ready(array $sheets): array
    {
        if (! $sheets || ! Schema::hasTable('stats_versions')) {
            return [];
        }
        $versions = DB::table('stats_versions')->whereNotIn('sheet', DB::table('stats_pending')->select('sheet'))
            ->pluck('version', 'sheet');

        return array_filter($sheets, fn ($cfg, $slug) => isset($versions[$slug]) && $versions[$slug] === self::version($cfg), ARRAY_FILTER_USE_BOTH);
    }

    public static function range(string $table, string $sheet, ?Carbon $from, ?Carbon $to, bool $latest = false): Builder
    {
        $query = DB::table($table)->where('sheet', $sheet);
        $field = $table === 'stats_repairs_daily' ? 'repair_date' : 'record_date';
        if ($from) {
            $query->where($field, '>=', $from->toDateString());
        }
        if ($to) {
            $query->where($field, '<=', $to->toDateString());
        }
        if ($latest) {
            $query->where(function (Builder $q) use ($to) {
                $q->whereNull('next_date');
                if ($to) {
                    $q->orWhere('next_date', '>', $to->toDateString());
                }
            });
        }

        return $query;
    }
}
