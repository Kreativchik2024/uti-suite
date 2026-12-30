<?php

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Symfony\Component\HttpFoundation\Response;

/**
 * Админ-маршруты /api/admin/*: только с токеном в заголовке X-Admin-Token (UTI_ADMIN_TOKEN).
 * Иначе 404 — существование маршрута не раскрывается.
 */
class AdminOnly
{
    public function handle(Request $request, Closure $next): Response
    {
        $token = (string) config('uti.admin_token');
        $ok = $token !== ''
            && hash_equals($token, (string) $request->header('X-Admin-Token'));

        if (!$ok) {
            abort(404);
        }

        return $next($request);
    }
}
