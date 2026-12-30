<?php

/**
 * @author Смирнов Александр
 */

use App\Http\Middleware\BumpPulse;
use App\Http\Middleware\CompactHtml;
use App\Http\Middleware\EnsureConsent;
use App\Http\Middleware\EnsureGamesEnabled;
use App\Http\Middleware\EnsureSectionFeature;
use App\Http\Middleware\EnsureSingleSession;
use App\Http\Middleware\EnsureUserIsActive;
use App\Http\Middleware\EnsureWorkersSelected;
use App\Http\Middleware\LogoutWhenIdle;
use App\Http\Middleware\RoleMiddleware;
use App\Http\Middleware\SecurityHeaders;
use App\Http\Middleware\ThrottleRequests;
use App\Http\Middleware\WebMaintenance;
use Illuminate\Foundation\Application;
use Illuminate\Foundation\Configuration\Exceptions;
use Illuminate\Foundation\Configuration\Middleware;
use Illuminate\Http\Request;
use Illuminate\View\Middleware\ShareErrorsFromSession;
use Symfony\Component\HttpKernel\Exception\HttpException;

$app = Application::configure(basePath: dirname(__DIR__))
    ->withRouting(
        web: __DIR__.'/../routes/web.php',
        api: __DIR__.'/../routes/api.php',
        commands: __DIR__.'/../routes/console.php',
        channels: __DIR__.'/../routes/channels.php',
        health: '/up',
    )
    ->withMiddleware(function (Middleware $middleware): void {
        $middleware->alias([
            'role' => RoleMiddleware::class,
            'workers' => EnsureWorkersSelected::class,
            'section.feature' => EnsureSectionFeature::class,
            'games' => EnsureGamesEnabled::class,
            'pulse' => BumpPulse::class,
            // throttle:N,M — свой счётчик у каждого маршрута (стандартный общий на все маршруты пользователя)
            'throttle' => ThrottleRequests::class,
        ]);

        // Сменили пароль (админ сбросил, сам поменял) — остальные сессии этой учётки закрываются
        // (Illuminate\Session\Middleware\AuthenticateSession: хеш пароля в сессии). SESSION_DRIVER=redis
        // не даёт перечислить сессии пользователя, поэтому — проверка на каждом запросе.
        $middleware->authenticateSessions();
        $middleware->appendToPriorityList(ShareErrorsFromSession::class, WebMaintenance::class);

        // Single session: применяется ко всем web-запросам.
        // Внутри middleware — проверка: только для рабочих ролей (executor, otk).
        $middleware->web(append: [
            CompactHtml::class,      // без отступов между тегами — страницы легче в разы
            SecurityHeaders::class,
            WebMaintenance::class,
            LogoutWhenIdle::class,   // автовыход при бездействии
            EnsureUserIsActive::class,
            EnsureSingleSession::class,
            EnsureConsent::class,   // без согласия с правилами — только окно согласия
        ]);
    })
    ->withExceptions(function (Exceptions $exceptions): void {
        // ПИН и пароли не возвращаются в форму при ошибке проверки (old())
        $exceptions->dontFlash(['pin', 'current_pin', 'pin_confirm', 'password', 'password_confirmation', 'current_password']);

        $exceptions->shouldRenderJsonWhen(
            fn (Request $request) => $request->is('api/*') || $request->expectsJson(),
        );

        // 419 (устаревший CSRF-токен): вместо страницы «Page Expired» —
        // возврат на форму с сохранёнными данными и понятным сообщением.
        $exceptions->render(function (HttpException $e, Request $request) {
            if ($e->getStatusCode() !== 419) {
                return null;
            }

            $message = 'Страница устарела. Данные сохранены — отправьте форму ещё раз.';

            if ($request->expectsJson()) {
                return response()->json(['ok' => false, 'error' => $message, 'csrf' => true], 419);
            }

            // Пользователь хотел выйти — просто завершаем сессию
            if ($request->routeIs('logout')) {
                auth()->guard('web')->logout();
                $request->session()->invalidate();
                $request->session()->regenerateToken();

                return redirect()->route('login');
            }

            if ($request->is('login', 'register')) {
                return redirect($request->path() === 'register' ? route('register') : route('login'))
                    ->withInput($request->only('name', 'email', 'remember'))
                    ->withErrors(['email' => 'Страница входа устарела. Введите пароль ещё раз.']);
            }

            return redirect()->back()
                ->withInput($request->except(['_token', 'password', 'password_confirmation', 'current_password', 'pin']))
                ->with('csrf_expired', $message);
        });
    })->create();

if (is_file($app->basePath('.env.local'))) {
    Dotenv\Dotenv::create($app->environmentPath(), '.env.local')->safeLoad();
}

return $app;
