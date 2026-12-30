<?php

namespace App\Support;

use Closure;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Contracts\Cache\LockTimeoutException;
use Illuminate\Support\Facades\Cache;

/**
 * Cache::remember для тяжёлых запросов статистики без «давки»: когда кеш пуст (сменилась метка
 * «пульса»), считает один запрос, остальные ждут его под блокировкой и берут готовое.
 * Блокировку не дождались (подсчёт завис дольше $wait) — считаем сами, как раньше.
 */
final class StatsCache
{
    /** Номер страницы не входит в ключ; фильтры и ограничения доступа входят через SQL и параметры. */
    public static function pgpTotal(Builder $query): int
    {
        $base = $query->toBase();
        $key = 'pgp-total:' . hash('sha256', serialize([
            app(\App\Services\SectionContext::class)->cacheKey(), Pulse::version('stats'),
            $base->toSql(), $base->getConnection()->prepareBindings($base->getBindings()),
        ]));

        return self::remember($key, 60, fn () => $base->getCountForPagination());
    }

    public static function remember(string $key, int $ttl, Closure $callback, int $wait = 10): mixed
    {
        $value = Cache::get($key);
        if ($value !== null) return $value;

        try {
            return Cache::lock('lock:' . $key, $wait + 5)->block($wait, function () use ($key, $ttl, $callback) {
                $value = Cache::get($key);          // пока ждали, другой запрос уже посчитал
                if ($value !== null) return $value;

                $value = $callback();
                Cache::put($key, $value, $ttl);

                return $value;
            });
        } catch (LockTimeoutException) {
            return Cache::remember($key, $ttl, $callback);
        }
    }
}
