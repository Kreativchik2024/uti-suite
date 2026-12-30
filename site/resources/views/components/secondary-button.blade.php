{{-- Второстепенная кнопка: ui-btn--ghost --}}
<button {{ $attributes->merge(['type' => 'button', 'class' => 'ui-btn ui-btn--ghost']) }}>
    {{ $slot }}
</button>
