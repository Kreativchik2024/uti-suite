<nav x-data="{ open: false }" class="ui-nav">
    @php
        $currentWorkers = session('workstation_workers', []);
        $workersCount   = count($currentWorkers);
        $activePins     = $globalVerifiedWorkersMap ?? [];
        $currentSheet   = request()->route('sheet');
        $user           = Auth::user();
        $canSwitch      = ($availableSections ?? collect())->count() > 1 || $user->isAdmin();

        // Вкладки учёта текущего участка (config/sheets.php → 'section')
        $recordTabs = collect($sectionSheets ?? [])->map(fn ($cfg) => $cfg['title'] ?? '')->all();
        $hasFirmware = (bool) ($currentSection?->has_firmware);

        $initials = collect(preg_split('/\s+/u', trim($user->name)))
            ->filter()->take(2)->map(fn ($p) => mb_strtoupper(mb_substr($p, 0, 1)))->implode('');
        $roleLabel = \App\Models\User::ROLES[$user->role] ?? '';
        // Новые достижения (и ушедшие переходящие) — до открытия страницы
        $newAchievements = \App\Models\Achievement::query()->whereNull('seen_at')
            ->whereIn('employee_id', \App\Models\Employee::query()->where('user_id', $user->id)->select('id'))->count();
        // Меню администратора — один список для десктопа (с иконками) и мобильного меню
        $adminLinks = $user->isAdmin() ? [
            ['route' => 'sections.index',           'active' => 'sections.*',           'label' => 'Участки',                'icon' => 'M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4'],
            ['route' => 'users.index',              'active' => 'users.*',              'label' => 'Пользователи',           'icon' => 'M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197'],
            ['route' => 'employees.index',          'active' => 'employees.*',          'label' => 'Сотрудники',             'icon' => 'M10 6H5a2 2 0 00-2 2v9a2 2 0 002 2h14a2 2 0 002-2V8a2 2 0 00-2-2h-5m-4 0V5a2 2 0 114 0v1m-4 0a2 2 0 104 0m-5 8a2 2 0 100-4 2 2 0 000 4zm0 0c1.306 0 2.417.835 2.83 2M9 14a3.001 3.001 0 00-2.83 2M15 11h3m-3 4h2'],
            ['route' => 'firmware.categories.index', 'active' => 'firmware.categories.*', 'label' => 'Категории прошивок',   'icon' => 'M7 7h.01M7 3h5a1.99 1.99 0 011.414.586l7 7a2 2 0 010 2.828l-7 7a2 2 0 01-2.828 0l-7-7A1.994 1.994 0 013 12V7a4 4 0 014-4z'],
            ['route' => 'fault-codes.index',        'active' => 'fault-codes.*',        'label' => 'Коды неисправностей',    'icon' => 'M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z'],
            // «Профили» — подменю каскадом: что и чем прошивают флешеры (профиль с сайта главнее локального)
            ['route' => 'comm-profile.index',       'active' => ['comm-profile.*', 'comm-licenses.*', 'camera-profile.*'],
             'label' => 'Профили',                  'icon' => 'M12 6V4m0 2a2 2 0 100 4m0-4a2 2 0 110 4m-6 8a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4m6 6v10m6-2a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4',
             'children' => [
                 ['route' => 'camera-profile.index', 'active' => 'camera-profile.*', 'label' => 'Камеры'],
                 ['route' => 'comm-profile.index',   'active' => ['comm-profile.*', 'comm-licenses.*'], 'label' => 'Модуль связи'],
             ]],
            ['route' => 'stations.index',           'active' => 'stations.*',           'label' => 'Станции',                'icon' => 'M15 7a2 2 0 012 2m4 0a6 6 0 01-7.743 5.743L11 17H9v2H7v2H4a1 1 0 01-1-1v-2.586a1 1 0 01.293-.707l5.964-5.964A6 6 0 1121 9z'],
            ['route' => 'repair-items.index',       'active' => 'repair-items.*',       'label' => 'Узлы ремонта и замены',  'icon' => 'M11.42 15.17L17.25 21A2.652 2.652 0 0021 17.25l-5.877-5.877m0 0l2.496-3.03M11.42 15.17l-4.655 5.653a2.548 2.548 0 11-3.586-3.586l6.837-5.63',
             'badge' => \App\Support\NavCounters::remember('repair-items', fn () => app(\App\Services\RepairCatalog::class)->pendingCount())],
            ['route' => 'field-prefills.index',     'active' => 'field-prefills.*',     'label' => 'Заготовки полей',        'icon' => 'M4 7h16M4 12h10M4 17h6m9-3l-3 3m0 0l-3-3m3 3V10'],
            ['route' => 'audit.index',              'active' => 'audit.*',              'label' => 'Журнал действий',        'icon' => 'M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-3 7h3m-3 4h3m-6-4h.01M9 16h.01'],
            ['route' => 'system.index',             'active' => 'system.*',             'label' => 'Состояние сервера',      'icon' => 'M5 12h14M5 12a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v4a2 2 0 01-2 2M5 12a2 2 0 00-2 2v4a2 2 0 002 2h14a2 2 0 002-2v-4a2 2 0 00-2-2m-2-4h.01M17 16h.01'],
            ['route' => 'system.client-errors',     'active' => 'system.client-errors', 'label' => 'Ошибки флешеров',       'icon' => 'M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z'],
        ] : [];
        $isAdminArea = request()->routeIs(...array_column($adminLinks, 'active'));

        // ПИН: в пункте «Исполнители» — только ближайший к истечению таймер, полный список — в подсказке
        // (и в меню пользователя / мобильном меню, как раньше). Логика ПИН не меняется: это только показ.
        $pinNearest = $activePins ? array_search(min($activePins), $activePins, true) : null;
        $pinTitle = collect($activePins)
            ->map(fn ($exp, $name) => $name . ' — до ' . \Illuminate\Support\Carbon::createFromTimestamp($exp)->timezone(config('app.timezone'))->format('H:i'))
            ->prepend('Активные ПИН: ' . count($activePins))
            ->implode("\n");

        // Отчёты: состав по ролям прежний; один пункт — обычная ссылка, несколько — «Отчёты ▾»
        $reportLinks = array_values(array_filter([
            ['url' => route('stats.index'), 'active' => request()->routeIs('stats.*'), 'label' => 'Статистика'],
            $user->canManageContent() ? ['url' => route('reports.shift'),   'active' => request()->routeIs('reports.shift', 'reports.shift.*'), 'label' => 'Отчёт по смене'] : null,
            $user->canManageContent() ? ['url' => route('reports.defects'), 'active' => request()->routeIs('reports.defects'),                  'label' => 'Причины брака'] : null,
            $user->canManageContent() ? ['url' => route('achievements.norms'), 'active' => request()->routeIs('achievements.norms'), 'label' => 'Нормы за смену'] : null,
        ]));

        $adminChildren = array_map(fn ($l) => [
            'url' => route($l['route']), 'active' => request()->routeIs(...(array) $l['active']), 'label' => $l['label'],
            'icon' => $l['icon'] ?? null, 'badge' => $l['badge'] ?? null,
            'children' => array_map(fn ($c) => ['url' => route($c['route']), 'active' => request()->routeIs(...(array) $c['active']), 'label' => $c['label']], $l['children'] ?? []),
        ], $adminLinks);

        // ЕДИНЫЙ список пунктов для верхнего и мобильного меню.
        // Пункт: label, url, active; группа — children (+ menuLabel, empty, grid, width); mobileLabel — подпись в бургере.
        $navItems = array_values(array_filter([
            ['key' => 'dashboard', 'label' => 'Главная', 'url' => route('dashboard'), 'active' => request()->routeIs('dashboard')],
            ['key' => 'records', 'label' => 'Учёт', 'active' => request()->routeIs('records.*'),
             'menuLabel' => 'Вкладки учёта · ' . $currentSection?->name, 'empty' => 'У этого участка пока нет вкладок учёта.',
             'grid' => true, 'width' => 'w-[min(560px,90vw)]',
             'children' => collect($recordTabs)->map(fn ($label, $slug) => ['url' => route('records.index', $slug), 'active' => $currentSheet === $slug, 'label' => $label, 'dot' => true])->values()->all()],
            ['key' => 'workers', 'label' => 'Исполнители', 'url' => route('workstation.show'), 'active' => request()->routeIs('workstation.*'),
             'count' => $workersCount, 'pin' => $pinNearest, 'title' => $activePins ? $pinTitle : null],
            $hasFirmware ? ['key' => 'firmware', 'label' => 'Прошивки', 'mobileLabel' => 'Прошивки и инструкции', 'url' => route('firmware.index'),
                            'active' => request()->routeIs('firmware.*') && !request()->routeIs('firmware.categories.*')] : null,
            count($reportLinks) > 1
                ? ['key' => 'reports', 'label' => 'Отчёты', 'width' => 'w-56', 'children' => $reportLinks]
                : $reportLinks[0] + ['key' => 'reports'],
            $user->can('defects.view')
                ? ['key' => 'defect-boards', 'label' => 'Журнал брака', 'url' => route('defect-boards.index'), 'active' => request()->routeIs('defect-boards.*')] : null,
            $user->isMaster()
                ? ['key' => 'employees', 'label' => 'Сотрудники', 'url' => route('employees.index'), 'active' => request()->routeIs('employees.*')] : null,
            $user->isAdmin()
                ? ['key' => 'admin', 'label' => 'Админ', 'mobileLabel' => 'Администрирование', 'width' => 'w-60', 'active' => $isAdminArea, 'children' => $adminChildren] : null,
        ]));
        foreach ($navItems as &$navItem) {
            if (isset($navItem['children']) && !isset($navItem['active'])) {
                $navItem['active'] = collect($navItem['children'])->contains('active', true);
            }
        }
        unset($navItem);
    @endphp

    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div class="flex items-center justify-between gap-4" style="height: var(--ui-nav-h)">

            {{-- Бренд: только логотип, подпись — в title (не съедает ширину меню) --}}
            <a href="{{ route('dashboard') }}" class="ui-brand shrink-0" title="{{ config('app.name', 'УТИ') }} — учёт производства" aria-label="{{ config('app.name', 'УТИ') }} — учёт производства, на главную">
                <x-application-logo class="ui-brand__logo" />
                {{-- Подпись скрыта всегда; тема «Терминал» показывает её в боковой панели (span.hidden в terminal.css) --}}
                <span class="hidden">
                    <span class="ui-brand__name block">{{ config('app.name', 'УТИ') }}</span>
                    <span class="ui-brand__sub block">учёт производства</span>
                </span>
            </a>

            {{-- Основные разделы (десктоп от 1200 px, см. public/css/nav.css) — из единого $navItems --}}
            <div class="hidden md:flex ui-nav__links items-center gap-1 flex-1 min-w-0">
                @foreach($navItems as $item)
                    @isset($item['children'])
                        <div class="relative" data-nav-group="{{ $item['key'] }}" x-data="{ open: false }" @click.outside="open = false" @keydown.escape.window="open = false">
                            <button type="button" @click="open = !open" :aria-expanded="open" aria-haspopup="true"
                                    class="ui-navlink {{ $item['active'] ? 'ui-navlink--active' : '' }}">
                                {{ $item['label'] }}
                                <svg class="w-4 h-4 transition-transform" :class="open && 'rotate-180'" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7"/></svg>
                            </button>
                            <div x-show="open" x-cloak
                                 x-transition:enter="transition ease-out duration-150" x-transition:enter-start="opacity-0 -translate-y-1" x-transition:enter-end="opacity-100 translate-y-0"
                                 x-transition:leave="transition ease-in duration-100" x-transition:leave-start="opacity-100" x-transition:leave-end="opacity-0"
                                 class="ui-menu absolute left-0 top-full mt-2 z-50 {{ $item['width'] ?? 'w-56' }}">
                                @isset($item['menuLabel'])<div class="ui-menu__label">{{ $item['menuLabel'] }}</div>@endisset
                                @if(empty($item['children']) && isset($item['empty']))
                                    <div class="px-2.5 py-3 text-sm" style="color: var(--ui-muted)">{{ $item['empty'] }}</div>
                                @endif
                                <div class="{{ !empty($item['grid']) ? 'grid grid-cols-2 gap-0.5 max-h-[70vh] overflow-y-auto' : '' }}">
                                    @foreach($item['children'] as $child)
                                        @if(!empty($child['children']))
                                            {{-- подменю каскадом: по нажатию раскрывается справа --}}
                                            <div class="relative" x-data="{ sub: false }" @click.outside="sub = false">
                                                <button type="button" @click="sub = !sub" :aria-expanded="sub"
                                                        class="ui-menu__item w-full {{ $child['active'] ? 'ui-menu__item--active' : '' }}">
                                                    @if(!empty($child['icon']))<svg class="w-4 h-4 opacity-70" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="{{ $child['icon'] }}"/></svg>@endif
                                                    <span class="flex-1 text-left">{{ $child['label'] }}</span>
                                                    <svg class="w-4 h-4 opacity-70 transition-transform" :class="sub && 'rotate-90'" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7"/></svg>
                                                </button>
                                                <div x-show="sub" x-cloak
                                                     x-transition:enter="transition ease-out duration-150" x-transition:enter-start="opacity-0 -translate-x-1" x-transition:enter-end="opacity-100 translate-x-0"
                                                     class="ui-menu absolute left-full top-0 ml-1 z-50 w-48">
                                                    @foreach($child['children'] as $sub)
                                                        <a href="{{ $sub['url'] }}" class="ui-menu__item {{ $sub['active'] ? 'ui-menu__item--active' : '' }}">{{ $sub['label'] }}</a>
                                                    @endforeach
                                                </div>
                                            </div>
                                            @continue
                                        @endif
                                        <a href="{{ $child['url'] }}" class="ui-menu__item {{ $child['active'] ? 'ui-menu__item--active' : '' }}">
                                            @if(!empty($child['icon']))<svg class="w-4 h-4 opacity-70" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="{{ $child['icon'] }}"/></svg>@endif
                                            @if(!empty($child['dot']))<span class="ui-menu__dot"></span>@endif
                                            <span class="flex-1 truncate">{{ $child['label'] }}</span>
                                            @if(!empty($child['badge']))<span class="text-xs font-semibold tabular-nums" style="color: var(--ui-bad)" title="Ждут проверки">{{ $child['badge'] }}</span>@endif
                                        </a>
                                    @endforeach
                                </div>
                            </div>
                        </div>
                    @else
                        <a href="{{ $item['url'] }}" data-nav-item="{{ $item['key'] }}" class="ui-navlink {{ $item['active'] ? 'ui-navlink--active' : '' }}"
                           @if(!empty($item['title'])) title="{{ $item['title'] }}" @endif><span>{{ $item['label'] }}</span>@if(!empty($item['count']))<span class="ui-navlink__count">{{ $item['count'] }}</span>@endif @if(!empty($item['pin']))<span class="ui-nav__pin" data-pin-timer="{{ $item['pin'] }}"></span>@if(count($activePins) > 1)<span class="ui-nav__pin-more">+{{ count($activePins) - 1 }}</span>@endif @endif</a>
                    @endif
                @endforeach
            </div>

            {{-- Справа: тема + профиль --}}
            <div class="flex items-center gap-1.5">
                {{-- Поиск по участку (горячая клавиша «/») --}}
                <a href="{{ route('search') }}" class="ui-iconbtn" title="Поиск по номеру борта, серийнику… (клавиша /)" aria-label="Поиск"
                   x-data @keydown.window="if ($event.key === '/' && !['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName) && !document.activeElement.isContentEditable) { $event.preventDefault(); window.location = '{{ route('search') }}'; }">
                    <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/></svg>
                </a>
                <x-theme-switcher />

                <div class="relative hidden md:block" x-data="{ open: false }" @click.outside="open = false" @keydown.escape.window="open = false">
                    {{-- Имя и роль — в title и в шапке выпадающего меню, у аватара не показываем (экономит ширину меню) --}}
                    <button type="button" @click="open = !open" :aria-expanded="open"
                            title="{{ $user->name }}{{ $roleLabel ? ' · ' . $roleLabel : '' }}" aria-label="Меню пользователя: {{ $user->name }}"
                            class="flex items-center gap-2.5 h-10 pl-1 pr-2 rounded-xl transition hover:bg-[var(--ui-surface-hover)]">
                        <span class="ui-avatar">{{ $initials }}</span>
                        {{-- скрыто всегда; тема «Терминал» показывает в боковой панели --}}
                        <span class="hidden text-left leading-tight">
                            <span class="block text-sm font-semibold" style="color: var(--ui-text)">{{ \Illuminate\Support\Str::limit($user->name, 24) }}</span>
                            <span class="block text-[11px]" style="color: var(--ui-muted)">{{ $roleLabel }}</span>
                        </span>
                        <svg class="w-4 h-4" style="color: var(--ui-faint)" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7"/></svg>
                    </button>
                    <div x-show="open" x-cloak
                         x-transition:enter="transition ease-out duration-150" x-transition:enter-start="opacity-0 -translate-y-1" x-transition:enter-end="opacity-100 translate-y-0"
                         class="ui-menu absolute right-0 top-full mt-2 z-50 w-64">
                        <div class="px-2.5 py-2">
                            <div class="text-sm font-semibold truncate" style="color: var(--ui-text)">{{ $user->name }}</div>
                            <div class="text-xs truncate" style="color: var(--ui-muted)">{{ $roleLabel ? $roleLabel . ' · ' : '' }}{{ $user->email }}</div>
                        </div>

                        @php $pgpComplaints = app(\App\Services\PgpComplaints::class); @endphp
                        @if($pgpComplaints->cfg())
                            @php $pgpOpen = $pgpComplaints->openCount(); @endphp
                            <div class="ui-menu__sep"></div>
                            <a href="{{ route('records.index', ['pgp', 'tech' => 'open']) }}" class="ui-menu__item justify-between">
                                <span style="color: var(--ui-text-2)">Необработанные рекламации ПГП</span>
                                <span class="font-semibold tabular-nums" style="color: {{ $pgpOpen ? 'var(--ui-bad)' : 'var(--ui-muted)' }}">{{ $pgpOpen }}</span>
                            </a>
                        @endif

                        {{-- Исполнители: борта вернулись на ПГП после ремонта — перепроверить и поставить «Сдан» --}}
                        @php $retSvc = app(\App\Services\PgpDefectResearch::class); $retCount = \App\Support\NavCounters::remember('returned', fn () => $retSvc->returnedFromRepair() ? $retSvc->returnedFromRepairCount() : null); @endphp
                        @if($retCount !== null)
                            <a href="{{ route('records.index', ['pgp', 'returned' => 1]) }}" class="ui-menu__item justify-between">
                                <span style="color: var(--ui-text-2)">ПГП: вернулись после ремонта</span>
                                <span class="font-semibold tabular-nums" style="color: {{ $retCount ? 'var(--ui-accent-text)' : 'var(--ui-muted)' }}">{{ $retCount }}</span>
                            </a>
                        @endif

                        {{-- Технолог: замена — нужен акт; ремонт в конвейере — нужна приёмка --}}
                        @if($user->can('research.act'))
                            @php $actSvc = app(\App\Services\PgpDefectResearch::class); $actCount = \App\Support\NavCounters::remember('acts', fn () => $actSvc->actsNeeded() ? $actSvc->actsNeededCount() : null); @endphp
                            @if($actCount !== null)
                                <a href="{{ route('records.index', ['research', 'act' => 'needed']) }}" class="ui-menu__item justify-between">
                                    <span style="color: var(--ui-text-2)">После ремонта и замены: проверка</span>
                                    <span class="font-semibold tabular-nums" style="color: {{ $actCount ? 'var(--ui-bad)' : 'var(--ui-muted)' }}">{{ $actCount }}</span>
                                </a>
                            @endif
                        @endif

                        {{-- Ремонтник: брак ПГП, пока исследование не отмечено «исправлено» --}}
                        @if($user->can('research.repair'))
                            @php $repairSvc = app(\App\Services\PgpDefectResearch::class); $repairCount = \App\Support\NavCounters::remember('repair', fn () => $repairSvc->openForRepair() ? $repairSvc->openForRepairCount() : null); @endphp
                            @if($repairCount !== null)
                                <a href="{{ route('records.index', ['research', 'repair' => 'open']) }}" class="ui-menu__item justify-between">
                                    <span style="color: var(--ui-text-2)">Брак ПГП на ремонт</span>
                                    <span class="font-semibold tabular-nums" style="color: {{ $repairCount ? 'var(--ui-bad)' : 'var(--ui-muted)' }}">{{ $repairCount }}</span>
                                </a>
                                {{-- По статусам: сколько ещё не начато и сколько в работе --}}
                                @if($repairCount)
                                    @php $byStatus = \App\Support\NavCounters::remember('repair-by-status', fn () => $repairSvc->openForRepairByStatus()); @endphp
                                    @foreach(['new' => 'не обработан', 'in_work' => 'в работе', 'analysis' => 'в разборе'] as $rsKey => $rsLabel)
                                        @if($byStatus[$rsKey] ?? 0)
                                            <a href="{{ route('records.index', ['research', 'repair' => 'open', 'rs' => $rsKey]) }}" class="ui-menu__item justify-between !py-1 pl-6 text-xs">
                                                <span style="color: var(--ui-muted)">— {{ $rsLabel }}</span>
                                                <span class="font-semibold tabular-nums" style="color: var(--ui-text-2)">{{ $byStatus[$rsKey] }}</span>
                                            </a>
                                        @endif
                                    @endforeach
                                @endif
                            @endif
                        @endif

                        {{-- Участок: выбор (если их несколько) или просто название --}}
                        @if($currentSection)
                            <div class="ui-menu__sep"></div>
                            <div class="ui-menu__label">Участок</div>
                            @if($canSwitch)
                                @foreach($availableSections as $sec)
                                    <form method="POST" action="{{ route('section.switch') }}">
                                        @csrf
                                        <input type="hidden" name="section_id" value="{{ $sec->id }}">
                                        <button type="submit" class="ui-menu__item {{ $sec->id === $currentSection->id ? 'ui-menu__item--active' : '' }}">
                                            <span class="ui-menu__dot"></span><span class="flex-1 truncate">{{ $sec->name }}</span>
                                            @if($sec->id === $currentSection->id)
                                                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M5 13l4 4L19 7"/></svg>
                                            @endif
                                        </button>
                                    </form>
                                @endforeach
                                @if($user->isAdmin())
                                    <a href="{{ route('sections.index') }}" class="ui-menu__item" style="color: var(--ui-muted)">Управление участками…</a>
                                @endif
                            @else
                                <div class="px-2.5 py-1.5 text-sm" style="color: var(--ui-text-2)">{{ $currentSection->name }}</div>
                            @endif
                        @endif

                        @if(!empty($activePins))
                            <div class="ui-menu__sep"></div>
                            <div class="ui-menu__label">Активные ПИН</div>
                            @foreach($activePins as $name => $expires)
                                <div class="flex items-center justify-between px-2.5 py-1">
                                    <span class="text-sm" style="color: var(--ui-text-2)">{{ $name }}</span>
                                    <span data-pin-timer="{{ $name }}"></span>
                                </div>
                            @endforeach
                        @endif

                        <div class="ui-menu__sep"></div>
                        @if(\App\Models\Setting::gamesEnabled() || $user->isAdmin())
                            <a href="{{ route('games.index') }}" class="ui-menu__item {{ request()->routeIs('games.*') ? 'ui-menu__item--active' : '' }}">
                                <svg class="w-4 h-4 opacity-70" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11 4a2 2 0 114 0v1a1 1 0 001 1h3a1 1 0 011 1v3a1 1 0 01-1 1h-1a2 2 0 100 4h1a1 1 0 011 1v3a1 1 0 01-1 1h-3a1 1 0 01-1-1v-1a2 2 0 10-4 0v1a1 1 0 01-1 1H7a1 1 0 01-1-1v-3a1 1 0 00-1-1H4a2 2 0 110-4h1a1 1 0 001-1V7a1 1 0 011-1h3a1 1 0 001-1V4z"/></svg>
                                Игры
                                @unless(\App\Models\Setting::gamesEnabled())<span class="ml-auto text-[11px]" style="color: var(--ui-muted)">выкл.</span>@endunless
                            </a>
                        @endif
                        <a href="{{ route('people.show', $user->id) }}" class="ui-menu__item">
                            <svg class="w-4 h-4 opacity-70" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"/></svg>
                            Мой профиль
                        </a>
                        <a href="{{ route('achievements.index') }}" class="ui-menu__item {{ request()->routeIs('achievements.index', 'achievements.showcase') ? 'ui-menu__item--active' : '' }}">
                            <svg class="w-4 h-4 opacity-70" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 3h14M7 3v6a5 5 0 0010 0V3M7 5H4v1a3 3 0 003 3M17 5h3v1a3 3 0 01-3 3M12 14v4M8 21h8M10 18h4"/></svg>
                            Достижения
                            @if($newAchievements)<span class="ach__new ml-auto">{{ $newAchievements }}</span>@endif
                        </a>
                        <a href="{{ route('profile.edit') }}" class="ui-menu__item {{ request()->routeIs('profile.edit') ? 'ui-menu__item--active' : '' }}">
                            <svg class="w-4 h-4 opacity-70" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 6V4m0 2a2 2 0 100 4m0-4a2 2 0 110 4m-6 8a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4m6 6v10m6-2a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4"/></svg>
                            Настройки профиля
                        </a>
                        <a href="{{ route('reports.my-shift') }}" class="ui-menu__item {{ request()->routeIs('reports.my-shift*') ? 'ui-menu__item--active' : '' }}">
                            <svg class="w-4 h-4 opacity-70" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>
                            Моя смена
                        </a>
                        <form method="POST" action="{{ route('logout') }}">
                            @csrf
                            <button type="submit" class="ui-menu__item" style="color: var(--ui-bad)">
                                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1"/></svg>
                                Выйти
                            </button>
                        </form>
                    </div>
                </div>

                @include('partials.site-timer')

                {{-- Бургер (мобильные) --}}
                <button type="button" @click="open = !open" class="ui-iconbtn ui-nav__burger" aria-label="Меню" :aria-expanded="open ? 'true' : 'false'">
                    <svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path x-show="!open" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16"/>
                        <path x-show="open" x-cloak stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/>
                    </svg>
                </button>
            </div>
        </div>
    </div>

    {{-- Мобильное меню --}}
    <div x-show="open" x-cloak x-transition.opacity class="ui-nav__mobile border-t" style="border-color: var(--ui-border)"
         @click="$event.target.closest('a') && (open = false)">
        <div class="px-4 py-3 space-y-1 max-h-[75vh] overflow-y-auto">
            <div class="flex items-center gap-3 px-1 pb-3 mb-1 border-b" style="border-color: var(--ui-border)">
                <span class="ui-avatar">{{ $initials }}</span>
                <div class="min-w-0">
                    <div class="text-sm font-semibold truncate" style="color: var(--ui-text)">{{ $user->name }}</div>
                    <div class="text-xs" style="color: var(--ui-muted)">{{ $roleLabel }}</div>
                </div>
            </div>

            @if($currentSection && $canSwitch)
                <div class="ui-menu__label">Участок</div>
                <form method="POST" action="{{ route('section.switch') }}" class="px-1 pb-2">
                    @csrf
                    <select name="section_id" onchange="this.form.submit()" class="w-full rounded-[10px] px-3 py-2 text-sm" aria-label="Участок">
                        @foreach($availableSections as $sec)
                            <option value="{{ $sec->id }}" @selected($sec->id === $currentSection->id)>{{ $sec->name }}</option>
                        @endforeach
                    </select>
                </form>
            @endif

            {{-- Пункты — тот же $navItems, что и в верхнем меню; группы раскрываются на месте --}}
            @foreach($navItems as $item)
                @isset($item['children'])
                    <div x-data="{ expanded: {{ $item['active'] ? 'true' : 'false' }} }">
                        <button type="button" @click="expanded = !expanded" :aria-expanded="expanded" class="ui-menu__item justify-between {{ $item['active'] ? 'ui-menu__item--active' : '' }}">
                            <span>{{ $item['mobileLabel'] ?? $item['label'] }}</span>
                            <svg class="w-4 h-4 transition-transform" :class="expanded && 'rotate-180'" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7"/></svg>
                        </button>
                        <div x-show="expanded" x-cloak class="pl-3 mt-0.5 space-y-0.5">
                            @foreach($item['children'] as $child)
                                @if(!empty($child['children']))
                                    <div x-data="{ sub: {{ $child['active'] ? 'true' : 'false' }} }">
                                        <button type="button" @click="sub = !sub" :aria-expanded="sub" class="ui-menu__item w-full justify-between {{ $child['active'] ? 'ui-menu__item--active' : '' }}">
                                            <span>{{ $child['label'] }}</span>
                                            <svg class="w-4 h-4 transition-transform" :class="sub && 'rotate-90'" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7"/></svg>
                                        </button>
                                        <div x-show="sub" x-cloak class="pl-4">
                                            @foreach($child['children'] as $sub)
                                                <a href="{{ $sub['url'] }}" class="ui-menu__item {{ $sub['active'] ? 'ui-menu__item--active' : '' }}">{{ $sub['label'] }}</a>
                                            @endforeach
                                        </div>
                                    </div>
                                    @continue
                                @endif
                                <a href="{{ $child['url'] }}" class="ui-menu__item {{ $child['active'] ? 'ui-menu__item--active' : '' }}">
                                    @if(!empty($child['dot']))<span class="ui-menu__dot"></span>@endif{{ $child['label'] }}
                                    @if(!empty($child['badge']))<span class="ml-auto text-xs font-semibold tabular-nums" style="color: var(--ui-bad)" title="Ждут проверки">{{ $child['badge'] }}</span>@endif
                                </a>
                            @endforeach
                        </div>
                    </div>
                @else
                    <a href="{{ $item['url'] }}" class="ui-menu__item {{ $item['active'] ? 'ui-menu__item--active' : '' }}"><span>{{ $item['mobileLabel'] ?? $item['label'] }}</span>@if(!empty($item['count']))<span class="ui-navlink__count ml-auto">{{ $item['count'] }}</span>@endif</a>
                @endif
            @endforeach

            @if(!empty($activePins))
                <div class="ui-menu__label pt-3">Активные ПИН</div>
                @foreach($activePins as $name => $expires)
                    <div class="flex items-center justify-between px-2.5 py-1">
                        <span class="text-sm" style="color: var(--ui-text-2)">{{ $name }}</span>
                        <span data-pin-timer="{{ $name }}"></span>
                    </div>
                @endforeach
            @endif

            <div class="ui-menu__sep"></div>
            @if(\App\Models\Setting::gamesEnabled() || $user->isAdmin())
                <a href="{{ route('games.index') }}" class="ui-menu__item {{ request()->routeIs('games.*') ? 'ui-menu__item--active' : '' }}">Игры</a>
            @endif
            <a href="{{ route('reports.my-shift') }}" class="ui-menu__item {{ request()->routeIs('reports.my-shift*') ? 'ui-menu__item--active' : '' }}">Моя смена</a>
            <a href="{{ route('people.show', $user->id) }}" class="ui-menu__item">Мой профиль</a>
            <a href="{{ route('achievements.index') }}" class="ui-menu__item">Достижения @if($newAchievements)<span class="ach__new ml-auto">{{ $newAchievements }}</span>@endif</a>
            <a href="{{ route('profile.edit') }}" class="ui-menu__item">Настройки профиля</a>
            <form method="POST" action="{{ route('logout') }}">
                @csrf
                <button type="submit" class="ui-menu__item" style="color: var(--ui-bad)">Выйти</button>
            </form>
        </div>
    </div>
</nav>
