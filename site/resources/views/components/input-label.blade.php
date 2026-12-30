@props(['value'])

<label {{ $attributes->merge(['class' => 'block font-medium text-sm']) }} style="color: var(--ui-text-2)">
    {{ $value ?? $slot }}
</label>
