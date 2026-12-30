<?php

namespace App\Console\Commands;

use App\Services\Achievements;
use App\Services\AchievementTally;
use App\Services\StatsDailyBuilder;
use App\Support\Pulse;
use Illuminate\Console\Command;
use Illuminate\Support\Facades\Cache;

class RefreshStatsDaily extends Command
{
    protected $signature = 'stats:refresh-daily {--verify : Сверить все дни с исходными записями и исправить расхождения}';

    protected $description = 'Обновить дневные итоги статистики по изменённым записям';

    public function handle(StatsDailyBuilder $builder): int
    {
        $result = Cache::lock('stats.daily.refresh', 7200)->get(fn () => $builder->refresh($this->option('verify')));
        if ($result === false) {
            $this->info('Идёт обновление дневных итогов.');

            return self::SUCCESS;
        }
        if (array_sum($result)) {
            foreach (array_keys(array_filter($result)) as $slug) {
                AchievementTally::invalidateSheet(config("sheets.map.$slug.model"));
            }
            Achievements::forgetLive();
            Pulse::bump('stats');
        }
        $this->info('Проверено вкладок: '.count($result).'. Обновлено итогов по дням: '.array_sum($result).'.');

        return self::SUCCESS;
    }
}
