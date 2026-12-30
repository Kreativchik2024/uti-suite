<?php

namespace App\Http\Controllers;

use App\Console\Commands\SystemTask;
use App\Console\Commands\VerifyBackup;
use App\Models\ActiveWorkerSession;
use App\Models\AuditLog;
use Carbon\Carbon;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Artisan;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use Symfony\Component\Process\PhpExecutableFinder;

/**
 * «Состояние сервера» для администратора: место на диске, резервные копии,
 * планировщик, логи, база, настройки. Каждая проверка — ok / warn / bad.
 * У проверок есть кнопки действий: run (фоновая задача SystemTask), link, post, copy (скопировать текст).
 */
class SystemController extends Controller
{
    public function index()
    {
        $checks = [];
        $add = function (string $group, string $status, string $title, string $detail = '', array $actions = []) use (&$checks) {
            $checks[$group][] = compact('status', 'title', 'detail', 'actions');
        };
        $run = fn (string $task, string $label, ?string $confirm = null) => ['type' => 'run', 'task' => $task, 'label' => $label, 'confirm' => $confirm];
        $copy = fn (string $text, string $label = 'Скопировать команду') => ['type' => 'copy', 'text' => $text, 'label' => $label];
        $external = in_array('backup_external', (array) config('backup.backup.destination.disks'), true);
        // ---------------------------------------------------------------- железо
        $metrics = app(\App\Services\ServerMetrics::class)->all();
        if ($metrics['temp']) {
            $t = $metrics['temp']['max'];
            $add('Железо', $t >= \App\Services\ServerMetrics::TEMP_BAD ? 'bad' : ($t >= \App\Services\ServerMetrics::TEMP_WARN ? 'warn' : 'ok'),
                'Температура процессора', "{$t} °C" . ($t >= \App\Services\ServerMetrics::TEMP_WARN ? ' — проверьте охлаждение (радиатор, вентилятор, корпус не на солнце)' : ''));
        }
        if ($metrics['cpu']) {
            $u = $metrics['cpu']['usage'];
            $add('Железо', $u >= 90 ? 'warn' : 'ok', 'Загрузка процессора', "{$u}%, ядер: {$metrics['cpu']['count']}"
                . ($metrics['cpu']['load'] ? ', средняя нагрузка: ' . implode(' / ', $metrics['cpu']['load']) : ''));
        }
        if ($metrics['memory']) {
            $m = $metrics['memory'];
            $add('Железо', $m['percent'] >= 90 ? 'warn' : 'ok', 'Оперативная память',
                'Занято ' . VerifyBackup::size($m['used']) . ' из ' . VerifyBackup::size($m['total']) . " ({$m['percent']}%)");
        }

        // ---------------------------------------------------------------- диск
        foreach (array_filter(['Сервер (сайт и копии)' => base_path(), 'Второй носитель копий' => $external ? config('filesystems.disks.backup_external.root') : null]) as $label => $path) {
            $free = @disk_free_space($path);
            $total = @disk_total_space($path);
            if (! $free || ! $total) {
                $add('Диск', 'bad', $label, "Недоступен: {$path}");
                continue;
            }
            $pct = ($total - $free) / $total * 100;
            $add('Диск', $pct >= \App\Services\ServerMetrics::DISK_BAD ? 'bad' : ($pct >= \App\Services\ServerMetrics::DISK_WARN ? 'warn' : 'ok'), $label,
                'Занято ' . VerifyBackup::size($total - $free) . ' из ' . VerifyBackup::size($total) . ' (' . round($pct) . '%), свободно ' . VerifyBackup::size($free));
        }
        // Состояние носителя сервера (износ, «только чтение», ошибки) — где система его определила
        if (($d = $metrics['disk']) && $d['health']['status'] !== 'unknown') {
            $what = implode(' ', array_filter([$d['type'], $d['model']]));
            $where = implode(', ', array_filter([$d['capacity'] ? VerifyBackup::size($d['capacity']) : null, $d['device'] ? "/dev/{$d['device']}" : null]));
            $smart = $d['device'] && in_array($d['type'], ['HDD', 'SSD', 'NVMe SSD'], true)
                ? [$copy("sudo smartctl -a /dev/{$d['device']}", 'Скопировать команду SMART')] : [];
            $add('Диск', $d['health']['status'], 'Состояние носителя',
                trim(($what ? $what . ($where ? " ({$where})" : '') . ' — ' : '') . implode('; ', $d['health']['notes'] ?: [$d['health']['text']])), $smart);
        }

        // ---------------------------------------------------------------- резервные копии
        $name = config('backup.backup.name');
        foreach (config('backup.backup.destination.disks', []) as $diskName) {
            $disk = Storage::disk($diskName);
            $files = collect(@$disk->files($name) ?: [])->filter(fn ($f) => str_ends_with($f, '.zip'));
            if ($files->isEmpty()) {
                $add('Резервные копии', 'bad', "Копии на «{$diskName}»", 'Ни одной копии',
                    [$run('backup-db', 'Сделать копию базы'), $run('backup-full', 'Сделать полную копию')]);
                continue;
            }
            $sorted = $files->sortByDesc(fn ($f) => $disk->lastModified($f))->values();
            $latest = $sorted->first();
            $at = Carbon::createFromTimestamp($disk->lastModified($latest))->setTimezone(config('app.timezone'));
            $hours = (int) $at->diffInHours(now());
            $total = $sorted->sum(fn ($f) => $disk->size($f));
            $full = $sorted->first(fn ($f) => VerifyBackup::hasFiles($disk->path($f)));
            // Сервер работает 08:00–20:00: днём копия должна быть не старше 2 ч, ночной перерыв — норма
            $workTime = now()->between(now()->copy()->setTime(8, 30), now()->copy()->setTime(20, 0));
            $status = $hours > VerifyBackup::FRESH_HOURS ? 'bad' : ($workTime && $hours > 2 ? 'warn' : 'ok');
            $add('Резервные копии', $status, "Копии на «{$diskName}»",
                "Последняя {$at->format('d.m.Y H:i')} (" . VerifyBackup::size($disk->size($latest)) . "), всего {$files->count()}, занимают " . VerifyBackup::size($total)
                . ($full ? '. Последняя полная: ' . Carbon::createFromTimestamp($disk->lastModified($full))->setTimezone(config('app.timezone'))->format('d.m.Y H:i') : '. Полной копии ещё нет (создаётся каждый час в :35)'),
                array_filter([
                    $run('backup-db', 'Сделать копию базы'),
                    $run('backup-full', 'Сделать полную копию'),
                    $diskName === 'local' && $full ? ['type' => 'link', 'url' => route('system.backup.download'), 'label' => 'Скачать полную копию'] : null,
                    $run('clean', 'Удалить старше 7 дней'),
                ]));
        }
        if (! $external) {
            $add('Резервные копии', 'warn', 'Второй носитель', 'Копии только на SD-карте сервера. Подключите флешку, укажите путь в .env и обновите кеш. Или скачивайте полную копию кнопкой выше на другой компьютер.',
                [$copy('BACKUP_EXTERNAL_PATH=/mnt/backup', 'Скопировать строку для .env'),
                 $copy('sudo mkdir -p /mnt/backup && sudo mount /dev/sda1 /mnt/backup && sudo chown -R www-data:www-data /mnt/backup', 'Скопировать команду подключения флешки')]);
        }

        $verify = Cache::get(VerifyBackup::CACHE_KEY);
        if (! $verify) {
            $add('Резервные копии', 'warn', 'Проверка копии', 'Ещё не выполнялась (каждый день в 08:15 проверяется вчерашняя полная копия)',
                [$run('verify', 'Проверить сейчас')]);
        } else {
            $at = Carbon::parse($verify['at'])->setTimezone(config('app.timezone'));
            $add('Резервные копии', $verify['ok'] ? ($at->lt(now()->subHours(36)) ? 'warn' : 'ok') : 'bad',
                'Проверка копии' . ($verify['restore'] ? ' (с пробным восстановлением)' : ''),
                $at->format('d.m.Y H:i') . ' — ' . ($verify['ok'] ? 'в порядке. ' . implode('. ', array_slice($verify['notes'], -2)) : implode('. ', $verify['problems'])),
                [$run('verify', 'Проверить сейчас')]);
        }
        if (! config('backup.verify_database')) {
            $add('Резервные копии', 'warn', 'Пробное восстановление', 'Не настроено: создайте пустую базу и укажите её в BACKUP_VERIFY_DATABASE (.env), затем обновите кеш',
                // --no-defaults: настройки клиента MySQL у root могут подключать как пользователь сайта (нет прав на CREATE DATABASE)
                [$copy('sudo mysql --no-defaults -u root -e "CREATE DATABASE uti_verify CHARACTER SET utf8mb4; GRANT ALL ON uti_verify.* TO \'' . config('database.connections.mysql.username') . '\'@\'localhost\';"', 'Скопировать команду создания базы'),
                 $copy('BACKUP_VERIFY_DATABASE=uti_verify', 'Скопировать строку для .env')]);
        } else {
            $add('Резервные копии', 'ok', 'Пробное восстановление', 'Каждый день в 08:45 в базу «' . config('backup.verify_database') . '»', [$run('restore', 'Восстановить пробно сейчас')]);
        }

        // ---------------------------------------------------------------- планировщик
        $beat = Cache::get('scheduler.heartbeat');
        $beatAge = $beat ? (int) Carbon::parse($beat)->diffInMinutes(now()) : null;
        $cron = '* * * * * cd ' . base_path() . ' && php artisan schedule:run >> /dev/null 2>&1';
        $add('Планировщик', $beatAge !== null && $beatAge <= 5 ? 'ok' : 'bad', 'Плановые задачи (бэкапы, очистка чата и журнала)',
            $beatAge === null ? 'Не запускался: нет строки cron. Выполните «sudo crontab -u www-data -e» и добавьте строку' : "Последний запуск {$beatAge} мин назад",
            $beatAge !== null && $beatAge <= 5 ? [] : [$copy('sudo crontab -u www-data -e', 'Скопировать команду'), $copy($cron, 'Скопировать строку cron')]);

        // ---------------------------------------------------------------- логи
        $logs = collect(glob(storage_path('logs/*.log')) ?: []);
        $logSize = $logs->sum(fn ($f) => filesize($f));
        $add('Логи', $logSize > 200 * 1024 * 1024 ? 'warn' : 'ok', 'Размер логов', VerifyBackup::size($logSize) . ', файлов: ' . $logs->count(),
            $logs->isEmpty() ? [] : [
                ['type' => 'link', 'url' => route('system.logs.download'), 'label' => 'Скачать свежий лог'],
                ['type' => 'post', 'url' => route('system.logs.clear'), 'label' => 'Очистить логи', 'confirm' => 'Очистить все логи? Ошибки за прошлые дни пропадут.'],
            ]);
        if (config('logging.channels.stack.channels') === ['single'] || in_array('single', (array) config('logging.channels.stack.channels'), true)) {
            $add('Логи', 'warn', 'Лог одним файлом', 'Файл растёт бесконечно. Добавьте строки в .env и обновите кеш (новый файл каждый день, хранится 14 дней)',
                [$copy("LOG_STACK=daily\nLOG_DAILY_DAYS=14", 'Скопировать строки для .env'), $run('cache', 'Обновить кеш')]);
        }
        $errors = app(\App\Services\LogReader::class)->errors(24);
        $add('Логи', $errors ? 'warn' : 'ok', 'Ошибки за сутки',
            $errors ? count($errors) . ' шт. Последняя (' . substr($errors[0]['time'], 11, 5) . '): ' . mb_strimwidth($errors[0]['message'], 0, 160, '…') : 'Нет',
            [['type' => 'link', 'url' => route('system.errors'), 'label' => $errors ? 'Посмотреть ошибки' : 'Открыть журнал ошибок']]);

        // ---------------------------------------------------------------- база и файлы
        try {
            $db = DB::connection()->getDatabaseName();
            $size = DB::selectOne('SELECT SUM(data_length + index_length) AS s FROM information_schema.tables WHERE table_schema = ?', [$db])->s ?? 0;
            $add('Данные', 'ok', 'База данных', "«{$db}»: " . VerifyBackup::size((int) $size));
        } catch (\Throwable) {
            // не MySQL (тесты) — пропускаем
        }
        $locked = $this->unwritableDirs();
        $add('Данные', $locked ? 'bad' : 'ok', 'Права на служебные папки',
            $locked
                ? 'Сайт не может писать в папки: ' . implode(', ', array_slice($locked, 0, 3)) . (count($locked) > 3 ? ' и другие' : '')
                    . '. У пользователей из-за этого ошибки 500. Обычно такие папки создаёт artisan, запущенный не от www-data'
                : 'Сайт может писать в storage и bootstrap/cache',
            $locked ? [$copy('cd ' . base_path() . ' && sudo chown -R www-data:www-data storage bootstrap/cache && sudo chmod -R ug+rwX storage bootstrap/cache', 'Скопировать команду исправления')] : []);

        foreach (['chat' => 'Файлы чата (7 дней)', 'news' => 'Картинки новостей', 'firmware' => 'Прошивки'] as $dir => $label) {
            $add('Данные', 'ok', $label, VerifyBackup::size($this->dirSize(storage_path("app/private/{$dir}"))),
                $dir === 'chat' ? [$run('chat-prune', 'Очистить старше 7 дней')] : []);
        }

        // ---------------------------------------------------------------- настройки
        $add('Настройки', config('app.debug') ? 'bad' : 'ok', 'Режим отладки', config('app.debug') ? 'Включён: посетители видят пароли и пути при ошибке. Выполните команду на сервере' : 'Выключен',
            config('app.debug') ? [$copy("cd " . base_path() . " && sudo sed -i 's/^APP_DEBUG=.*/APP_DEBUG=false/' .env && sudo -u www-data php artisan optimize:clear && sudo -u www-data php artisan optimize", 'Скопировать команду выключения')] : []);
        if (request()->isSecure() && ! config('session.secure')) {
            $add('Настройки', 'warn', 'Cookie входа', 'Сайт на HTTPS, но SESSION_SECURE_COOKIE=false');
        }
        // Общий ключ станций (STATION_API_KEY) — только на переход; решение об отключении за администратором
        if ((string) config('services.stations.key') !== '') {
            $used = \Illuminate\Support\Facades\Cache::get(\App\Http\Middleware\StationKey::LEGACY_USED);
            $when = is_array($used) && ! empty($used['at'])
                ? 'последний раз ' . \Illuminate\Support\Carbon::parse($used['at'])->timezone(config('app.timezone'))->format('d.m.Y H:i') . (! empty($used['ip']) ? ' с ' . $used['ip'] : '')
                : 'с момента включения отметок им не пользовались';
            $add('Настройки', 'warn', 'Общий ключ станций', "Включён STATION_API_KEY ({$when}). Выдайте станциям свои ключи и очистите STATION_API_KEY в .env",
                [['type' => 'link', 'url' => route('stations.index'), 'label' => 'Станции']]);
        }
        if (! config('backup.backup.password')) {
            $add('Настройки', 'warn', 'Пароль архивов копий', 'BACKUP_ARCHIVE_PASSWORD не задан — архивы резервных копий без пароля. Его создаёт uti-deploy');
        }
        $upload = min($this->iniBytes(ini_get('upload_max_filesize')), $this->iniBytes(ini_get('post_max_size')));
        $add('Настройки', $upload < 25 * 1024 * 1024 ? 'warn' : 'ok', 'Размер загрузки в PHP',
            VerifyBackup::size($upload) . ($upload < 25 * 1024 * 1024 ? ' — файлы в чат до 20 МБ не пройдут: upload_max_filesize и post_max_size ≥ 25M' : ''));
        if (str_contains((string) config('legal.operator'), '[')) {
            $add('Настройки', 'warn', 'Правила пользования', 'Не указана организация. Впишите свои данные в строки, добавьте в .env и обновите кеш',
                [$copy("LEGAL_OPERATOR=\"ООО «Название»\"\nLEGAL_ADDRESS=\"г. Город, ул. Улица, д. 1\"\nLEGAL_CONTACT=\"администратор системы\"", 'Скопировать строки для .env'),
                 ['type' => 'link', 'url' => route('legal.rules'), 'label' => 'Открыть правила']]);
        }
        $idle = (int) config('auth.idle_logout_minutes');
        $add('Настройки', 'ok', 'Сессия', 'Действует до выхода (до ' . round(config('session.lifetime') / 60) . ' ч)'
            . ($idle > 0 ? ", автовыход после {$idle} мин бездействия" : ', автовыход по бездействию выключен'));
        $add('Настройки', 'ok', 'Версии', 'PHP ' . PHP_VERSION . ', Laravel ' . app()->version(),
            [$run('cache', 'Обновить кеш сайта', 'Сбросить и пересобрать кеш? Нужно после правки .env или выкладки новой версии.')]);

        // ---------------------------------------------------------------- сейчас
        $online = ActiveWorkerSession::where('last_heartbeat_at', '>=', now()->subMinutes(3))->distinct('employee_id')->count('employee_id');

        return view('system.index', [
            'checks'     => $checks,
            'online'     => $online,
            'serverTime' => now(),
            'task'       => Cache::get(SystemTask::CACHE_KEY),
            'metrics'    => $metrics,
        ]);
    }

    /** Температура, процессор, память — для живого обновления на странице (раз в 5 с). */
    public function metrics(\App\Services\ServerMetrics $m)
    {
        return response()->json($m->all())->header('Cache-Control', 'no-store');
    }

    // ================================================================ действия

    /** Запуск задачи обслуживания в фоне (страница не ждёт — копия может делаться минуту). */
    public function run(Request $r, string $task)
    {
        abort_unless(isset(SystemTask::TASKS[$task]), 404);
        $current = Cache::get(SystemTask::CACHE_KEY);
        if (($current['status'] ?? null) === 'running' && Carbon::parse($current['started_at'])->gt(now()->subMinutes(30))) {
            return back()->withErrors(['task' => "Уже выполняется: {$current['label']}. Дождитесь окончания."]);
        }

        $label = SystemTask::TASKS[$task][0];
        Cache::forever(SystemTask::CACHE_KEY, ['task' => $task, 'label' => $label, 'status' => 'running', 'started_at' => now()->toIso8601String(), 'finished_at' => null, 'output' => '']);
        AuditLog::write('system', 'run', "Запуск: {$label}", ['section_id' => null]);

        if (app()->runningUnitTests()) {
            Artisan::call('system:task', ['task' => $task]);
        } else {
            $this->spawn($task);
        }

        return back()->with('ok', "Запущено: {$label}. Результат появится на этой странице.");
    }

    /** Ошибки из логов: одинаковые сгруппированы, подробности по клику. */
    public function errors(Request $r, \App\Services\LogReader $reader)
    {
        $hours = in_array((int) $r->query('hours'), [1, 24, 72, 168], true) ? (int) $r->query('hours') : 24;
        $groups = $reader->grouped($hours);
        $ids = collect($groups)->pluck('users')->flatten()->unique()->all();

        return view('system.errors', [
            'groups' => $groups,
            'hours'  => $hours,
            'total'  => array_sum(array_column($groups, 'count')),
            'users'  => \App\Models\User::whereIn('id', $ids)->pluck('name', 'id')->all(),
        ]);
    }

    /** Ход фоновой задачи (страница опрашивает каждые 3 с). */
    public function status()
    {
        return response()->json(Cache::get(SystemTask::CACHE_KEY))->header('Cache-Control', 'no-store');
    }

    /** Последняя полная копия — на другой компьютер (второй носитель вручную). */
    public function downloadBackup()
    {
        $disk = Storage::disk('local');
        $full = collect($disk->files(config('backup.backup.name')))
            ->filter(fn ($f) => str_ends_with($f, '.zip'))
            ->sortByDesc(fn ($f) => $disk->lastModified($f))
            ->first(fn ($f) => VerifyBackup::hasFiles($disk->path($f)));
        abort_unless($full, 404, 'Полной копии нет');
        AuditLog::write('system', 'download', 'Скачал полную копию ' . basename($full), ['section_id' => null]);

        return response()->download($disk->path($full), basename($full));
    }

    public function downloadLog()
    {
        $latest = collect(glob(storage_path('logs/*.log')) ?: [])->sortByDesc(fn ($f) => filemtime($f))->first();
        abort_unless($latest, 404);

        return response()->download($latest, basename($latest));
    }

    public function clearLogs()
    {
        $n = 0;
        foreach (glob(storage_path('logs/*.log')) ?: [] as $f) {
            if (@file_put_contents($f, '') !== false) $n++;
        }
        AuditLog::write('system', 'deleted', "Очищены логи ({$n} файл.)", ['section_id' => null]);

        return back()->with('ok', "Логи очищены: {$n} файл.");
    }

    /** Отдельный процесс php artisan system:task — продолжит работу после ответа браузеру. */
    private function spawn(string $task): void
    {
        $php = (new PhpExecutableFinder())->find(false) ?: 'php';
        $artisan = base_path('artisan');

        if (PHP_OS_FAMILY === 'Windows') {
            pclose(popen('start /B "" ' . escapeshellarg($php) . ' ' . escapeshellarg($artisan) . ' system:task ' . escapeshellarg($task) . ' > NUL 2>&1', 'r'));
        } else {
            exec(escapeshellarg($php) . ' ' . escapeshellarg($artisan) . ' system:task ' . escapeshellarg($task) . ' > /dev/null 2>&1 &');
        }
    }

    /** Сколько недоступных папок искать и сколько всего папок смотреть, чтобы страница не тормозила. */
    private const UNWRITABLE_LIMIT = 20;
    private const UNWRITABLE_SCAN = 20000;

    /**
     * Служебные папки, куда сайт не может писать (пути от корня проекта).
     * Кеш в файлах (счётчики лимитов, CACHE_LIMITER=file) раскладывается по подпапкам data/xx/yy:
     * подпапка, созданная другим пользователем, даёт «Permission denied» и ошибку 500.
     */
    private function unwritableDirs(): array
    {
        $bad = [];
        $seen = 0;
        $roots = [storage_path('framework/cache'), storage_path('framework/sessions'), storage_path('framework/views'),
                  storage_path('logs'), base_path('bootstrap/cache')];
        foreach ($roots as $root) {
            if (! is_dir($root)) continue;
            $dirs = new \RecursiveIteratorIterator(
                new \RecursiveDirectoryIterator($root, \FilesystemIterator::SKIP_DOTS),
                \RecursiveIteratorIterator::SELF_FIRST,
                \RecursiveIteratorIterator::CATCH_GET_CHILD,
            );
            foreach ([new \SplFileInfo($root), ...$dirs] as $d) {
                if (! $d->isDir()) continue;
                if (! is_writable($d->getPathname())) {
                    $bad[] = ltrim(str_replace([base_path(), '\\'], ['', '/'], $d->getPathname()), '/');
                    if (count($bad) >= self::UNWRITABLE_LIMIT) return $bad;
                }
                if (++$seen >= self::UNWRITABLE_SCAN) return $bad;
            }
        }

        return $bad;
    }

    private function dirSize(string $dir): int
    {
        if (! is_dir($dir)) return 0;
        $size = 0;
        foreach (new \RecursiveIteratorIterator(new \RecursiveDirectoryIterator($dir, \FilesystemIterator::SKIP_DOTS)) as $f) {
            $size += $f->getSize();
        }

        return $size;
    }

    private function iniBytes(string|false $v): int
    {
        $v = trim((string) $v);
        $n = (int) $v;

        return match (strtolower(substr($v, -1))) {
            'g' => $n * 1024 ** 3, 'm' => $n * 1024 ** 2, 'k' => $n * 1024, default => $n,
        };
    }
}
