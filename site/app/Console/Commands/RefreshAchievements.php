<?php

namespace App\Console\Commands;

use App\Services\Achievements;
use Illuminate\Console\Command;

/** Достижения: итоги закончившихся дня, недели, месяца, переходящие места и личные рубежи. Имена не выводит. */
class RefreshAchievements extends Command
{
    protected $signature = 'achievements:refresh';

    protected $description = 'Подвести итоги достижений';

    public function handle(Achievements $achievements): int
    {
        $this->info(match ($achievements->refresh()) {
            null => 'Идёт другой пересчёт достижений.',
            false => 'Часть периодов обработана. Прогресс сохранён, планировщик продолжит пересчёт.',
            true => 'Достижения обновлены.',
        });

        return self::SUCCESS;
    }
}
