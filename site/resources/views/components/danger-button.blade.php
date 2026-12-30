{{-- Опасное действие (удаление): ui-btn--danger --}}
<button {{ $attributes->merge(['type' => 'submit', 'class' => 'ui-btn ui-btn--danger']) }}>
    {{ $slot }}
</button>
