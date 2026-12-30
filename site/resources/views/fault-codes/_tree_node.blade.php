{{-- Ступенька дерева кодов: уровень, под ним — вложенные уровни и его коды. $g, $kids, $treeCodes, $tree, $sheets --}}
@php
    $children = $kids[$g->id] ?? collect();
    $own = $treeCodes[$g->id] ?? collect();
    $total = collect($g->selfAndDescendantIds($tree))->sum(fn ($id) => count($treeCodes[$id] ?? []));
    $hasBody = $children->isNotEmpty() || $own->isNotEmpty();
@endphp
<div class="fc-node" data-node="{{ $g->id }}" data-next="{{ route('fault-codes.groups.next', $g) }}" data-label="{{ $g->prefix }} {{ $g->label() }}" x-data="{ edit: false }">
    <div class="fc-node__row {{ $g->parent_id ? '' : 'is-top' }}">
        <button type="button" class="fc-node__toggle" aria-expanded="{{ $hasBody && ($focus ? in_array($g->id, $focus['open'], true) : !$g->parent_id) ? 'true' : 'false' }}"
                aria-label="Раскрыть «{{ $g->name }}»" @if(! $hasBody) disabled @endif>
            <svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path d="M7 5l6 5-6 5z"/></svg>
        </button>
        <button type="button" class="fc-node__name" @if(! $hasBody) disabled @endif>
            <span class="ui-fc-code">{{ $g->prefix }}</span>
            <span>{{ $g->numberedName() }}</span>
        </button>
        <span class="fc-node__meta">
            <span title="Уровень">Р{{ $g->depth() }}</span>
            @if($total)<span>· {{ $total }} код.</span>@endif
            @if($g->sheets) <span>· вкладки: {{ collect($g->sheets)->map(fn ($s) => $sheets[$s] ?? $s)->implode(', ') }}</span>
            @elseif(! $g->parent_id && ! $g->effectiveSheets()) <span style="color:#b45309">· не привязан к вкладкам — коды не выпадают</span>
            @endif
        </span>
        <span class="fc-node__actions">
            <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" data-add="{{ $g->id }}">+ Код</button>
            <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" @click="adding = true; $nextTick(() => { const f = document.getElementById('ft-new-group'); f.elements.parent_id.value = '{{ $g->id }}'; f.elements.name.focus() })">+ Раздел</button>
            <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" @click="edit = !edit">Изменить</button>
            <form method="POST" action="{{ route('fault-codes.groups.destroy', $g) }}" data-confirm="Удалить? Коды станут общими, разделы внутри подгруппы удалятся." data-confirm-object="{{ $g->name }}">
                @csrf @method('DELETE')
                <button class="ui-btn ui-btn--ghost ui-btn--sm" style="color: var(--ui-bad)" aria-label="Удалить «{{ $g->name }}»">✕</button>
            </form>
        </span>
    </div>
    <form x-show="edit" x-cloak method="POST" action="{{ route('fault-codes.groups.update', $g) }}" class="fc-node__edit">
        @csrf @method('PATCH')
        @include('fault-codes._group_fields', ['g' => $g])
        <button class="ui-btn ui-btn--primary ui-btn--sm mt-2">Сохранить</button>
    </form>

    @if($hasBody)
        <div class="fc-node__body">
            @foreach($children as $child)
                @continue($focus && !in_array($child->id, $focus['open'], true))
                @include('fault-codes._tree_node', ['g' => $child])
            @endforeach
            @if($own->isNotEmpty())
                <ul class="fc-codes">
                    @foreach($own as $c)
                        @include('fault-codes._leaf')
                    @endforeach
                </ul>
            @endif
        </div>
    @endif
</div>
