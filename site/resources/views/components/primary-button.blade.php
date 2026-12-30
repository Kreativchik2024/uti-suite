{{-- Основная кнопка: единая система ui-btn (цвет — акцент темы) --}}
<button {{ $attributes->merge(['type' => 'submit', 'class' => 'ui-btn ui-btn--primary']) }}>
    {{ $slot }}
</button>
