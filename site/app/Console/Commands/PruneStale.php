<?php

namespace App\Console\Commands;

use Illuminate\Console\Command;
use Illuminate\Support\Facades\DB;

/**
 * Служебные таблицы, которые только растут:
 *  - license_checks — журнал проверок лицензий флешеров, старше 90 дней;
 *  - game_sessions — брошенные (playing) и проигранные партии старше 30 дней.
 *    Выигранный сапёр и законченная змейка остаются: по ним турнирная таблица «Всё время»;
 *  - battleship_games — отклонённые, отменённые, брошенные и выигранные компьютером партии старше 30 дней.
 *    Победы сотрудников (winner_id) остаются — тоже для таблицы «Всё время»;
 *  - active_worker_sessions — отметки «занят», от которых сутки не было сигнала (вкладку закрыли без выхода).
 */
class PruneStale extends Command
{
    protected $signature = 'uti:prune-stale';

    protected $description = 'Очистить старые проверки лицензий, брошенные игры и мёртвые отметки исполнителей';

    public function handle(): int
    {
        $month = now()->subDays(30);

        $counts = [
            'проверки лицензий' => DB::table('license_checks')->where('checked_at', '<', now()->subDays(90))->delete(),
            'партии сапёра/змейки' => DB::table('game_sessions')->whereIn('status', ['playing', 'lost'])
                ->where('started_at', '<', $month)->delete(),
            'морской бой' => DB::table('battleship_games')->where('updated_at', '<', $month)
                ->where(fn ($q) => $q->whereIn('status', ['invited', 'placing', 'playing', 'declined', 'cancelled'])
                    ->orWhere(fn ($w) => $w->where('status', 'finished')->whereNull('winner_id')))
                ->delete(),
            'отметки исполнителей' => DB::table('active_worker_sessions')->where('last_heartbeat_at', '<', now()->subDay())->delete(),
        ];

        foreach ($counts as $what => $n) {
            $this->line("Удалено ({$what}): {$n}");
        }

        return self::SUCCESS;
    }
}
