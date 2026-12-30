<?php

namespace App\Support;

use App\Services\ShiftReport;
use Carbon\Carbon;
use Illuminate\Database\Eloquent\Builder;

/**
 * Быстрый период над списком записей: «Сегодня / Смена / Неделя» (?period=today|shift|week).
 *  today — дата записи сегодня;
 *  shift — текущая смена из config/shifts.php по времени внесения (created_at), как в отчёте за смену;
 *  week  — дата записи за последние 7 дней, включая сегодня.
 * Без поля «Дата» (record_date) сегодня и неделя считаются по времени внесения.
 */
final class RecordPeriod
{
    public const OPTIONS = ['today' => 'Сегодня', 'shift' => 'Смена', 'week' => 'Неделя'];

    public static function normalize(mixed $value): ?string
    {
        return is_string($value) && isset(self::OPTIONS[$value]) ? $value : null;
    }

    /** Текущая смена: [начало, конец, номер]. Ночная после полуночи — смена, начавшаяся вчера. */
    public static function currentShift(?Carbon $now = null): array
    {
        $now ??= now();
        foreach ([$now->copy()->startOfDay(), $now->copy()->subDay()->startOfDay()] as $day) {
            foreach (array_keys(config('shifts.list', [])) as $n) {
                [$from, $to] = ShiftReport::bounds($day, (int) $n);
                if ($now->gte($from) && $now->lt($to)) return [$from, $to, (int) $n];
            }
        }
        [$from, $to] = ShiftReport::bounds($now->copy()->startOfDay(), 1);

        return [$from, $to, 1];
    }

    /** Подпись для подсказки: «Дневная 08:00–20:00». */
    public static function shiftLabel(): string
    {
        [$from, $to, $n] = self::currentShift();

        return (config("shifts.list.$n.name") ?? 'Смена') . ' ' . $from->format('H:i') . '–' . $to->format('H:i');
    }

    public static function apply(Builder $query, array $cfg, ?string $period): void
    {
        if ($period === null) return;
        $table = $query->getModel()->getTable();
        $byDate = array_key_exists('record_date', $cfg['fields']);

        if ($period === 'shift') {
            [$from, $to] = self::currentShift();
            $query->where("$table.created_at", '>=', $from)->where("$table.created_at", '<', $to);
            return;
        }

        $from = $period === 'week' ? now()->subDays(6)->startOfDay() : now()->startOfDay();
        $to = now()->addDay()->startOfDay();
        $col = $byDate ? "$table.record_date" : "$table.created_at";
        // Диапазоном, а не DATE(col): работает индекс по дате
        $query->where($col, '>=', $byDate ? $from->toDateString() : $from)
              ->where($col, '<', $byDate ? $to->toDateString() : $to);
    }
}
