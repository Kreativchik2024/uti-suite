<?php

namespace App\Http\Middleware;

use App\Models\Station;
use App\Support\ClientVersion;
use Closure;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Cache;
use Symfony\Component\HttpFoundation\Response;

/**
 * Доступ программ на рабочих станциях (флешеры, считыватель) к /api/station/*.
 * Программа передаёт ключ в заголовке X-Station-Key:
 *  - ключ станции (Администрирование → «Станции») — у каждого рабочего места свой, отзывается по отдельности;
 *  - общий STATION_API_KEY из .env — только на время перехода: когда все станции получат свои ключи,
 *    уберите его из .env (страница «Станции» показывает, когда им пользовались в последний раз).
 * Найденная станция — в $request->attributes('station').
 */
class StationKey
{
    public const LEGACY_USED = 'station_legacy_key_used_at';

    public function handle(Request $request, Closure $next): Response
    {
        if (ClientVersion::tooOld($request->header('X-Client-Version'))) {     // старые копии и скрипты
            return response()->json(['ok' => false, 'error' => ClientVersion::message()], 426);
        }

        $given = (string) $request->header('X-Station-Key');

        if ($station = Station::findByKey($given)) {
            $station->touchUsage($request->ip());
            $request->attributes->set('station', $station);

            return $next($request);
        }

        $legacy = (string) config('services.stations.key');
        if ($legacy !== '' && hash_equals($legacy, $given)) {
            if (!Cache::has(self::LEGACY_USED . ':fresh')) {            // отметка не чаще раза в минуту
                Cache::forever(self::LEGACY_USED, ['at' => now()->toIso8601String(), 'ip' => $request->ip()]);
                Cache::put(self::LEGACY_USED . ':fresh', true, 60);
            }

            return $next($request);
        }

        if ($legacy === '' && !Station::whereNull('revoked_at')->exists()) {
            return response()->json(['ok' => false, 'error' => 'API станций выключен: на сервере нет ни одной станции.'], 403);
        }

        return response()->json(['ok' => false, 'error' => 'Неверный ключ станции.'], 401);
    }
}
