@csrf
@if(isset($record))
    @method('PUT')
@endif

@php $allowDuplicates = auth()->user()->canCreateDuplicateRecords(); @endphp
@include('records._draft')

@unless(isset($record))
    {{-- Одноразовый номер формы: повторная отправка той же формы не создаст вторую запись --}}
    <input type="hidden" name="_submit_token" value="{{ old('_submit_token', (string) \Illuminate\Support\Str::uuid()) }}"
           @if($allowDuplicates) data-renew-on-return @endif>
@endunless

@php
    $workerFields          = ['worker1','worker2','worker3','worker4','worker5'];
    $hasWorkers            = collect($workerFields)->contains(fn($f) => isset($cfg['fields'][$f]));
    $workerDefaults        = $defaults ?? [];
    $employeesList         = $employeesList ?? [];
    $lookups               = $lookups ?? [];
    $isTimeLocked          = $isTimeLocked ?? false;
    $canManageWorkers      = $canManageWorkers ?? false;
    $originalWorkers       = $originalWorkers ?? [];
    $employeesWithoutPin   = $employeesWithoutPin ?? [];

    $groupDefinitions = [
        'main' => [
            'title'    => 'Основное',
            'subtitle' => 'Дата, пост, борт и рабочее время',
            'icon'     => 'calendar',
            'fields'   => [
                'record_date', 'post_number', 'peripheral_number',
                'board_number', 'ip_address', 'fuselage_number', 'frame_serial',
                'fuselage_no', 'fuselage_serial',
                'work_start', 'work_end',
                'qty', 'flashed_with_day', 'seq', 'category',
            ],
        ],
        'equipment' => [
            'title'    => 'Оборудование',
            'subtitle' => 'Кросс 3, кронштейн, манет и другие устройства',
            'icon'     => 'chip',
            'fields'   => [
                'cross3_number', 'bracket_serial', 'manet_number',
                'serial_number', 'module_serial', 'camera_serial', 'thermal_serial', 'assembled_by', 'pc_version', 'ahrs', 'compass_version',
                'device_type', 'runs_count',
            ],
        ],
        'status' => [
            'title'    => 'Статус и дефекты',
            'subtitle' => 'Результаты проверки и обнаруженные проблемы',
            'icon'     => 'shield',
            'fields'   => [
                'status', 'camera_status', 'night_camera_status',
                'speed_sensor_status', 'suspension_status',
                'is_working', 'is_repaired', 'stand_test',
                'flight_controller_status', 'pcb_status', 'mini_pc_status', 'compass_status', 'radio_status',
                'defect', 'defect_reason', 'fault_code',
                'reported_defect', 'found_defect', 'rejected_by',
                'analysis_actions', 'result', 'actions_taken', 'work_done',
            ],
        ],
        'notes' => [
            'title'    => 'Примечания',
            'subtitle' => 'Дополнительная информация',
            'icon'     => 'note',
            'fields'   => ['notes', 'comments'],
        ],
    ];

    $comboOptions = $comboOptions ?? [];

    // Вкладка может задать собственную раскладку ('layout' в config/sheets.php)
    if (!empty($cfg['layout'])) {
        $groupDefinitions = [];
        foreach ($cfg['layout'] as $i => $def) {
            $groupDefinitions['layout_' . $i] = $def + ['subtitle' => null, 'icon' => 'dot'];
        }
    }

    // Текущее значение поля (с учётом old() после ошибки валидации)
    $currentValue = fn (string $field) => old($field, isset($record) ? $record->{$field} : ($defaults[$field] ?? null));

    $groupedFields = [];
    $usedFields    = [];

    foreach ($groupDefinitions as $key => $def) {
        $found = [];
        foreach ($def['fields'] as $fn) {
            if (isset($cfg['fields'][$fn]) && !in_array($fn, $workerFields, true)) {
                $found[]      = $fn;
                $usedFields[] = $fn;
            }
        }
        if (!empty($found)) {
            $groupedFields[$key] = array_merge($def, ['fields' => $found]);
        }
    }

    $otherFields = [];
    foreach ($cfg['fields'] as $fn => $fc) {
        if (in_array($fn, $workerFields, true)) continue;
        if (in_array($fn, $usedFields, true)) continue;
        $otherFields[] = $fn;
    }
    if (!empty($otherFields)) {
        $groupedFields['other'] = [
            'title'    => 'Дополнительно',
            'subtitle' => null,
            'icon'     => 'dot',
            'fields'   => $otherFields,
        ];
    }
@endphp

@if($isTimeLocked)
    {{-- Предупреждение, а не ошибка: тот же вид, что в карточке записи (токены warn) --}}
    <div class="ui-card mx-6 mt-6 sm:mx-8 sm:mt-8 px-4 py-3 flex items-start gap-3" role="status"
         style="box-shadow: inset 3px 0 0 var(--ui-warn), var(--ui-shadow-sm); color: var(--ui-text-2)">
        <svg class="w-5 h-5 flex-shrink-0 mt-0.5" style="color: var(--ui-warn)" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                  d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"/>
        </svg>
        <div>
            <b class="block text-sm font-semibold" style="color: var(--ui-text)">Редактирование заблокировано</b>
            <span class="text-xs">С момента создания записи прошло более 24 часов. Данные доступны только для просмотра.</span>
        </div>
    </div>
@endif

<div class="record-form-card">
    {{-- Исполнители (наверху) --}}
    @include('records._form_workers')

    {{-- Секции полей --}}
    @foreach($groupedFields as $key => $group)
        @php
            // Блок, который появляется только после заполнения поля (например, статуса)
            $showWhen   = $group['show_when_filled'] ?? null;
            $groupShown = !$showWhen || filled($currentValue($showWhen));
        @endphp
        <div class="pt-8 first:pt-0"
             @if($showWhen) data-show-when-filled="{{ $showWhen }}" @endif
             @unless($groupShown) hidden @endunless>
            <div class="flex items-start gap-3 mb-5">
                <div class="ui-icon-tile ui-icon-tile--sm">
                    @switch($group['icon'])
                        @case('calendar')
                            <svg class="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"/>
                            </svg>
                            @break
                        @case('chip')
                            <svg class="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 3v2m6-2v2M9 19v2m6-2v2M5 9H3m2 6H3m18-6h-2m2 6h-2M7 19h10a2 2 0 002-2V7a2 2 0 00-2-2H7a2 2 0 00-2 2v10a2 2 0 002 2zM9 9h6v6H9V9z"/>
                            </svg>
                            @break
                        @case('shield')
                            <svg class="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"/>
                            </svg>
                            @break
                        @case('note')
                            <svg class="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z"/>
                            </svg>
                            @break
                        @case('users')
                            <svg class="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 10a2 2 0 11-4 0 2 2 0 014 0z"/>
                            </svg>
                            @break
                        @default
                            <svg class="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/>
                            </svg>
                    @endswitch
                </div>
                <div class="flex-1">
                    <h3 class="text-base font-semibold text-gray-900 leading-tight">{{ $group['title'] }}</h3>
                    @if(!empty($group['subtitle']))
                        <p class="text-xs text-gray-500 mt-0.5">{{ $group['subtitle'] }}</p>
                    @endif
                </div>
            </div>

            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                @foreach($group['fields'] as $name)
                    {{-- Узлы по статусу (Кросс 3) — не отдельными списками, а блоком под статусом (records._status_parts) --}}
                    @if(in_array($name, $cfg['status_parts']['parts'] ?? [], true)) @continue @endif
                    @php
                        $f = $cfg['fields'][$name];
                        $value = old($name, $record->{$name} ?? ($defaults[$name] ?? ($f['default'] ?? null)));
                        // rules бывают строкой ('required|string') или массивом (когда внутри regex с «|»)
                        $ruleList = is_array($f['rules'] ?? null) ? $f['rules'] : explode('|', (string) ($f['rules'] ?? ''));
                        $isReq = in_array('required', $ruleList, true) && !in_array('nullable', $ruleList, true);

                        // Обязательность по значению другого поля: 'required_when' => ['status' => 'Не сдан']
                        // и обратное: 'required_unless' => ['status' => 'Не сдан'] — обязательно, кроме этого значения
                        $reqWhenField = $reqWhenValue = null;
                        $reqUnless = !empty($f['required_unless']);
                        $reqCond = $f['required_when'] ?? ($f['required_unless'] ?? null);
                        if (!empty($reqCond)) {
                            $reqWhenField = array_key_first($reqCond);
                            $reqWhenValue = (string) $reqCond[$reqWhenField];
                            $isReq = ((string) $currentValue($reqWhenField) === $reqWhenValue) !== $reqUnless;
                        }
                        $reqAttrs = $reqWhenField
                            ? 'data-required-when-field="'.e($reqWhenField).'" data-required-when-value="'.e($reqWhenValue).'"'
                              . ($reqUnless ? ' data-required-unless="1"' : '')
                            : '';
                        $hasLookup  = !empty($f['lookup']);
                        $lookupData = $lookups[$name] ?? null;
                        $label = $f['label'] ?? $name;
                        $type  = $f['type'] ?? 'text';

                        $baseInput = 'tap-44 block w-full rounded-lg border bg-white px-3.5 py-2.5 text-sm text-gray-900 placeholder-gray-400 shadow-sm transition-all duration-150 '
                                   . 'focus:outline-none focus:ring-4 focus:ring-blue-500/15 focus:border-blue-500 '
                                   . 'border-gray-200 hover:border-gray-300';

                        if ($isTimeLocked) {
                            $baseInput = 'tap-44 block w-full rounded-lg border bg-gray-50 px-3.5 py-2.5 text-sm text-gray-500 cursor-not-allowed border-gray-200';
                        }
                    @endphp

                    <div class="{{ $isTimeLocked ? 'opacity-80' : '' }} {{ $type === 'textarea' && !empty($cfg['layout']) ? 'md:col-span-2' : '' }}"
                         data-field="{{ $name }}" @if(!empty($f['for'])) data-for="{{ $f['for'] }}" @endif {!! $reqAttrs !!}>
                        <label class="flex items-center gap-1.5 text-sm font-medium text-gray-700 mb-1.5">
                            {{ $label }}
                            @if(!$isTimeLocked && ($isReq || $reqWhenField))
                                <span data-required-badge class="ui-req" title="Обязательное поле"
                                      @unless($isReq) hidden @endunless>*<span class="sr-only"> обязательно</span></span>
                            @endif
                        </label>

                        @php
                            // Заготовка (Админ → Заготовки полей): в пустом поле уже стоит начало текста, дальше — свободный ввод
                            if (!empty($f['prefill']) && ($value === null || $value === '') && !$isTimeLocked) $value = $f['prefill'];
                        @endphp
                        @include('records._field_input')

                        @if($sheet === 'pgp' && $name === 'board_number' && !$isTimeLocked && !$allowDuplicates)
                            <div class="mt-1.5" data-board-number-duplicate data-url="{{ route('records.boardNumberDuplicate', $sheet) }}" @isset($record) data-except="{{ $record->id }}" @endisset aria-live="polite"></div>
                        @endif

                        @if(!empty($f['seen']) && !$isTimeLocked)
                            {{-- «Уже был на проверке» — по номеру в этой же вкладке (record-form.js) --}}
                            <div class="mt-1.5" data-seen="{{ $name }}" data-url="{{ route('records.seen', $sheet) }}" @isset($record) data-except="{{ $record->id }}" @endisset aria-live="polite"></div>
                        @endif
                        @if(!empty($cfg['fault_sets'][$name]) && !$isTimeLocked)
                            <p class="mt-1.5 text-xs" style="color: var(--ui-bad)" data-fault-sets="{{ $name }}" data-value="{{ $cfg['fault_sets'][$name] }}" role="status" hidden>
                                Внимание: указан код неисправности — «{{ $label }}: {{ $cfg['fault_sets'][$name] }}».
                            </p>
                        @endif

                        @if(!empty($f['hint']))
                            <p class="mt-1 text-xs text-gray-500">{{ $f['hint'] }}</p>
                        @endif

                        @error($name)
                            <p class="mt-1.5 text-xs text-red-600 flex items-center gap-1">
                                <svg class="w-3.5 h-3.5 flex-shrink-0" fill="currentColor" viewBox="0 0 20 20">
                                    <path fill-rule="evenodd" d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7 4a1 1 0 11-2 0 1 1 0 012 0zm-1-9a1 1 0 00-1 1v4a1 1 0 102 0V6a1 1 0 00-1-1z" clip-rule="evenodd"/>
                                </svg>
                                {{ $message }}
                            </p>
                        @enderror
                    </div>
                    @if(($cfg['status_parts']['field'] ?? null) === $name)
                        @include('records._status_parts', ['sp' => $cfg['status_parts'], 'statusValue' => $value])
                    @endif
                @endforeach
            </div>
        </div>
    @endforeach

    {{-- Правка повторной проверки после ремонта — откуда она --}}
    @if($sheet === 'pgp' && isset($record) && $record->isRecheck())
        <div class="mt-6 rounded-lg px-4 py-3 text-sm" style="background: var(--ui-accent-soft); color: var(--ui-accent-text)">
            <b>Повторная проверка после ремонта</b> (исследование №{{ $record->after_research_id }}).
        </div>
    @endif

    {{-- ПГП: что известно об этом борте — по введённым номерам моторамы, фюзеляжа, Кросс 3 и кронштейна (журнал по этапам) --}}
    @if($sheet === 'pgp')
        <div class="mt-6" data-board-journal data-url="{{ route('records.boardJournal', $sheet) }}" @isset($record) data-except="{{ $record->id }}" @endisset aria-live="polite"></div>
    @endif

    {{-- Исследования: подкатегория по полю «Категория» — борт (вкладка ПГП) или любой другой модуль.
         Поля борта ('for' => 'board') и модуля ('for' => 'module') показываются только для своей; заполненные не прячем --}}
    @if($sheet === 'research')
        <script>
        (function () {
            var board = @json(mb_strtolower((string) config('sheets.map.pgp.title')));
            document.addEventListener('DOMContentLoaded', function () {
                var input = document.querySelector('[name="category"]');
                if (!input) return;
                function apply() {
                    var v = String(input.value || '').trim().toLowerCase();
                    var kind = v === '' ? null : (v === board ? 'board' : 'module');
                    document.querySelectorAll('[data-for]').forEach(function (el) {
                        var field = el.querySelector('input:not([type=hidden]), textarea, select');
                        var filled = field && String(field.value || '').trim() !== '';
                        el.hidden = kind !== null && el.dataset.for !== kind && !filled;
                    });
                }
                input.addEventListener('input', apply);
                input.addEventListener('change', apply);
                apply();
            });
        })();
        </script>
    @endif

    {{-- Панель кнопок (на мобильных — в столбик, кнопки на всю ширину) --}}
    <div class="form-actions mt-8 pt-6 border-t border-gray-200">
        <a href="{{ route('records.index', $sheet) }}"
           class="tap-44 inline-flex items-center gap-1.5 px-4 py-2.5 text-gray-700 bg-white border border-gray-300 hover:bg-gray-50 rounded-lg font-medium text-sm transition">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 19l-7-7 7-7"/>
            </svg>
            Назад
        </a>
        @if(!$isTimeLocked)
            <div class="form-actions__group">
                <button type="submit"
                        class="tap-44 inline-flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-700 text-white font-semibold px-6 py-2.5 rounded-lg shadow transition">
                    <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"/>
                    </svg>
                    {{ isset($record) ? 'Сохранить изменения' : 'Создать запись' }}
                </button>
                @unless(isset($record))
                    {{-- Вторичное действие (в разметке после главной: Enter в поле отправляет главной кнопкой): сохранить и сразу открыть новую форму с теми же исполнителями, постом и датой --}}
                    <button type="submit" name="_after" value="new"
                            class="tap-44 inline-flex items-center justify-center gap-2 px-4 py-2.5 text-gray-700 bg-white border border-gray-300 hover:bg-gray-50 rounded-lg font-medium text-sm transition"
                            title="Исполнители, пост и дата перейдут в новую форму">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4v16m8-8H4"/></svg>
                        Сохранить и добавить ещё
                    </button>
                    @if($allowDuplicates)
                        <button type="submit" name="_after" value="repeat" class="ui-btn ui-btn--ghost"
                                title="Сохранить одну запись и открыть новую форму с теми же данными">
                            Сохранить и заполнить копию
                        </button>
                    @endif
                @endunless
            </div>
        @endif
    </div>
</div>

{{-- Скрипты --}}
<script src="{{ asset('js/record-form.js') }}?v={{ filemtime(public_path('js/record-form.js')) }}"></script>
@if(isset($cfg['fields']['board_number']))
<script>
(function () {
    // Номер борта — к общему виду при выходе из поля; то же правило, что на сервере (App\Support\BoardNumber)
    var toLatin = @json(\App\Support\BoardNumber::toLatin());
    var typeInput;
    function normalize(value) {
        var plain = String(value || '').replace(/\s+/g, ' ').trim();
        var v = plain.replace(/ /g, '').toUpperCase()
            .replace(/./g, function (c) { return toLatin[c] || c; })
            .replace(/[‐-―−_.\/-]+/g, '');
        var m = v.match(/^(S\d+Z\d+)(.*)$/);
        if (!m) return plain;
        var rest = m[2], letters = '', parts;
        ['YMH', 'MH', 'COH'].some(function (marker) {
            if (rest.indexOf(marker) !== 0) return false;
            letters = marker;
            rest = rest.slice(marker.length);
            return true;
        });
        if (!letters && rest.indexOf('MANET') !== 0 && (parts = rest.match(/^([A-Z]+)(.*)$/))) {
            letters = parts[1];
            rest = parts[2];
        }
        var suffix = '';
        if ((parts = rest.match(/^(\d{2}[A-Z])(.*)$/))) {
            suffix = parts[1];
            rest = parts[2];
        } else if ((parts = rest.match(/^0(\d{2}T)(.*)$/))) {
            suffix = parts[1];
            rest = parts[2];
        } else if (rest === '02' || rest === 'T') {
            suffix = '02T';
            rest = '';
        }
        var tail = rest.match(/\d+|\p{L}+/gu) || [];
        var type = typeInput ? typeInput.value : '';
        if (!type) {
            if (letters === 'YMH') type = 'УМН';
            else if (letters === 'COH' || tail.indexOf('COH') !== -1) type = 'СОН';
            else if (letters === 'MH') type = 'МН';
            else if (!letters && tail.length === 1 && tail[0] === 'MANET') type = 'МН';
        }
        if (type === 'СОН') {
            letters = 'MH';
            suffix = '02T';
            tail = tail.filter(function (part) { return part !== 'COH' && part !== 'СОН'; });
            tail.push('СОН');
        } else if ((type === 'МН' || type === 'УМН') && /^(?:Y?MH|COH)?$/.test(letters)) {
            letters = type === 'УМН' ? 'УMH' : 'MH';
            suffix = suffix || '02T';
        }
        var head = m[1] + (letters ? '-' + letters : '') + (suffix ? '-' + suffix : '');
        return [head].concat(tail).join('-');
    }
    document.addEventListener('DOMContentLoaded', function () {
        var input = document.querySelector('[name="board_number"]');
        if (!input || input.disabled || input.readOnly) return;
        typeInput = document.querySelector('[name="board_type"]');
        function apply() {
            var n = normalize(input.value);
            if (n !== input.value) {
                input.value = n;
                input.dispatchEvent(new Event('input'));   // пересчитать «Тип борта» и др.
            }
        }
        input.addEventListener('blur', apply);
        if (typeInput) typeInput.addEventListener('change', apply);
    });
})();
</script>
@endif
@php
    // Поля с автоопределением (например, «Тип борта» по номеру борта): правила — в config/sheets.php → 'autodetect'
    $autodetect = [];
    foreach ($cfg['fields'] as $adName => $adField) {
        $ad = $adField['autodetect'] ?? null;
        if (!$ad || empty($ad['using']) || !method_exists($ad['using'], 'patterns')) continue;
        $autodetect[] = [
            'field'      => $adName,
            'from'       => $ad['from'],
            'patterns'   => $ad['using']::patterns(),
            'homoglyphs' => method_exists($ad['using'], 'homoglyphs') ? $ad['using']::homoglyphs() : [],
        ];
    }
@endphp
@if($autodetect)
<script>
(function () {
    // Пока поле не выбрано вручную — подставляем значение по другому полю (тип борта по номеру)
    var rules = @json($autodetect);
    document.addEventListener('DOMContentLoaded', function () {
        rules.forEach(function (rule) {
            var target = document.querySelector('[name="' + rule.field + '"]');
            var source = document.querySelector('[name="' + rule.from + '"]');
            if (!target || !source || target.disabled) return;
            var auto = !target.value;               // пользователь сам выбрал — не трогаем
            target.addEventListener('change', function () { auto = !target.value; });
            var detect = function () {
                if (!auto) return;
                var v = String(source.value || '').toUpperCase().replace(/./g, function (c) { return rule.homoglyphs[c] || c; });
                var found = '';
                for (var i = 0; i < rule.patterns.length; i++) {
                    if (v.indexOf(rule.patterns[i][0]) !== -1) { found = rule.patterns[i][1]; break; }
                }
                if (target.value !== found) {
                    target.value = found;
                    target.dispatchEvent(new Event('change'));
                    auto = true;
                }
            };
            source.addEventListener('input', detect);
            source.addEventListener('change', detect);
        });
    });
})();
</script>
@endif
