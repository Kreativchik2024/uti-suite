{{-- Поле ввода записи по типу из config/sheets.php (ip_suffix, checkbox, combo, lookup, textarea, select, date, time, number, текст).
     Подключается из records._form внутри цикла полей: $name, $f, $type, $value, $isReq, $isTimeLocked, $baseInput и др. — из него. --}}
                        @if($type === 'ip_suffix')
                            @php
                                // Маска IP: фиксированный префикс + последний октет
                                $ipPrefix = $f['prefix'] ?? '';
                                $ipFull   = trim((string) $value);
                                $ipSuffix = str_starts_with($ipFull, $ipPrefix) ? substr($ipFull, strlen($ipPrefix)) : '';
                                $ipOther  = $ipFull !== '' && $ipSuffix === '' && !ctype_digit($ipFull) ? $ipFull : null;
                                if ($ipSuffix === '' && ctype_digit($ipFull)) $ipSuffix = $ipFull;
                            @endphp
                            <div class="ip-mask flex items-stretch rounded-lg shadow-sm @error($name) ip-mask--error @enderror">
                                <span class="ip-mask__prefix inline-flex items-center px-3.5 rounded-l-lg border border-r-0 border-gray-200 bg-gray-50 text-sm font-mono text-gray-500 select-none">{{ $ipPrefix }}</span>
                                <input type="text" name="{{ $name }}" value="{{ $ipSuffix }}"
                                       inputmode="numeric" maxlength="3" autocomplete="off"
                                       pattern="25[0-4]|2[0-4][0-9]|1[0-9][0-9]|[1-9][0-9]?"
                                       title="Число от 1 до 254"
                                       data-ip-suffix
                                       @if($isReq) required @endif @if($isTimeLocked) disabled @endif
                                       placeholder="1–254"
                                       class="{{ $baseInput }} !rounded-l-none font-mono @error($name) !border-red-400 !ring-red-500/15 @enderror" @error($name) aria-invalid="true" @enderror>
                            </div>
                            @if($ipOther)
                                <p class="mt-1 text-xs text-amber-700">Прежнее значение: <span class="font-mono">{{ $ipOther }}</span> — введите новое число</p>
                            @endif

                        @elseif($type === 'checkbox')
                            {{-- Галочка: скрытый «0» уходит, если галочку не поставили --}}
                            <input type="hidden" name="{{ $name }}" value="0" @if($isTimeLocked) disabled @endif>
                            <label class="tap-44 flex items-center gap-3 rounded-lg border border-gray-200 bg-white px-3.5 py-2.5 shadow-sm transition hover:border-gray-300 {{ $isTimeLocked ? 'cursor-not-allowed bg-gray-50' : 'cursor-pointer' }}">
                                <input type="checkbox" name="{{ $name }}" value="1"
                                       @checked(filter_var($value, FILTER_VALIDATE_BOOLEAN)) @if($isTimeLocked) disabled @endif
                                       class="h-5 w-5 flex-shrink-0 rounded border-gray-300 text-blue-600 focus:ring-blue-500/30">
                                <span class="text-sm text-gray-900">Да</span>
                            </label>

                        @elseif($type === 'combo' && $name === 'fault_code')
                            @include('records._fault_code', ['value' => $value, 'options' => $comboOptions[$name] ?? [], 'isReq' => $isReq, 'baseInput' => $baseInput])

                        @elseif($type === 'combo')
                            <input type="text" name="{{ $name }}" value="{{ $value }}"
                                   list="combo-{{ $name }}" autocomplete="off"
                                   @if(!empty($f['prefill'])) data-prefill="{{ $f['prefill'] }}" @endif
                                   @if($isReq) required @endif @if($isTimeLocked) disabled @endif
                                   placeholder="{{ $f['placeholder'] ?? '' }}"
                                   class="{{ $baseInput }} @error($name) !border-red-400 !ring-red-500/15 @enderror" @error($name) aria-invalid="true" @enderror>
                            <datalist id="combo-{{ $name }}">
                                @foreach($comboOptions[$name] ?? [] as $opt => $optLabel)
                                    <option value="{{ $opt }}">{{ $optLabel }}</option>
                                @endforeach
                            </datalist>

                        @elseif($hasLookup)
                            {{-- Подсказка у поля: кто прошил / проверил / собрал модуль с этим номером (ПГП — модуль связи, Кросс 3, кронштейн).
                                 Снимок (кто, когда, исправно ли) сохраняется при записи — RecordController::applyLookupSnapshots. --}}
                            <div class="lookup-result mb-1.5">
                                @if($lookupData)
                                    @php
                                        $isGreen = ($lookupData['health'] ?? 'green') === 'green';
                                        $cls = $isGreen
                                            ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                                            : 'bg-red-50 border-red-200 text-red-800';
                                        $icon = $isGreen ? '✓' : '✗';
                                    @endphp
                                    <div class="inline-flex flex-wrap items-center gap-2 px-2.5 py-1 rounded-md border {{ $cls }} text-xs font-medium">
                                        <span class="font-bold">{{ $icon }}</span>
                                        @if(!empty($lookupData['caption']))<span class="opacity-70">{{ $lookupData['caption'] }}:</span>@endif
                                        <span>{{ $lookupData['workers'] ?? $lookupData['worker1'] ?? '—' }}</span>
                                        <span class="opacity-50">·</span>
                                        <span>{{ $lookupData['record_date'] ?? '—' }}</span>
                                        <span class="opacity-50">·</span>
                                        <span>{{ $lookupData['status_text'] ?? '' }}</span>
                                        @if(!empty($lookupData['url']))
                                            <a href="{{ $lookupData['url'] }}" target="_blank" class="underline font-semibold">открыть запись ↗</a>
                                        @endif
                                    </div>
                                    @foreach($lookupData['details'] ?? [] as $d)
                                        <div class="mt-1 text-xs" style="color: var(--ui-text-2)"><span class="opacity-70">{{ $d['label'] }}:</span> {{ $d['value'] }}</div>
                                    @endforeach
                                @endif
                            </div>

                            <input type="text" name="{{ $name }}"
                                   value="{{ $value }}"
                                   @if($isReq) required @endif
                                   @if($isTimeLocked) disabled @endif
                                   data-lookup-field="{{ $name }}"
                                   data-lookup-url="{{ route('records.lookup', $sheet) }}"
                                   @if(!empty($f['prefill'])) data-prefill="{{ $f['prefill'] }}" @endif
                                   placeholder="Введите {{ mb_strtolower($label) }}…"
                                   class="lookup-input {{ $baseInput }} @error($name) !border-red-400 !ring-red-500/15 @enderror" @error($name) aria-invalid="true" @enderror>

                        @elseif($type === 'textarea')
                            <textarea name="{{ $name }}" rows="3"
                                      @if($isReq) required @endif @if($isTimeLocked) disabled @endif
                                      placeholder="{{ $f['placeholder'] ?? '' }}"
                                      class="{{ $baseInput }} resize-none @error($name) !border-red-400 !ring-red-500/15 @enderror" @error($name) aria-invalid="true" @enderror>{{ $value }}</textarea>

                        @elseif($type === 'select')
                            @php if (is_bool($value)) $value = (int) $value; // поле «Да/Нет» хранится как true/false @endphp
                            <select name="{{ $name }}" @if($isReq) required @endif @if($isTimeLocked) disabled @endif
                                    class="{{ $baseInput }} @error($name) !border-red-400 !ring-red-500/15 @enderror" @error($name) aria-invalid="true" @enderror>
                                <option value="">— выберите —</option>
                                @foreach(($f['options'] ?? []) as $optKey => $optVal)
                                    @php
                                        // у поля «Да/Нет» ('bool'=>true) ключи 1/0 — PHP делает их числами, поэтому отдельно
                                        $optValue = (is_string($optKey) || !empty($f['bool'])) ? $optKey : $optVal;
                                        $optLabel = is_string($optKey) ? $optVal : $optVal;
                                    @endphp
                                    <option value="{{ $optValue }}" @selected((string)$value === (string)$optValue)>{{ $optLabel }}</option>
                                @endforeach
                            </select>

                        @elseif($type === 'date')
                            <input type="date" name="{{ $name }}"
                                   value="{{ $value ? \Carbon\Carbon::parse($value)->format('Y-m-d') : \Illuminate\Support\Carbon::now()->format('Y-m-d') }}"
                                   @if($isReq) required @endif @if($isTimeLocked) disabled @endif
                                   class="{{ $baseInput }} @error($name) !border-red-400 !ring-red-500/15 @enderror" @error($name) aria-invalid="true" @enderror>

                        @elseif($type === 'time')
                            @php
                                // 'default_now': пустое поле получает время открытия формы (время сервера)
                                if (!$value && !empty($f['default_now']) && !$isTimeLocked) {
                                    $value = now()->format('H:i');
                                }
                            @endphp
                            <input type="time" name="{{ $name }}"
                                   value="{{ $value ? \Carbon\Carbon::parse($value)->format('H:i') : '' }}"
                                   @if($isReq) required @endif @if($isTimeLocked) disabled @endif
                                   class="{{ $baseInput }} @error($name) !border-red-400 !ring-red-500/15 @enderror" @error($name) aria-invalid="true" @enderror>

                        @elseif($type === 'number')
                            @php
                                // Границы из правил ('min:1|max:30'): пост и количество — не ноль и не минус
                                preg_match('/(?:^|\|)min:(\d+)/', $f['rules'] ?? '', $mMin);
                                preg_match('/(?:^|\|)max:(\d+)/', $f['rules'] ?? '', $mMax);
                                $numMin = $mMin[1] ?? 0;
                                $numMax = $mMax[1] ?? null;
                            @endphp
                            <input type="number" name="{{ $name }}" value="{{ $value }}" inputmode="numeric" step="1"
                                   min="{{ $numMin }}" @if($numMax !== null) max="{{ $numMax }}" @endif
                                   onkeydown="if (['-', '+', 'e', 'E', '.', ','].includes(event.key)) event.preventDefault()"
                                   oninput="if (this.value !== '' && +this.value < {{ $numMin }}) this.value = {{ $numMin }}@if($numMax !== null); if (+this.value > {{ $numMax }}) this.value = {{ $numMax }}@endif"
                                   @if($isReq) required @endif @if($isTimeLocked) disabled @endif
                                   class="{{ $baseInput }} @error($name) !border-red-400 !ring-red-500/15 @enderror" @error($name) aria-invalid="true" @enderror>

                        @else
                            <input type="text" name="{{ $name }}" value="{{ $value }}"
                                   @if($isReq) required @endif @if($isTimeLocked) disabled @endif
                                   placeholder="{{ $f['placeholder'] ?? '' }}"
                                   @if(!empty($f['prefill'])) data-prefill="{{ $f['prefill'] }}" @endif
                                   {{-- без autocomplete="off": браузер подсказывает ранее введённые значения поля (как было до масок) --}}
                                   class="{{ $baseInput }} @error($name) !border-red-400 !ring-red-500/15 @enderror" @error($name) aria-invalid="true" @enderror>
                        @endif
