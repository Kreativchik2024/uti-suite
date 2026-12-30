<?php

/**
 * @author Смирнов Александр
 */

namespace App\Providers;

use App\Models\AuditLog;
use App\Models\ChatMessage;
use App\Models\Employee;
use App\Models\FirmwareVersion;
use App\Models\News;
use App\Models\PgpRecord;
use App\Models\RepairItem;
use App\Models\ResearchRecord;
use App\Models\ResearchRepairItem;
use App\Observers\FirmwareVersionObserver;
use App\Observers\RecordAuditObserver;
use App\Policies\FirmwarePolicy;
use App\Policies\NewsPolicy;
use App\Policies\RecordPolicy;
use App\Services\AchievementTally;
use App\Services\EmployeeDirectory;
use App\Services\FaultCodeDescriptions;
use App\Services\SectionContext;
use App\Support\NavCounters;
use App\Support\PeopleLinks;
use App\Support\Permissions;
use App\Support\Pulse;
use Illuminate\Auth\Events\Failed;
use Illuminate\Auth\Events\Login;
use Illuminate\Auth\Events\Logout;
use Illuminate\Cache\RateLimiting\Limit;
use Illuminate\Database\Eloquent\Relations\Relation;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Event;
use Illuminate\Support\Facades\Gate;
use Illuminate\Support\Facades\RateLimiter;
use Illuminate\Support\Facades\View;
use Illuminate\Support\ServiceProvider;
use Illuminate\Support\Str;

class AppServiceProvider extends ServiceProvider
{
    public function register(): void
    {
        $this->app->scoped(EmployeeDirectory::class);
        $this->app->scoped(SectionContext::class);
        $this->app->scoped(PeopleLinks::class);
        $this->app->scoped(FaultCodeDescriptions::class);
    }

    /** Сохранение или удаление модели меняет «пульс» темы (App\Support\Pulse). */
    private function bumpPulseOnChange(string $model, string $topic): void
    {
        $bump = fn () => Pulse::bump($topic);
        $model::saved($bump);
        $model::deleted($bump);
    }

    public function boot(): void
    {
        Gate::policy(News::class, NewsPolicy::class);
        Gate::policy(FirmwareVersion::class, FirmwarePolicy::class);
        Permissions::register();   // права ролей (records.export, stats.workers, ...)

        FirmwareVersion::observe(FirmwareVersionObserver::class);

        // Журнал действий: вход и выход (изменения записей — в цикле по вкладкам ниже)
        Event::listen(Login::class, function ($e) {
            AuditLog::write('auth', 'login', 'Вход: '.$e->user->email.($e->remember ? ' (запомнить)' : ''), ['user' => $e->user, 'section_id' => null]);
        });
        Event::listen(Failed::class, function ($e) {
            $email = mb_strimwidth((string) ($e->credentials['email'] ?? ''), 0, 120);
            // В поле «email» иногда по ошибке вводят пароль — не похоже на email, в журнал не пишем как есть
            if (! filter_var($email, FILTER_VALIDATE_EMAIL)) {
                $email = '«'.mb_substr($email, 0, 2).str_repeat('*', max(0, min(mb_strlen($email), 12) - 2)).'» (не email)';
            }
            AuditLog::write('auth', 'login_failed', 'Неверный пароль для '.$email.($e->user ? '' : ' (такой учётки нет)'), ['section_id' => null]);
        });
        Event::listen(Logout::class, function ($e) {
            if (! $e->user) {
                return;
            }
            $why = request()->input('reason') === 'idle' ? 'Автовыход (бездействие '.config('auth.idle_logout_minutes').' мин): ' : 'Выход: ';
            AuditLog::write('auth', 'logout', $why.$e->user->email, ['user' => $e->user, 'section_id' => null]);
        });

        // Вкладки учёта (config/sheets.php): политика доступа, журнал изменений, короткое имя для связей.
        // Новая вкладка подключается сама — достаточно описать её в конфиге.
        $morph = [];
        foreach (config('sheets.map', []) as $slug => $cfg) {
            if (! isset($cfg['model']) || ! class_exists($cfg['model'])) {
                continue;
            }
            Gate::policy($cfg['model'], $cfg['policy'] ?? RecordPolicy::class);
            $cfg['model']::observe(RecordAuditObserver::class);   // журнал действий
            $morph[$slug] = $cfg['model'];
            $this->bumpPulseOnChange($cfg['model'], 'stats');   // статистика обновится у всех, кто её смотрит
            $invalidate = static fn () => DB::afterCommit(
                static fn () => AchievementTally::invalidateSheet($cfg['model'])
            );
            $cfg['model']::saved($invalidate);
            $cfg['model']::deleted($invalidate);
        }
        // Пункты ремонта/замены и справочник сотрудников тоже влияют на цифры статистики
        $this->bumpPulseOnChange(ResearchRepairItem::class, 'stats');
        $this->bumpPulseOnChange(Employee::class, 'stats');
        // Счётчики в меню (App\Support\NavCounters) зависят от этих моделей
        foreach ([PgpRecord::class, ResearchRecord::class, RepairItem::class] as $model) {
            $model::saved(fn () => NavCounters::flush());
            $model::deleted(fn () => NavCounters::flush());
        }
        // Сообщения чата, созданные не через маршруты чата (например, приглашение в игру)
        $this->bumpPulseOnChange(ChatMessage::class, 'chat');
        // Короткие имена вкладок в полиморфных связях (старая таблица record_employee хранит их)
        Relation::morphMap($morph);

        // Подтверждённые ПИН — только в layout-шаблоны, которые их используют
        // (раньше composer('*') делал запрос к БД на каждый партиал/компонент).
        View::composer(['layouts.app', 'layouts.navigation'], function ($view) {
            $view->with('globalVerifiedWorkersMap', app(EmployeeDirectory::class)->verifiedMap());
        });

        // Участок: выбор в шапке, вкладки «Учёта», видимость разделов
        View::composer('layouts.navigation', function ($view) {
            $sections = app(SectionContext::class);
            $view->with([
                'currentSection' => $sections->current(),
                'availableSections' => $sections->available(),
                'sectionSheets' => $sections->sheets(),
            ]);
        });

        $this->configureRateLimiting();
    }

    private function configureRateLimiting(): void
    {
        // Чат: не больше 20 сообщений в минуту от одного пользователя
        RateLimiter::for('chat', fn (Request $request) => Limit::perMinute(20)
            ->by('chat:'.($request->user()?->id ?? $request->ip()))
            ->response(fn (Request $r, array $headers) => response()->json(
                ['message' => 'Слишком часто. Подождите немного.'], 429, $headers
            )));

        // Проверка ПИН: 10 попыток в минуту на пользователя (и на IP для страховки)
        RateLimiter::for('pin', function (Request $request) {
            $message = 'Слишком много попыток ввода ПИН. Подождите минуту.';
            $response = fn (Request $r, array $headers) => response()->json(
                ['ok' => false, 'error' => $message], 429, $headers
            );

            return [
                Limit::perMinute(10)->by('pin-user:'.($request->user()?->id ?? 'guest'))->response($response),
                Limit::perMinute(30)->by('pin-ip:'.$request->ip())->response($response),
            ];
        });

        RateLimiter::for('login', function (Request $request) {
            $key = Str::transliterate(
                Str::lower((string) $request->input('email')).'|'.$request->ip()
            );

            return Limit::perMinute(5)
                ->by($key)
                ->response(function (Request $request, array $headers) {
                    if ($request->expectsJson()) {
                        return response()->json([
                            'message' => 'Слишком много попыток входа. Попробуйте через минуту.',
                        ], 429, $headers);
                    }

                    return redirect()
                        ->back()
                        ->withInput($request->only('email'))
                        ->withErrors([
                            'email' => 'Слишком много попыток входа. Попробуйте через минуту.',
                        ]);
                });
        });
    }
}
