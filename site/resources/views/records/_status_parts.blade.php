{{--
    Узлы по статусу проверки ('status_parts' в config/sheets.php, Кросс 3):
      - статус «Исправен» — все узлы «Работает», выбирать нечего;
      - «Неисправен» — галочками отмечают, что не работает (без галочки — «Работает»).
    Значения уходят скрытыми полями узлов; сервер при «Исправен» тоже ставит всем «Работает» (Cross3Record::booted).
    Черновик формы восстанавливает скрытые поля событием change — по нему отмечаются галочки.
--}}
@php
    $partsInit = [];
    foreach ($sp['parts'] as $p) $partsInit[$p] = (string) old($p, $record->{$p} ?? '');
@endphp
<div class="md:col-span-2 {{ $isTimeLocked ? 'opacity-80' : '' }}" data-status-parts
     x-data="{
        status: @js((string) $statusValue),
        init0: @js($partsInit),
        bad: @js(array_map(fn ($v) => $v === $sp['fail'], $partsInit)),
        val(k) { return this.status === @js($sp['good']) || this.status === @js($sp['bad']) ? (this.bad[k] ? @js($sp['fail']) : @js($sp['ok'])) : this.init0[k]; },
     }"
     x-init="const s = $el.closest('form')?.querySelector('[name={{ $sp['field'] }}]');
             if (s) s.addEventListener('change', () => {
                 status = s.value;
                 if (status === @js($sp['good'])) Object.keys(bad).forEach(k => bad[k] = false);
             });">
    @foreach($sp['parts'] as $p)
        <input type="hidden" name="{{ $p }}" :value="val(@js($p))" value="{{ $partsInit[$p] }}"
               @change="bad[@js($p)] = $event.target.value === @js($sp['fail'])" @if($isTimeLocked) disabled @endif>
    @endforeach

    <div x-show="status === @js($sp['good'])" x-cloak class="rounded-lg px-3.5 py-2.5 text-sm"
         style="background: var(--ui-good-soft, #f0fdf4); color: var(--ui-good, #16a34a)">
        Все узлы — «{{ $sp['ok'] }}»:
        {{ implode(', ', array_map(fn ($p) => $cfg['fields'][$p]['label'] ?? $p, $sp['parts'])) }}.
    </div>

    <fieldset x-show="status === @js($sp['bad'])" x-cloak>
        <legend class="text-sm font-medium text-gray-700 mb-1.5">Что не работает</legend>
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
            @foreach($sp['parts'] as $p)
                <label class="tap-44 flex items-center gap-3 rounded-lg border px-3.5 py-2.5 shadow-sm transition {{ $isTimeLocked ? 'cursor-not-allowed bg-gray-50' : 'cursor-pointer bg-white hover:border-gray-300' }}"
                       :class="bad[@js($p)] ? 'border-red-300' : 'border-gray-200'">
                    <input type="checkbox" x-model="bad[@js($p)]" @if($isTimeLocked) disabled @endif
                           class="h-5 w-5 flex-shrink-0 rounded border-gray-300 text-red-600 focus:ring-red-500/30">
                    <span class="text-sm text-gray-900">{{ $cfg['fields'][$p]['label'] ?? $p }}</span>
                </label>
            @endforeach
        </div>
        <p class="mt-1 text-xs text-gray-500">Без галочки — «{{ $sp['ok'] }}».</p>
    </fieldset>
</div>
