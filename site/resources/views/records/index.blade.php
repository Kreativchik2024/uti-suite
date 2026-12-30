<x-app-layout>
    <x-slot name="header">
        <div class="flex flex-col sm:flex-row sm:justify-between sm:items-center gap-4">
            <div class="flex items-center gap-3.5">
                <span class="ui-icon-tile">
                    <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 10h18M3 14h18m-9-4v8m-7 0h14a2 2 0 002-2V6a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"/>
                    </svg>
                </span>
                <div>
                    <h2>{{ $cfg['title'] }}</h2>
                    <p class="text-sm mt-0.5" style="color: var(--ui-muted)">
                        {{ ($q || $period) ? 'Найдено' : 'Всего записей' }}: <span class="font-semibold" style="color: var(--ui-text-2)">{{ number_format($records->total(), 0, ',', ' ') }}</span>
                    </p>
                </div>
            </div>
            <div class="flex flex-wrap gap-2">
            @if($sheet === 'research' && in_array(auth()->user()->role, ['admin', 'master', 'technologist', 'repair'], true))
                <a class="ui-btn ui-btn--ghost" href="{{ route('repair-outcomes.index') }}">Узлы после ремонта</a>
            @endif
            @if(auth()->user()->canManageContent())
                <a href="{{ route('records.import.form', $sheet) }}" class="ui-btn ui-btn--ghost">Загрузить из файла</a>
            @endif
            <a href="{{ route('records.create', $sheet) }}" class="ui-btn ui-btn--primary">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.2" d="M12 4v16m8-8H4"/></svg>
                Добавить запись
            </a>
            </div>
        </div>
    </x-slot>

    <div class="py-6 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">

        {{-- Уведомления --}}
        <x-flash list="general" />

        {{-- Панель фильтров одной строкой: поиск, период, выгрузка выборки --}}
        @php
            // параметры текущей выборки, которые поиск и период должны сохранить
            $keepParams = collect(request()->only(['tech', 'returned', 'repaired', 'repair', 'rs', 'act', 'kind', 'cat', 'all', 'period']))
                ->when($listFilter && $listFilter['current'] !== '', fn ($c) => $c->put($listFilter['field'], $listFilter['current']))
                ->filter(fn ($v) => is_scalar($v) && $v !== '');
        @endphp
        <div class="rl-toolbar">
            <form method="GET" class="rl-search" role="search">
                <label class="ui-search">
                    <span class="sr-only">Поиск по записям</span>
                    <svg fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/></svg>
                    <input name="q" value="{{ $q }}" placeholder="Номер борта, S/N, № записи или фамилия…" autocomplete="off" maxlength="100"
                           title="Только цифры — поиск по номерам (борт, фюзеляж, S/N, IP) и № записи; с буквами — по всем текстовым полям">
                </label>
                @foreach($keepParams as $k => $v)
                    <input type="hidden" name="{{ $k }}" value="{{ $v }}">
                @endforeach
                <button type="submit" class="ui-btn ui-btn--ghost">Найти</button>
            </form>
            @if($q)
                <a href="{{ request()->fullUrlWithQuery(['q' => null, 'page' => null]) }}" class="ui-btn" style="color: var(--ui-muted)">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/></svg>
                    Сбросить
                </a>
            @endif

            {{-- Период: сегодня / текущая смена / неделя (App\Support\RecordPeriod) --}}
            <nav class="ui-segment rl-period" aria-label="Период">
                <a href="{{ request()->fullUrlWithQuery(['period' => null, 'page' => null]) }}"
                   class="ui-segment__item {{ $period === null ? 'ui-segment__item--active' : '' }}" @if($period === null) aria-current="page" @endif>Всё</a>
                @foreach($periods as $key => $label)
                    <a href="{{ request()->fullUrlWithQuery(['period' => $key, 'page' => null]) }}"
                       class="ui-segment__item {{ $period === $key ? 'ui-segment__item--active' : '' }}" @if($period === $key) aria-current="page" @endif
                       @if($key === 'shift') title="Текущая смена: {{ $shiftLabel }}, по времени внесения" @endif>{{ $label }}</a>
                @endforeach
            </nav>

            <span class="rl-toolbar__spacer"></span>

            @if($canExport ?? false)
                {{-- Выгрузка ровно того, что отобрано на странице (все страницы списка) --}}
                <a href="{{ route('records.export', array_merge([$sheet], request()->except('page'))) }}" class="ui-btn ui-btn--ghost"
                   title="Скачать в Excel все записи текущей выборки (с учётом поиска, периода и вкладок)">
                    <svg class="w-4 h-4" style="color: var(--ui-good)" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4"/></svg>
                    Excel
                </a>
            @endif
        </div>

        {{-- Вкладки-фильтры одной строкой (тип борта, подкатегории, ремонт, технолог); на телефоне — переносятся --}}
        <div class="rl-filterbar">
        {{-- Вкладки-фильтры (ПГП: тип борта). Список вкладок — из config/board_types.php --}}
        @if($listFilter)
            @php
                $lfTabs = [['value' => '', 'label' => 'Все', 'count' => $listFilter['total']]];
                foreach ($listFilter['options'] as $opt) {
                    $lfTabs[] = ['value' => $opt, 'label' => $opt, 'count' => $listFilter['counts'][$opt] ?? 0];
                }
                if (($listFilter['counts']['_none'] ?? 0) > 0 || $listFilter['current'] === '_none') {
                    $lfTabs[] = ['value' => '_none', 'label' => $listFilter['empty_label'] ?? 'Без значения', 'count' => $listFilter['counts']['_none'] ?? 0];
                }
            @endphp
            <nav class="flex flex-wrap items-center gap-2" aria-label="{{ $listFilter['label'] }}">
                <span class="text-sm font-medium mr-1" style="color: var(--ui-muted)">{{ $listFilter['label'] }}:</span>
                @foreach($lfTabs as $tab)
                    @php $active = $listFilter['current'] === $tab['value']; @endphp
                    <a href="{{ route('records.index', array_filter([$sheet, $listFilter['field'] => $tab['value'], 'q' => $q, 'period' => $period], fn ($v) => $v !== '' && $v !== null)) }}"
                       class="ui-btn ui-btn--sm {{ $active ? 'ui-btn--primary' : 'ui-btn--ghost' }}"
                       @if($active) aria-current="page" @endif>
                        {{ $tab['label'] }}
                        <span class="tabular-nums text-xs font-semibold px-1.5 rounded-full"
                              style="background: {{ $active ? 'rgba(255,255,255,.22)' : 'var(--ui-surface-hover)' }}">{{ number_format($tab['count'], 0, ',', ' ') }}</span>
                    </a>
                @endforeach
            </nav>
        @endif

        {{-- Исследования: подкатегории — борта и любые другие модули (по полю «Категория») --}}
        @if($researchTabs ?? null)
            <nav class="flex flex-wrap items-center gap-2" aria-label="Подкатегории исследований">
                <span class="text-sm font-medium mr-1" style="color: var(--ui-muted)">Что исследуем:</span>
                @php $allOn = ($researchCat ?? null) === null; @endphp
                <a href="{{ route('records.index', array_filter([$sheet, 'q' => $q ?: null, 'period' => $period])) }}"
                   class="ui-btn ui-btn--sm {{ $allOn ? 'ui-btn--primary' : 'ui-btn--ghost' }}" @if($allOn) aria-current="page" @endif>Все</a>
                @foreach($researchTabs as $key => $tab)
                    @php $on = ($researchCat ?? null) === (string) $key; @endphp
                    <a href="{{ route('records.index', array_filter([$sheet, 'cat' => (string) $key, 'q' => $q ?: null, 'period' => $period])) }}"
                       class="ui-btn ui-btn--sm {{ $on ? 'ui-btn--primary' : 'ui-btn--ghost' }}" @if($on) aria-current="page" @endif>
                        {{ $tab['label'] }}
                        <span class="tabular-nums text-xs font-semibold px-1.5 rounded-full"
                              style="background: {{ $on ? 'rgba(255,255,255,.22)' : 'var(--ui-surface-hover)' }}">{{ number_format($tab['count'], 0, ',', ' ') }}</span>
                    </a>
                @endforeach
            </nav>
        @endif

        {{-- ПГП: борта после ремонта — отдельные вкладки, чтобы не терялись в общем списке --}}
        @if($repairTabs)
            @php
                $rTabs = [
                    ['key' => null,       'label' => 'Все борта',                  'count' => null, 'active' => !($returnedOpen ?? false) && !($repairedOpen ?? false)],
                    ['key' => 'returned', 'label' => 'Вернулись после ремонта',    'count' => $repairTabs['returned'], 'active' => $returnedOpen ?? false],
                    ['key' => 'repaired', 'label' => 'Были в ремонте',             'count' => $repairTabs['repaired'], 'active' => $repairedOpen ?? false],
                ];
            @endphp
            <nav class="flex flex-wrap items-center gap-2" aria-label="Ремонт">
                <span class="text-sm font-medium mr-1" style="color: var(--ui-muted)">Ремонт:</span>
                @foreach($rTabs as $tab)
                    <a href="{{ route('records.index', array_filter([$sheet, $tab['key'] => $tab['key'] ? 1 : null, 'q' => $q ?: null, 'period' => $period])) }}"
                       class="ui-btn ui-btn--sm {{ $tab['active'] ? 'ui-btn--primary' : 'ui-btn--ghost' }}"
                       @if($tab['active']) aria-current="page" @endif>
                        {{ $tab['label'] }}
                        @if($tab['count'] !== null)
                            <span class="tabular-nums text-xs font-semibold px-1.5 rounded-full"
                                  style="background: {{ $tab['active'] ? 'rgba(255,255,255,.22)' : ($tab['key'] === 'returned' && $tab['count'] ? 'var(--ui-accent-soft)' : 'var(--ui-surface-hover)') }}">{{ number_format($tab['count'], 0, ',', ' ') }}</span>
                        @endif
                    </a>
                @endforeach
            </nav>
        @endif

        {{-- Технолог: вкладки — все / нужен акт / ждёт приёмки --}}
        @if($actTabs ?? null)
            @php
                $aTabs = [
                    ['key' => null,     'label' => 'Все',             'count' => $actTabs['act'] + $actTabs['accept']],
                    ['key' => 'act',    'label' => 'Нужен акт',       'count' => $actTabs['act']],
                    ['key' => 'accept', 'label' => 'Ждёт приёмки',    'count' => $actTabs['accept']],
                ];
            @endphp
            <nav class="flex flex-wrap items-center gap-2" aria-label="Проверка технолога">
                <span class="text-sm font-medium mr-1" style="color: var(--ui-muted)">Технолог:</span>
                @foreach($aTabs as $tab)
                    @php $on = ($actKind ?? null) === $tab['key']; @endphp
                    <a href="{{ route('records.index', array_filter([$sheet, 'act' => 'needed', 'kind' => $tab['key'], 'q' => $q ?: null, 'period' => $period])) }}"
                       class="ui-btn ui-btn--sm {{ $on ? 'ui-btn--primary' : 'ui-btn--ghost' }}" @if($on) aria-current="page" @endif>
                        {{ $tab['label'] }}
                        <span class="tabular-nums text-xs font-semibold px-1.5 rounded-full"
                              style="background: {{ $on ? 'rgba(255,255,255,.22)' : ($tab['count'] ? 'var(--ui-bad-soft)' : 'var(--ui-surface-hover)') }}">{{ $tab['count'] }}</span>
                    </a>
                @endforeach
            </nav>
        @endif

        </div>

        @if(($techOpen ?? false) || ($repairOpen ?? false) || ($actNeeded ?? false) || ($returnedOpen ?? false) || ($repairedOpen ?? false))
            <div class="mb-3 flex flex-wrap items-center justify-between gap-2 text-sm rounded-lg px-3 py-2" style="background: var(--ui-surface-2); color: var(--ui-text-2)">
                <span>{{ ($repairedOpen ?? false) ? 'Все борта, которые были в ремонте: «после ремонта» — уже сданы, «отправлен в сборку» — ещё нет' : (($returnedOpen ?? false) ? 'Борта вернулись на ПГП после ремонта. Откройте запись и нажмите «Повторная проверка на ПГП» — проверка запишется новой записью, связанной с ремонтом' : (($actNeeded ?? false) ? 'Ждут технолога: замена — нужен акт, ремонт на испытаниях — приёмка. Откройте исследование и отметьте «Акт оформлен» или «Принято технологом»' : (($repairOpen ?? false) ? 'Показан брак ПГП, ещё не отремонтированный' : 'Показаны необработанные рекламации ПГП'))) }}</span>
                <a href="{{ route('records.index', $sheet) }}" class="font-semibold underline" style="color: var(--ui-accent-text)">Показать все</a>
            </div>
        @endif

        {{-- Один модуль — одна строка: повторные заведения того же S/N свёрнуты (config 'group_by') --}}
        @if(($groupedHidden ?? 0) > 0)
            <div class="mb-3 flex flex-wrap items-center justify-between gap-2 text-sm rounded-lg px-3 py-2" style="background: var(--ui-surface-2); color: var(--ui-text-2)">
                <span>Показано последнее заведение каждого S/N. Прошлых заведений скрыто: {{ $groupedHidden }} — они в карточке, в «Истории заведений».</span>
                <a href="{{ route('records.index', [$sheet, 'all' => 1]) }}" class="font-semibold underline" style="color: var(--ui-accent-text)">Показать все записи</a>
            </div>
        @elseif(!empty($cfg['group_by']) && request()->boolean('all'))
            <div class="mb-3 flex flex-wrap items-center justify-between gap-2 text-sm rounded-lg px-3 py-2" style="background: var(--ui-surface-2); color: var(--ui-text-2)">
                <span>Показаны все заведения, включая повторные.</span>
                <a href="{{ route('records.index', $sheet) }}" class="font-semibold underline" style="color: var(--ui-accent-text)">По одному на S/N</a>
            </div>
        @endif

        {{-- Одна разметка: таблица, а на узком экране (< 768px) строки — карточками (public/css/responsive.css → .records-list).
             Раньше рядом рисовались отдельные карточки — каждая запись дважды. --}}
        @php
            $colLabels = [];
            foreach ($listColumns as $col) {
                $colLabels[$col] = match ($col) {
                    'worker1' => 'Исполнители', 'created_by' => 'Автор', 'health_indicator' => 'Проверка', 'fault_code' => 'Код неиспр.',
                    'prev_check' => 'Предыдущая проверка',
                    'camera_flash' => 'Прошивка камеры',
                    default => $cfg['fields'][$col]['label'] ?? $col,
                };
            }
        @endphp
        <div class="records-list ui-card overflow-hidden">
            <div class="overflow-x-auto table-scroll">
                <table class="ui-table">
                    <thead>
                        <tr>
                            @foreach($listColumns as $col)
                                <th scope="col">{{ $colLabels[$col] }}</th>
                            @endforeach
                            <th class="w-10"><span class="sr-only">Открыть</span></th>
                        </tr>
                    </thead>
                    <tbody>
                    @forelse($records as $record)
                        <tr data-href="{{ route('records.show', [$sheet, $record->id]) }}" class="group">
                            @foreach($listColumns as $col)
                                <td data-label="{{ $colLabels[$col] }}" data-col="{{ $col }}">
                                    @if($col === 'created_by')
                                        <span class="ui-table__muted">{{ $record->creator?->name ?? '—' }}</span>
                                    @elseif($col === 'worker1')
                                        <div class="break-words max-w-[22rem]" title="{{ $record->workers_list }}">{{ $record->workers_list ?: '—' }}</div>
                                    @elseif($col === 'health_indicator')
                                        @if(($record->health ?? null) === 'green')
                                            <x-status-pill value="Работает" />
                                        @elseif(($record->health ?? null) === 'yellow')
                                            <span class="inline-flex flex-wrap items-center gap-1">
                                                <x-status-pill value="Внимание" />
                                                @if($record->is_faulty ?? false)<x-status-pill value="Неисправен" />@endif
                                            </span>
                                        @else
                                            <span class="ui-table__muted">—</span>
                                        @endif
                                    @elseif($col === 'repair_status')
                                        <x-research-status :value="$record->repair_status" />
                                    @elseif($col === 'status')
                                        @include('records._pgp_status', ['mark' => $repairMarks[$record->id] ?? null])
                                    @elseif($col === 'post_number')
                                        <span class="ui-table__strong whitespace-nowrap">{{ $record->post_number ? '№' . $record->post_number : '—' }}</span>
                                    @elseif($col === 'peripheral_number')
                                        <span class="ui-table__strong whitespace-nowrap">{{ $record->peripheral_number ? 'П' . $record->peripheral_number : '—' }}</span>
                                    @elseif($col === 'is_repaired' || ($cfg['fields'][$col]['type'] ?? '') === 'checkbox' || !empty($cfg['fields'][$col]['bool']))
                                        <x-status-pill :value="$record->$col ? 'Да' : 'Нет'" />
                                    @elseif($col === 'fault_code')
                                        @if($record->fault_code)
                                            <x-fault-code :code="$record->fault_code" style="background: var(--ui-surface-hover); color: var(--ui-text)" />
                                        @else
                                            <span class="ui-table__muted">—</span>
                                        @endif
                                    @elseif($col === 'prev_check')
                                        @php $prev = $prevChecks[$record->id] ?? null; @endphp
                                        @if($prev)
                                            <a href="{{ route('records.show', [$sheet, $prev->id]) }}" class="underline whitespace-nowrap" onclick="event.stopPropagation()">№{{ $prev->id }}</a>
                                            <span class="ui-table__muted whitespace-nowrap">· {{ $prev->record_date?->format('d.m.Y') }}</span>
                                        @else
                                            <span class="ui-table__muted">—</span>
                                        @endif
                                    @elseif($col === 'camera_flash')
                                        @php $fl = $record->cameraFlash; @endphp
                                        @if($fl)
                                            <a href="{{ route('records.show', ['night_camera_assembly', $fl->id]) }}" class="underline whitespace-nowrap" onclick="event.stopPropagation()"
                                               title="{{ blank($fl->fault_code) ? 'Прошита без замечаний' : 'Неисправность: ' . $fl->fault_code }}"
                                               style="{{ blank($fl->fault_code) ? '' : 'color: var(--ui-bad)' }}">{{ $fl->record_date?->format('d.m.Y') ?? '№' . $fl->id }}</a>
                                            <span class="ui-table__muted">· {{ collect(['worker1', 'worker2', 'worker3', 'worker4', 'worker5'])->map(fn ($w) => $fl->{$w})->filter()->implode(', ') ?: '—' }}</span>
                                        @elseif(filled($record->camera_serial))
                                            <span class="ui-table__muted">нет записи</span>
                                        @else
                                            <span class="ui-table__muted">—</span>
                                        @endif
                                    @elseif($col === 'camera_serial' && $record->relationLoaded('cameraFlash') && $record->cameraFlash)
                                        <a href="{{ route('records.show', ['night_camera_assembly', $record->cameraFlash->id]) }}" class="font-mono underline decoration-dotted underline-offset-2" onclick="event.stopPropagation()" title="Открыть прошивку камеры">{{ $record->camera_serial }}</a>
                                    @elseif($col === 'record_date')
                                        <span class="ui-table__strong whitespace-nowrap tabular-nums">{{ $record->$col ? \Carbon\Carbon::parse($record->$col)->format('d.m.Y') : '—' }}</span>
                                    @else
                                        <div class="break-words" title="{{ $record->$col }}">{{ $record->$col ?: '—' }}</div>
                                    @endif
                                </td>
                            @endforeach
                            <td class="text-right" data-col="_open">
                                <a href="{{ route('records.show', [$sheet, $record->id]) }}" class="records-list__arrow inline-flex" aria-label="Открыть запись" onclick="event.stopPropagation()">
                                    <svg class="w-4 h-4 ml-auto transition-transform group-hover:translate-x-0.5" style="color: var(--ui-faint)" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5l7 7-7 7"/></svg>
                                </a>
                                @can('update', $record)
                                    <div class="records-list__actions" onclick="event.stopPropagation()">
                                        <a href="{{ route('records.show', [$sheet, $record->id]) }}" class="ui-btn ui-btn--ghost flex-1">Открыть</a>
                                        <a href="{{ route('records.edit', [$sheet, $record->id]) }}" class="ui-btn ui-btn--ghost flex-1">Изменить</a>
                                    </div>
                                @endcan
                            </td>
                        </tr>
                    @empty
                        <tr>
                            <td colspan="{{ count($listColumns) + 1 }}" class="py-16 text-center">
                                <div class="flex flex-col items-center gap-3" style="color: var(--ui-muted)">
                                    <svg class="w-12 h-12" style="color: var(--ui-faint)" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>
                                    <p class="text-sm font-medium">{{ $q ? 'По запросу ничего не найдено' : 'Записей пока нет' }}</p>
                                    <a href="{{ route('records.create', $sheet) }}" class="text-sm font-semibold" style="color: var(--ui-accent-text)">Добавить запись →</a>
                                </div>
                            </td>
                        </tr>
                    @endforelse
                    </tbody>
                </table>
            </div>
        </div>

        <div class="pt-2">{{ $records->links() }}</div>
    </div>
</x-app-layout>
