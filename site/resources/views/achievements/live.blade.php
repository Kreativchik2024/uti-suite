@php
    $pct = fn ($v) => \App\Services\Achievements::number($v, 1) . '%';
    $none = $hasNorms ? 'Пока нет данных' : 'Мастер ещё не задал нормы';
@endphp
<div class="ach-tiles">
    <div class="ui-card p-4">
        <div class="text-xs" style="color: var(--ui-muted)">Норма сегодня</div>
        <div class="ach-tile__value">{{ $normToday === null ? '—' : $pct($normToday * 100) }}</div>
        @if($normToday === null)
            <span class="ach-now__gap">{{ $none }}</span>
        @else
            <div class="ach-tile__bar"><i style="width: {{ min(100, (int) round($normToday * 100)) }}%"></i></div>
        @endif
    </div>
    @foreach(['КПД за неделю' => $kpdWeek, 'КПД за месяц' => $kpdMonth] as $label => $v)
        <div class="ui-card p-4" data-tip="Среднее выполнение нормы за день. 100% — норма выполнена. Выявленный брак КПД не снижает." tabindex="0">
            <div class="text-xs" style="color: var(--ui-muted)">{{ $label }}</div>
            <div class="ach-tile__value">{{ $v === null ? '—' : $pct($v) }}</div>
            <span class="ach-now__gap">{{ $v === null ? $none : 'выполнение нормы' }}</span>
        </div>
    @endforeach
</div>
<div class="ach-cols">
    @foreach(['Эта неделя' => $week, 'Этот месяц' => $month] as $label => $rows)
        <section class="ui-card overflow-hidden">
            <div class="dr-head"><h3 class="dr-title">{{ $label }}</h3><span class="dr-hint">ваше место сейчас, медали — после конца периода</span></div>
            @forelse($rows as $row)
                <div class="ach-now" data-tip="{{ $row['hint'] }}" tabindex="0">
                    <span class="ach-now__place">{{ $row['place'] }}</span>
                    <img src="{{ $row['art'] }}" alt="" width="44" height="44" class="ach-now__art">
                    <span>{{ $row['title'] }}@if($row['gap'])<span class="ach-now__gap">{{ $row['gap'] }}</span>@endif</span>
                    <span class="ach-now__value">{{ $row['value'] }}</span>
                </div>
            @empty
                <p class="dr-empty">Записей с вашим участием пока нет</p>
            @endforelse
        </section>
    @endforeach
</div>
