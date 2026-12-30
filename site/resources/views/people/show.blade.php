<x-app-layout>
    <x-slot name="header"><h2>{{ $mine ? 'Мой профиль' : 'Профиль сотрудника' }}</h2></x-slot>

    @php
        $initials = collect(preg_split('/\s+/u', trim($name)))->filter()->take(2)->map(fn ($p) => mb_strtoupper(mb_substr($p, 0, 1)))->implode('');
        $about = array_unique(array_filter([\App\Models\User::ROLES[$person->role] ?? null, $employee?->position, $employee?->department]));
    @endphp
    <div class="py-6 max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
        <section class="ui-card people-head">
            <span class="ui-avatar people-head__avatar">{{ $initials }}</span>
            <div class="min-w-0 flex-1">
                <h3 class="text-lg font-bold" style="color: var(--ui-text)">{{ $name }}</h3>
                <p class="text-sm" style="color: var(--ui-muted)">{{ implode(' · ', $about) }}</p>
                @if($sections->isNotEmpty())<p class="text-sm" style="color: var(--ui-muted)">{{ $sections->implode(', ') }}</p>@endif
            </div>
            <div class="flex flex-wrap gap-2">
                @if($mine)
                    <a href="{{ route('achievements.index') }}" class="ui-btn ui-btn--primary">Мои достижения</a>
                    <a href="{{ route('profile.edit') }}" class="ui-btn ui-btn--ghost">Настройки</a>
                @else
                    <button type="button" class="ui-btn ui-btn--primary" data-chat-peer="{{ $person->id }}" data-chat-name="{{ $employee?->short_name ?: $person->name }}">Написать</button>
                @endif
            </div>
        </section>

        <section class="ui-card overflow-hidden">
            <div class="dr-head"><h3 class="dr-title">Достижения</h3>@if($mine)<span class="dr-hint">так ваш профиль видят другие</span>@endif</div>
            @if($badges->isEmpty())
                <p class="dr-empty">{{ $mine ? 'Вы ничего не выставили напоказ' : 'Сотрудник ничего не выставил напоказ' }}</p>
            @else
                <div class="ach-grid">@foreach($badges as $a)<x-achievement :a="$a" />@endforeach</div>
            @endif
        </section>
    </div>
</x-app-layout>
