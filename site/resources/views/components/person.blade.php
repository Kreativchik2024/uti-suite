{{-- ФИО со ссылкой на профиль: по id учётной записи или по ФИО исполнителя. Профиля нет — просто текст. --}}
@props(['name', 'userId' => null])
@php($url = $userId ? route('people.show', $userId) : app(\App\Support\PeopleLinks::class)->forName($name))
@if($url)<a href="{{ $url }}" {{ $attributes->merge(['class' => 'person-link']) }} title="Открыть профиль">{{ $name }}</a>@else<span {{ $attributes }}>{{ $name }}</span>@endif
