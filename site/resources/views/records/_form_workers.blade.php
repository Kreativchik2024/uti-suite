{{-- Исполнители записи (наверху формы) с проверкой ПИН. Подключается из records._form, переменные — из него. --}}
    @if($hasWorkers)
        <div class="mb-8">
            <div class="flex items-start gap-3 mb-4">
                <div class="ui-icon-tile ui-icon-tile--sm">
                    <svg class="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 10a2 2 0 11-4 0 2 2 0 014 0z"/>
                    </svg>
                </div>
                <div class="flex-1">
                    <h3 class="text-base font-semibold text-gray-900 leading-tight">Исполнители</h3>
                    <p class="text-xs text-gray-500 mt-0.5">
                        @if($canManageWorkers)
                            До 5 сотрудников. Без повторов.
                        @else
                            Себя — без ПИН. Другого — с его личным ПИН (действует 12 часов или до выхода из системы).
                        @endif
                    </p>
                    @if(!empty($keptFields))
                        <p class="form-kept-note" data-kept-fields>Исполнители, пост и дата — как в прошлой записи («Сохранить и добавить ещё»).</p>
                    @endif
                </div>
            </div>

            <div class="rounded-xl border border-gray-200 bg-gray-50/50 p-4 {{ $isTimeLocked ? 'opacity-75' : '' }}">
                <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
                    @foreach($workerFields as $name)
                        @if(isset($cfg['fields'][$name]))
                            @php
                                $f     = $cfg['fields'][$name];
                                $value = old($name, $record->$name ?? ($workerDefaults[$name] ?? ''));
                                $isReq = !empty($f['required_mark']);
                            @endphp
                            <div class="worker-cell">
                                <label class="block text-xs font-medium text-gray-700 mb-1">
                                    {{ $f['label'] }}@if($isReq && !$isTimeLocked)<span class="text-red-600">*</span>@endif
                                </label>

                                {{-- data-combobox: поверх списка — поле с поиском по фамилии (public/js/workflow.js); без JS — обычный список --}}
                                <select name="{{ $name }}"
                                        data-worker-field="{{ $name }}" data-combobox
                                        aria-label="{{ $f['label'] }}"
                                        data-original="{{ $originalWorkers[$name] ?? '' }}"
                                        @if($isReq) required @endif
                                        @if($isTimeLocked) disabled @endif
                                        class="tap-44 block w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm shadow-sm transition focus:outline-none focus:ring-4 focus:ring-blue-500/15 focus:border-blue-500 hover:border-gray-300">
                                    <option value="">— выберите —</option>
                                    {{-- Одной строкой без отступов: 5 списков по ~300 сотрудников раньше весили ~380 КБ из-за пробелов --}}
                                    @php $noPinSet ??= array_flip($employeesWithoutPin); @endphp
                                    @foreach($employeesList as $emp)<option value="{{ $emp }}"@selected($value === $emp)@disabled(isset($noPinSet[$emp]))>{{ $emp }}{{ isset($noPinSet[$emp]) ? ' (нет ПИН)' : '' }}</option>@endforeach
                                </select>

                                <div class="worker-pin-badge mt-1.5"></div>

                                @error($name)
                                    <p class="mt-1 text-xs text-red-600">{{ $message }}</p>
                                @enderror
                            </div>
                        @endif
                    @endforeach
                </div>
            </div>
        </div>
    @endif
