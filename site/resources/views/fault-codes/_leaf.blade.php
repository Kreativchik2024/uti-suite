<li class="fc-code {{ $c->is_active ? '' : 'is-off' }}" data-id="{{ $c->id }}" data-section="{{ $c->section_id }}"
    data-url="{{ route('fault-codes.update', $c) }}" data-action="{{ route('fault-codes.merge', $c) }}">
    <button type="button" class="ft-grip" title="Перетащить в раздел или нажать для выбора" aria-label="Перенести {{ $c->code }}">
        <svg width="16" height="22" viewBox="0 0 16 22" fill="currentColor" aria-hidden="true">
            @foreach([5,11,17] as $y)
                <circle cx="5" cy="{{ $y }}" r="1.7"/><circle cx="11" cy="{{ $y }}" r="1.7"/>
            @endforeach
        </svg>
    </button>
    <input type="checkbox" aria-label="Выбрать {{ $c->code }}" value="{{ $c->id }}">
    <button type="button" class="ft-open" title="Изменить код">
        <span class="fc-code__code">{{ $c->code }}</span>
        <span class="fc-code__desc">
            <span class="ft-description">{{ $c->description }}</span>
            @if($c->needs_review)<span class="ui-badge-warn">На проверке {{ $c->creator?->name }}</span>@endif
            @if(! $c->is_active)<span class="fc-code__off">отключён</span>@endif
            @if($c->hint)<span class="fc-code__hint">{{ $c->hint }}</span>@endif
            @if($c->section_id)<small>{{ $sections->firstWhere('id', $c->section_id)?->name }}</small>@endif
        </span>
    </button>
    @if($c->needs_review)
        <form method="POST" action="{{ route('fault-codes.approve', $c) }}">@csrf @method('PATCH')
            <button class="ui-btn ui-btn--ghost ui-btn--sm">Проверено</button>
        </form>
    @endif
    <div class="flex items-center gap-1" style="margin-left:auto">
        <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" data-merge="{{ $c->id }}">Объединить</button>
        <form id="ft-delete-{{ $c->id }}" method="POST" action="{{ route('fault-codes.destroy', $c) }}"
              data-confirm-title="Удалить код из справочника?" data-confirm="В сохранённых записях код останется."
              data-confirm-object="{{ $c->code }}{{ $c->description ? ' · '.$c->description : '' }}" data-confirm-ok="Удалить код">
            @csrf @method('DELETE')
            <button type="submit" class="ui-btn ui-btn--ghost ui-btn--sm" style="color: var(--ui-bad)">Удалить код</button>
        </form>
    </div>
</li>
