{{-- Карточка достижения. $a — App\Models\Achievement; own — владелец: галочка «Показывать всем» и отметка «новое». --}}
@props(['a', 'own' => false])
@php
    $look = $a->look();
    $times = $a->times ?? 1;
    $fresh = $own && ($a->fresh_count ?? ($a->seen_at ? 0 : 1)) > 0;
    $sub = $a->period === 'day'
        ? ($times > 1 ? 'получено: ' . $times . ', последнее — ' . $a->periodLabel() : $a->periodLabel())
        : implode(' · ', array_filter([$a->levelLabel(), $a->valueLabel(), $a->periodLabel()]));
@endphp
<article class="ach {{ $a->ended_on ? 'ach--lost' : '' }}" data-tip="{{ $a->explain() }}" tabindex="0">
    <span class="ach__medal ach__medal--{{ $look }}" aria-hidden="true">
        <img src="{{ $a->art() }}" alt="" width="68" height="68" loading="lazy" decoding="async">
        @if($look !== 'star')<b>{{ $look === 'mult' ? '×' . $a->level : $a->level }}</b>@endif
    </span>
    <div class="ach__text">
        <div class="ach__title">{{ $a->title() }}{{ $look === 'mult' ? ' ×' . $a->level : '' }}
            @if($fresh)<span class="ach__new">{{ $a->ended_on ? 'перешла другому' : 'новое' }}</span>@endif</div>
        <div class="ach__sub">{{ $sub }}</div>
        @if($own && ! $a->ended_on)
            <form method="POST" action="{{ route('achievements.toggle', $a) }}" class="ach__switch">
                @csrf @method('PATCH')
                <input type="hidden" name="public" value="0">
                <label><input type="checkbox" name="public" value="1" @checked($a->is_public) onchange="this.form.submit()"> Показывать всем</label>
            </form>
        @endif
    </div>
</article>
