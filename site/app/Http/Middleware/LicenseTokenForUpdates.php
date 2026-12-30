<?php

namespace App\Http\Middleware;

use App\Models\License;
use App\Services\LicenseException;
use App\Services\LicenseKey;
use App\Services\Token;
use Closure;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\Log;
use Symfony\Component\HttpFoundation\Response;

/**
 * Манифест и пакет обновления «УТИ Флешер» — для копий с действующей лицензией.
 * Флешер передаёт токен лицензии (как в POST /counters) заголовками X-License-Token и X-Machine-Code.
 *
 * config('uti.update_require_token'):
 *  - true  — без токена или с недействующим токеном: 403 {"error": …};
 *  - false — мягкий режим (флешеры до версии с передачей токена): отдаём, но пишем в журнал
 *            (не чаще раза в час на адрес и причину, чтобы опрос обновлений не засорял журнал).
 */
class LicenseTokenForUpdates
{
    public function handle(Request $request, Closure $next): Response
    {
        $error = self::check((string) $request->header('X-License-Token'), (string) $request->header('X-Machine-Code'));
        if ($error === null) return $next($request);

        if (config('uti.update_require_token')) {
            return response()->json(['error' => $error], 403);
        }

        if (Cache::add('update-token-log:' . md5($request->ip() . '|' . $error), 1, 3600)) {
            Log::warning('Обновление флешера без действующего токена лицензии (мягкий режим, отдано): ' . $error, [
                'ip' => $request->ip(), 'path' => $request->path(), 'client_version' => $request->header('X-Client-Version'),
            ]);
        }

        return $next($request);
    }

    /** null — токен действует; иначе — текст причины (те же проверки, что у общего счётчика). */
    public static function check(string $token, string $machineCode): ?string
    {
        if ($token === '' || $machineCode === '') return 'нет токена лицензии';

        $payload = Token::read($token);
        if ($payload === null) return 'токен не подлинный';
        try {
            if (LicenseKey::normalizeMachine($machineCode) !== LicenseKey::normalizeMachine((string) $payload['machine'])) {
                return 'ключ выдан для другого компьютера';
            }
        } catch (LicenseException $e) {
            return $e->getMessage();
        }

        $license = License::where('serial', (int) $payload['serial'])->first();
        if ($license === null || $license->revoked_at !== null) return 'ключ не действует';

        return null;
    }
}
