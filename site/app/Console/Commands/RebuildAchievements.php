<?php

namespace App\Console\Commands;

use App\Services\Achievements;
use App\Support\ImportedRecords;
use Illuminate\Console\Command;

/** Пересчитать достижения с первой записи, внесённой на сайте. Загруженное из файлов не участвует. Имена не выводит. */
class RebuildAchievements extends Command
{
    protected $signature = 'achievements:rebuild {--check : Только показать, сколько записей импортировано, ничего не менять}';

    protected $description = 'Пересчитать достижения с самого начала, без импортированных записей';

    public function handle(Achievements $achievements): int
    {
        $rows = ImportedRecords::detect(save: ! $this->option('check'));
        $this->table(['Вкладка', 'Всего', 'Импорт', 'Участвует'], array_map(fn ($slug, $r) => [
            config("sheets.map.$slug.title"), $r['total'], $r['imported'], $r['total'] - $r['imported'],
        ], array_keys($rows), $rows));
        if ($this->option('check')) {
            $this->info('Проверка: ничего не изменено.');

            return self::SUCCESS;
        }

        $from = $achievements->rebuild();
        if ($from === false) {
            $this->error('Достижения сейчас пересчитываются — повторите через несколько минут.');

            return self::FAILURE;
        }
        if (Achievements::hasBacklog()) {
            $this->info('Прогресс сохранён. Планировщик продолжит пересчёт, либо запустите achievements:refresh.');
        } else {
            $this->info($from ? 'Достижения пересчитаны с '.$from->format('d.m.Y').'.' : 'Записей, внесённых на сайте, пока нет.');
        }

        return self::SUCCESS;
    }
}
