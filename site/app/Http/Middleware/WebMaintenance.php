<?php

declare(strict_types=1);

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Cache;
use Symfony\Component\HttpFoundation\Response;

class WebMaintenance
{
    public const KEY = 'web-maintenance:administrator';

    /**
     * Handle an incoming request.
     *
     * @param  Closure(Request): (Response)  $next
     */
    public function handle(Request $request, Closure $next): Response
    {
        $id = Cache::get(self::KEY);
        if ($id === null || $request->routeIs('logout')) {
            return $next($request);
        }

        if ($request->isMethod('POST') && $request->is('login')) {
            $request->attributes->set(self::KEY, $id);

            return $next($request);
        }

        $user = $request->user();
        if ($user && $user->id === (int) $id && $user->is_active && $user->isAdmin()) {
            return $next($request);
        }

        $headers = ['Cache-Control' => 'private, no-store'];

        return $request->expectsJson()
            ? response()->json(['message' => 'Service Unavailable'], 503, $headers)
            : response()->view('auth.login', ['maintenance' => true], 503, $headers);
    }
}
