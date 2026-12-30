<?php

namespace App\Support;

use App\Events\PulseChanged;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\Log;

/**
 * «Пульс» изменений для обновления страниц без перезагрузки.
 *
 * На каждую тему (чат, статистика) хранится метка версии. Сохранение записи меняет метку,
 * браузер раз в несколько секунд спрашивает GET /pulse (public/js/pulse.js) и, увидев новую
 * метку, догружает только изменившееся. Метка статистики входит в ключи её кеша — после
 * изменения данных цифры считаются заново, а не берутся из кеша.
 */
final class Pulse
{
    public const TOPICS = ['chat', 'stats', 'timer'];

    /**
     * Темы, метка которых меняется не чаще раза в N секунд. Статистика: каждое сохранение записи
     * меняло метку, и все открытые страницы статистики разом пересчитывали цифры («шторм»).
     * Изменение в закрытом окне ставит флаг dirty; его снимает следующая смена метки —
     * из GET /pulse (all()) или ежеминутной задачи планировщика (flushDirty()): последнее изменение не теряется.
     */
    public const THROTTLE = ['stats' => 10];

    /** Темы, которые надо сменить в конце текущего запроса (одна запись в кеш на запрос). */
    private static array $pending = [];

    public static function bump(string $topic): void
    {
        // Консоль и очередь (импорт, команды, тесты) — сразу: там нет «конца запроса»
        if (app()->runningInConsole()) {
            self::write($topic);

            return;
        }
        // Сразу (следующий запрос того же человека уже увидит новые цифры) и ещё раз в конце запроса —
        // когда все записи и транзакции этого запроса уже завершены
        if (isset(self::$pending[$topic])) {
            return;
        }
        self::$pending[$topic] = true;
        // Темы с окном — только в конце запроса: одна смена метки на запрос, после всех транзакций
        if (! isset(self::THROTTLE[$topic])) {
            self::write($topic);
        }
        app()->terminating(function () use ($topic) {
            unset(self::$pending[$topic]);
            self::write($topic);
        });
    }

    /** Текущая метка темы ('0' — изменений ещё не было). */
    public static function version(string $topic): string
    {
        return (string) Cache::get(self::key($topic), '0');
    }

    /** @return array<string, string> метки всех тем */
    public static function all(): array
    {
        self::flushDirty();
        $values = Cache::many(array_map(self::key(...), self::TOPICS));
        $out = [];
        foreach (self::TOPICS as $topic) {
            $out[$topic] = (string) ($values[self::key($topic)] ?? '0');
        }

        return $out;
    }

    /** Reverb не ответил — минуту не пробуем, чтобы сохранения не ждали тайм-аута. */
    private const SOCKET_DOWN_KEY = 'pulse.socket_down';

    /** Отложенные изменения (флаг dirty) — сменить метку, если окно уже открыто. */
    public static function flushDirty(): void
    {
        foreach (array_keys(self::THROTTLE) as $topic) {
            if (Cache::has(self::key($topic).'.dirty')) {
                self::write($topic);
            }
        }
    }

    private static function write(string $topic): void
    {
        if (isset(self::THROTTLE[$topic])) {
            if (! Cache::add(self::key($topic).'.gate', 1, self::THROTTLE[$topic])) {
                Cache::forever(self::key($topic).'.dirty', 1);   // окно закрыто — сменим позже

                return;
            }
            Cache::forget(self::key($topic).'.dirty');
        }
        $version = sprintf('%.4f-%d', microtime(true), random_int(0, 9999));
        Cache::forever(self::key($topic), $version);
        self::broadcast($topic, $version);
    }

    /** Мгновенно — через WebSocket (Reverb), если он включён. Не вышло — страницы узнают опросом /pulse. */
    private static function broadcast(string $topic, string $version): void
    {
        if (config('broadcasting.default') !== 'reverb' || Cache::has(self::SOCKET_DOWN_KEY)) {
            return;
        }
        try {
            event(new PulseChanged($topic, $version));
        } catch (\Throwable $e) {
            Cache::put(self::SOCKET_DOWN_KEY, true, 60);
            Log::warning('Reverb недоступен, обновления — опросом: '.$e->getMessage());
        }
    }

    private static function key(string $topic): string
    {
        return 'pulse.'.$topic;
    }
}
