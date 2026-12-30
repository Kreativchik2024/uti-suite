{{--
    Меню «⋯» действий строки таблицы (стили — public/css/workflow.css, .ui-rowmenu).
    <x-row-menu label="Действия: Иванов" :up="true"> …пункты .ui-menu__item / формы… </x-row-menu>
    up — открыть вверх (последние строки таблицы, чтобы меню не уходило за край).
    Esc и клик мимо закрывают; фокус возвращается на кнопку.
--}}
@props(['label' => 'Действия', 'up' => false])
<div class="ui-rowmenu" x-data="{ open: false }" @click.outside="open = false"
     @keydown.escape.stop="if (open) { open = false; $refs.btn.focus() }">
    <button type="button" x-ref="btn" class="ui-rowmenu__btn" @click="open = !open"
            :aria-expanded="open.toString()" aria-expanded="false" aria-haspopup="menu" aria-label="{{ $label }}" title="{{ $label }}">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg>
    </button>
    <div x-show="open" x-cloak role="menu" aria-label="{{ $label }}"
         class="ui-menu ui-rowmenu__panel {{ $up ? 'ui-rowmenu__panel--up' : '' }}">
        {{ $slot }}
    </div>
</div>
