<?php

namespace App\Http\Middleware;

use App\Support\Pulse;
use Closure;
use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Response;

/**
 * Успешное действие (не GET) меняет «пульс» темы — открытые у других страницы догрузят изменения
 * (App\Support\Pulse). Пример: ->middleware('pulse:chat').
 * Маршруты из $skip (набор текста, отметка «прочитано») пульс не трогают: их и так забирает опрос открытой переписки.
 */
class BumpPulse
{
    private const SKIP = ['chat.typing', 'chat.read'];

    public function handle(Request $request, Closure $next, string $topic): Response
    {
        $response = $next($request);

        if (! $request->isMethodSafe() && $response->isSuccessful() && ! $request->routeIs(...self::SKIP)) {
            Pulse::bump($topic);
        }

        return $response;
    }
}
