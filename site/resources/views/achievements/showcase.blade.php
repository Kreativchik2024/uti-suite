<x-app-layout>
    <x-slot name="header">
        <div class="flex flex-wrap items-center justify-between gap-3">
            <div>
                <h2>Витрина</h2>
                <p class="text-sm mt-0.5" style="color: var(--ui-muted)">Достижения, которые сотрудники сами выставили напоказ</p>
            </div>
            <a href="{{ route('achievements.index') }}" class="ui-btn ui-btn--ghost">Мои достижения</a>
        </div>
    </x-slot>

    <div class="py-6 max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
        @forelse($people as $p)
            <section class="ui-card overflow-hidden">
                <div class="dr-head"><h3 class="font-semibold" style="color: var(--ui-text)"><x-person :name="$p['employee']->short_name" :user-id="$p['employee']->user_id" /></h3></div>
                <div class="ach-grid">@foreach($p['badges'] as $a)<x-achievement :a="$a" />@endforeach</div>
            </section>
        @empty
            <div class="ui-card p-8 text-center text-sm" style="color: var(--ui-muted)">Пока никто ничего не выставил. Галочка «Показывать всем» — на странице «Мои достижения».</div>
        @endforelse
    </div>
</x-app-layout>
