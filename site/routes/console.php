<?php

/**
 * @author Смирнов Александр
 */

use App\Http\Middleware\WebMaintenance;
use App\Models\User;
use App\Services\Achievements;
use App\Support\Pulse;
use Illuminate\Support\Facades\Artisan;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use Illuminate\Support\Facades\Schedule;

Artisan::command('web:maintenance {action=status} {email?}', function (): int {
    $action = $this->argument('action');
    $key = WebMaintenance::KEY;
    if ($action === 'status') {
        $this->info(Cache::has($key) ? 'Обслуживание включено' : 'Обслуживание выключено');

        return 0;
    }

    if ($action === 'off') {
        Cache::forget($key);
        if (Cache::has($key)) {
            $this->error('Не удалось отключить обслуживание.');

            return 1;
        }
        Log::notice('Web maintenance disabled via CLI');
        $this->info('Обслуживание выключено');

        return 0;
    }

    $email = $this->argument('email');
    if ($action !== 'on' || ! $email) {
        $this->error('web:maintenance on <email> | off | status');

        return 1;
    }

    $admin = User::where('email', $email)->first();
    if (! $admin?->isAdmin() || ! $admin->is_active || ! $admin->canLogin()) {
        $this->error('Нужна действующая учётная запись администратора.');

        return 1;
    }

    $until = now()->addHour();
    if (! Cache::add($key, $admin->id, $until)) {
        $this->error('Не удалось включить обслуживание. Проверьте статус.');

        return 1;
    }
    Log::notice('Web maintenance enabled via CLI', ['admin_id' => $admin->id, 'until' => $until->toIso8601String()]);
    $this->info('Обслуживание включено до '.$until->toDateTimeString());

    return 0;
})->purpose('Режим обслуживания сайта на один час: on <email>, off, status');

/*
|--------------------------------------------------------------------------
| Расписание. При выключенном сервере пропущенные запуски не догоняются.
|--------------------------------------------------------------------------
| Резервные копии:
| • каждые 10 минут — копия базы (все записи учёта, чат, журнал);
| • каждый час в :35 — полная копия: база + файлы (прошивки, картинки, настройки);
| • автоматическая очистка копий отключена.
*/

Schedule::command('backup:run --only-db --disable-notifications')
    ->everyTenMinutes()->withoutOverlapping(30);
Schedule::command('backup:run --disable-notifications')
    ->cron('35 * * * *')->withoutOverlapping(60);

Schedule::command('backup:monitor')->dailyAt('08:25');
Schedule::command('chat:prune')->dailyAt('08:30');      // история чата — 7 дней
Schedule::command('audit:prune')->dailyAt('08:35');     // журнал действий — год
Schedule::command('uti:prune-stale')->dailyAt('08:40'); // проверки лицензий (90 дн.), брошенные игры (30 дн.), мёртвые отметки исполнителей
// Достижения: итоги дня, недели, месяца; сервер ночью выключен — пропущенные периоды команда догоняет сама
Schedule::command('achievements:refresh')->cron('*/5 8-19 * * *')
    ->when(fn () => now()->minute === 25 || Achievements::hasBacklog())
    ->withoutOverlapping(60)->runInBackground();
Schedule::command('stats:refresh-daily')->everyMinute()->skip(fn () => now()->format('H:i') === '18:40')->withoutOverlapping(120)->runInBackground();
Schedule::command('stats:refresh-daily --verify')->dailyAt('18:40')->withoutOverlapping(120)->runInBackground();
Schedule::command('backup:verify --full --restore')->dailyAt('08:45')->when(fn () => (bool) config('backup.verify_database'));

// Кеш в БД: ключи статистики меняются после каждого сохранения записи (App\Support\Pulse) — просроченные строки убираем
Schedule::call(function () {
    if (config('cache.default') !== 'database') {
        return;
    }
    $table = config('cache.stores.database.table', 'cache');
    DB::connection(config('cache.stores.database.connection'))
        ->table($table)->where('expiration', '<', now()->getTimestamp())->delete();
})->cron('40 8-19 * * *')->name('cache-prune-expired');   // каждый час, пока сервер включён (08:00–20:00)

// «Пульс» статистики: изменение, пришедшее в закрытое 10-секундное окно (флаг dirty), не теряется,
// даже если никто не опрашивает /pulse (App\Support\Pulse::THROTTLE)
Schedule::call(fn () => Pulse::flushDirty())->everyMinute()->name('pulse-flush-dirty');

// Планировщик жив: отметка раз в минуту (страница «Состояние сервера»)
// Результат не возвращаем: повторная запись той же секунды (запущены два планировщика) даёт в MySQL 0 строк → false,
// а false Laravel считает сбоем задачи («Scheduled command [] failed»)
Schedule::call(function () {
    Cache::forever('scheduler.heartbeat', now()->toIso8601String());
})->everyMinute()->name('scheduler-heartbeat');

/*
|--------------------------------------------------------------------------
| Проверка здоровья бэкапов (необязательно)
|--------------------------------------------------------------------------
*/
