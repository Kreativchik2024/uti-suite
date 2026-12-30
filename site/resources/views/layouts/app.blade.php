<!DOCTYPE html>
<html lang="{{ str_replace('_', '-', app()->getLocale()) }}">
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <meta name="csrf-token" content="{{ csrf_token() }}" data-refresh-url="{{ route('csrf.refresh') }}">
        {{-- Автообновление CSRF-токена: защита от ошибки 419 --}}
        <script src="{{ asset('js/csrf.js') }}?v={{ filemtime(public_path('js/csrf.js')) }}"></script>
        {{-- Отклик интерфейса: запросы Uti.request, сообщения Uti.toast, окно подтверждения, строки data-href --}}
        <script src="{{ asset('js/interaction.js') }}?v={{ filemtime(public_path('js/interaction.js')) }}"></script>

        <title>{{ config('app.name', 'Laravel') }}</title>

        {{-- Тема (авто / светлая / тёмная) — синхронно, до отрисовки, без мигания --}}
        <script src="{{ asset('js/theme.js') }}?v={{ filemtime(public_path('js/theme.js')) }}"></script>

        {{-- После сохранения страница остаётся на том же месте, а не прыгает наверх --}}
        <script src="{{ asset('js/keep-scroll.js') }}?v={{ filemtime(public_path('js/keep-scroll.js')) }}"></script>

        {{-- Шрифт Inter (с кириллицей) подключается из resources/css/app.css --}}
        @include('partials.pwa-head')
        @auth
            <meta name="idle-logout" content="{{ (int) config('auth.idle_logout_minutes') }}" data-ping="{{ route('session.ping') }}" data-status="{{ route('session.status') }}" data-logout="{{ route('logout') }}">
            <script src="{{ asset('js/idle.js') }}?v={{ filemtime(public_path('js/idle.js')) }}" defer></script>
            {{-- Обновление без перезагрузки: чат, статистика (GET /pulse, App\Support\Pulse) --}}
            <script src="{{ asset('js/pulse.js') }}?v={{ filemtime(public_path('js/pulse.js')) }}" data-url="{{ route('pulse') }}" data-timer="{{ \App\Support\Pulse::version('timer') }}"></script>
            {{-- WebSocket (Reverb): обновления мгновенно; нет — работает опрос /pulse (resources/js/echo.js) --}}
            @if(config('broadcasting.default') === 'reverb' && config('broadcasting.connections.reverb.key'))
                <meta name="reverb" content="{{ json_encode([
                    'key'  => config('broadcasting.connections.reverb.key'),
                    'port' => (int) config('broadcasting.connections.reverb.public_port'),
                ]) }}">
            @endif
        @endauth
        @vite(['resources/css/app.css', 'resources/js/app.js'])

        {{-- Тёмная тема: отдельный CSS, не зависит от сборки vite --}}
        <link rel="stylesheet" href="{{ asset('css/dark-theme.css') }}?v={{ filemtime(public_path('css/dark-theme.css')) }}">
        @include('partials.theme-skins')
        {{-- Плашка «через 15 секунд обновление сервера» (флаг пишет scripts/uti-update.sh) --}}
        {{-- Плашка обновления сервера. Файл update-notice.json создаёт scripts/uti-update.sh при первом запуске;
             до этого опрос не включаем — иначе 404 на каждой странице (локально файла нет никогда). --}}
        @if (is_file(public_path('update-notice.json')))
            <script src="{{ asset('js/update-notice.js') }}?v={{ filemtime(public_path('js/update-notice.js')) }}" data-url="{{ asset('update-notice.json') }}" defer></script>
        @endif

        {{-- Адаптивность и отступы под фиксированные элементы (тоже без сборки vite) --}}
        <link rel="stylesheet" href="{{ asset('css/responsive.css') }}?v={{ filemtime(public_path('css/responsive.css')) }}">
        {{-- Верхнее меню: брейкпоинт 1200 px (без сборки vite) --}}
        <link rel="stylesheet" href="{{ asset('css/nav.css') }}?v={{ filemtime(public_path('css/nav.css')) }}">
        {{-- Курсоры, фокус, нажатие, сообщения, окно подтверждения (без сборки vite) --}}
        <link rel="stylesheet" href="{{ asset('css/interaction.css') }}?v={{ filemtime(public_path('css/interaction.css')) }}">
        {{-- Выбор с поиском, окно ПИН, фильтры списка, компактные таблицы, период статистики (без сборки vite) --}}
        <link rel="stylesheet" href="{{ asset('css/workflow.css') }}?v={{ filemtime(public_path('css/workflow.css')) }}">
        <script src="{{ asset('js/workflow.js') }}?v={{ filemtime(public_path('js/workflow.js')) }}" defer></script>

        {{-- Достижения и профили сотрудников (без сборки vite) --}}
        <link rel="stylesheet" href="{{ asset('css/achievements.css') }}?v={{ filemtime(public_path('css/achievements.css')) }}">

        @stack('styles')
        @auth
            <link rel="stylesheet" href="{{ asset('css/site-timer.css') }}?v={{ filemtime(public_path('css/site-timer.css')) }}">
            <script defer src="{{ asset('js/site-timer.js') }}?v={{ filemtime(public_path('js/site-timer.js')) }}"></script>
        @endauth
    </head>
    <body class="font-sans antialiased">
        <div class="ui-app">
            {{-- Навигация требует авторизации; публичные страницы (новости) рендерятся без неё --}}
            @auth
                @include('layouts.navigation')
            @else
                {{-- Гостю (публичные новости) — короткая шапка: логотип, тема и «Войти» --}}
                <nav class="ui-nav" aria-label="Шапка сайта">
                    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-4" style="height: var(--ui-nav-h)">
                        <a href="{{ route('news.index') }}" class="ui-brand shrink-0" aria-label="{{ config('app.name', 'УТИ') }} — учёт производства">
                            <x-application-logo class="ui-brand__logo" />
                            <span class="leading-tight">
                                <span class="ui-brand__name block">{{ config('app.name', 'УТИ') }}</span>
                                <span class="ui-brand__sub block">учёт производства</span>
                            </span>
                        </a>
                        <div class="flex items-center gap-2">
                            <x-theme-switcher />
                            @if (Route::has('login'))
                                <a href="{{ route('login') }}" class="ui-btn ui-btn--primary">Войти</a>
                            @endif
                        </div>
                    </div>
                </nav>
            @endauth

            @isset($header)
                <header class="ui-page-header">
                    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
                        {{ $header }}
                    </div>
                </header>
            @endisset

            <main class="app-main">
                {{-- Форма была отправлена с устаревшей страницы (419) — данные возвращены в форму --}}
                @if(session('csrf_expired'))
                    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-4">
                        <div class="ui-flash ui-flash--warn" role="alert">
                            {{ session('csrf_expired') }}
                        </div>
                    </div>
                @endif

                {{ $slot }}
            </main>
        </div>


        {{-- Текст для всплывающего сообщения, когда страница осталась внизу (js/keep-scroll.js) --}}
        <div id="keep-scroll-flash" hidden
             data-ok="{{ session('ok') }}"
             data-link="{{ is_array(session('ok_link')) ? (session('ok_link')['url'] ?? '') : '' }}"
             data-link-text="{{ is_array(session('ok_link')) ? (session('ok_link')['label'] ?? '') : '' }}"
             data-error="{{ session('error') ?: (isset($errors) && $errors->any() ? $errors->first() : '') }}"></div>

        {{-- «Сохранено · Отменить»: после сохранения ремонта или статуса исследования (RecordReviewController::rememberUndo) --}}
        @if($undo = session('undo'))
            <div class="ui-undo" role="status" x-data="{ show: true, left: {{ (int) $undo['seconds'] }} }"
                 x-init="const t = setInterval(() => { if (--left <= 0) { show = false; clearInterval(t); } }, 1000)" x-show="show" x-transition.opacity>
                <span class="ui-undo__text">✓ {{ $undo['message'] }}</span>
                <form method="POST" action="{{ $undo['url'] }}">
                    @csrf
                    <button type="submit" class="ui-undo__btn">Отменить <span class="tabular-nums opacity-70" x-text="'· ' + left"></span></button>
                </form>
                <button type="button" class="ui-undo__x" aria-label="Закрыть" @click="show = false">×</button>
            </div>
        @endif

        {{-- ПАНЕЛЬ ОНЛАЙН --}}
        @include('partials.presence')

        {{-- ЧАТ (правый нижний угол) --}}
        @include('partials.chat-widget')
        @include('partials.consent')

        {{-- ГЛОБАЛЬНЫЙ ТАЙМЕР ПИН --}}
        <script>
            window.GLOBAL_PIN_MAP = @json($globalVerifiedWorkersMap ?? []);
            
            function startGlobalPinTimers() {
                document.querySelectorAll('[data-pin-timer]').forEach(function(el) {
                    var name = el.getAttribute('data-pin-timer');
                    var expires = window.GLOBAL_PIN_MAP[name];
                    
                    if (!expires) {
                        el.innerHTML = '<span class="text-[11px]" style="color: var(--ui-muted)">Нет ПИН</span>';
                        return;
                    }
                    
                    function tick() {
                        var rem = Math.floor(expires - (Date.now() / 1000));
                        if (rem <= 0) {
                            el.innerHTML = '<span class="text-[11px] font-medium" style="color: var(--ui-bad)">Истёк</span>';
                            return;
                        }
                        var h = Math.floor(rem / 3600);
                        var m = Math.floor((rem % 3600) / 60);
                        var s = rem % 60;
                        function p(n){return n<10?'0'+n:String(n);}
                        
                        // Цвета — токены темы (контраст ≥ 4.5:1); замок — иконка, а не эмодзи
                        var color = rem <= 15 * 60 ? 'var(--ui-warn)' : 'var(--ui-good)';
                        var lock = '<svg aria-hidden="true" width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" style="display:inline;vertical-align:-1px;margin-right:2px"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/></svg>';
                        el.innerHTML = '<span class="text-[11px] font-medium font-mono tabular-nums" style="color: ' + color + '" title="ПИН действует ещё">' + lock + p(h)+':'+p(m)+':'+p(s) + '</span>';
                        setTimeout(tick, 1000);
                    }
                    tick();
                });
            }
            document.addEventListener('DOMContentLoaded', startGlobalPinTimers);
        </script>

        @stack('scripts')
    </body>
</html>
