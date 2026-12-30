<?php

namespace App\Support;

use App\Services\SectionContext;
use Closure;
use Illuminate\Support\Facades\Cache;

/**
 * Счётчики в меню (ремонт, акты, вернувшиеся борта, узлы на проверке) — считались запросами
 * на каждой странице. Теперь кеш на 60 с, ключ «версия + участок» (как PgpComplaints::openCount).
 * Версия сбрасывается при сохранении / удалении записей ПГП, исследований и узлов ремонта
 * (AppServiceProvider), так что после изменения число сразу свежее.
 */
final class NavCounters
{
    private const VERSION_KEY = 'nav-counters:ver';

    public static function remember(string $name, Closure $callback): mixed
    {
        $key = 'nav-counters:' . Cache::get(self::VERSION_KEY, 0)
            . ':' . (app(SectionContext::class)->current()?->id ?? 0) . ':' . $name;

        return Cache::remember($key, 60, $callback);   // только числа и массивы — без объектов в кеше
    }

    /** Сбросить все счётчики меню на всех участках (новой версией ключа). */
    public static function flush(): void
    {
        Cache::forever(self::VERSION_KEY, (int) Cache::get(self::VERSION_KEY, 0) + 1);
    }
}
