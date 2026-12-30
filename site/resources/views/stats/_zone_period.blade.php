{{--
    Период блока статистики. По умолчанию блок считает за общий период страницы (фильтр вверху);
    «изменить» — свой период только для этого блока (запоминается в сессии, как раньше),
    «Как у страницы» — снова общий.
    Параметры: $from, $to — имена полей Alpine (dateFrom2 …), $load — что вызвать после смены дат, $hint — подсказка.
--}}
<details class="st-period" :open="periodOwn({{ $from }}, {{ $to }})">
    <summary>
        <span style="color: var(--ui-muted)">Период:</span>
        <b x-text="periodText({{ $from }}, {{ $to }})"></b>
        <span class="st-period__own" x-show="periodOwn({{ $from }}, {{ $to }})" x-cloak>свой</span>
        <span class="text-xs" style="color: var(--ui-accent-text)">изменить</span>
    </summary>
    <div class="st-period__body">
        <label class="text-sm" style="color: var(--ui-text-2)">С <input type="date" x-model="{{ $from }}" @change="{{ $load }}" class="ml-1"></label>
        <label class="text-sm" style="color: var(--ui-text-2)">По <input type="date" x-model="{{ $to }}" @change="{{ $load }}" class="ml-1"></label>
        <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" x-show="periodOwn({{ $from }}, {{ $to }})" x-cloak
                @click="{{ $from }} = initialFrom; {{ $to }} = initialTo; {{ $load }}">Как у страницы</button>
        @isset($hint)<span class="text-xs" style="color: var(--ui-muted)">{{ $hint }}</span>@endisset
    </div>
</details>
