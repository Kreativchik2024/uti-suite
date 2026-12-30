@props(['disabled' => false, 'invalid' => null])

@php
    // Поле с ошибкой помечается aria-invalid: красная рамка (app.css) и подсказка для экранного диктора.
    // По умолчанию — по ошибке с тем же name в основном наборе ошибок; иной набор (updatePassword…) — через :invalid.
    $name = $attributes->get('name');
    $invalid ??= $name && isset($errors) && $errors->has(str_replace(['[', ']'], ['.', ''], $name));
@endphp

<input @disabled($disabled) @if($invalid) aria-invalid="true" @endif {{ $attributes->merge(['class' => 'ui-input']) }}>
