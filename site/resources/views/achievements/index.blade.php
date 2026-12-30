<x-app-layout>
    <x-slot name="header">
        <div class="flex flex-wrap items-center justify-between gap-3">
            <div>
                <h2>Мои достижения</h2>
                <p class="text-sm mt-0.5" style="color: var(--ui-muted)">Их видите только вы. Другим видно лишь то, где стоит галочка «Показывать всем»</p>
            </div>
            <div class="flex flex-wrap gap-2">
                <a href="{{ route('people.show', auth()->id()) }}" class="ui-btn ui-btn--ghost">Мой профиль</a>
                <a href="{{ route('achievements.showcase') }}" class="ui-btn ui-btn--ghost">Витрина</a>
            </div>
        </div>
    </x-slot>

    <div class="py-6 max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
        <x-flash list="none" />

        @if(! $employee)
            <div class="ui-card p-8 text-center text-sm" style="color: var(--ui-muted)">Ваша учётная запись не привязана к сотруднику, поэтому достижения не считаются. Обратитесь к администратору.</div>
        @else
            @if($dashboard)
                @include('achievements.live', $dashboard)
            @else
                <div class="space-y-4" x-data="{ failed: false }"
                     data-url="{{ route('achievements.index', ['live' => 1]) }}"
                     x-init="(async () => {
                         const request = new AbortController();
                         const timeout = setTimeout(() => request.abort(), 20000);
                         try {
                             const response = await fetch($el.dataset.url, { redirect: 'error', signal: request.signal });
                            if (!response.ok || response.headers.get('X-Achievements-Live') !== '1') throw new Error();
                            $el.innerHTML = await response.text();
                         } catch {
                             failed = true;
                         } finally {
                             clearTimeout(timeout);
                         }
                     })()">
                    <div class="ui-card p-4 text-sm" role="status">
                        <span x-text="failed ? 'Не удалось загрузить рейтинг.' : 'Загружаем рейтинг и КПД…'">Загружаем рейтинг и КПД…</span>
                        <a x-show="failed" x-cloak href="{{ route('achievements.index', ['full' => 1]) }}">Повторить</a>
                        <noscript><a href="{{ route('achievements.index', ['full' => 1]) }}">Показать рейтинг и КПД</a></noscript>
                    </div>
                </div>
            @endif

            @foreach([
                ['Переходящие — за всё время', 'держите, пока кто-нибудь не обгонит', $holding, 'Сейчас переходящих наград у вас нет'],
                ['Неделя и месяц', 'итог — после конца периода, ещё 3 дня может уточняться', $good, 'Пока нет'],
                ['Дневные', 'галочка действует на весь счётчик и на новые дни', $days, 'Пока нет'],
                ['Личные — навсегда', null, $once, 'Пока нет'],
                ['Есть куда расти', 'минусовые: тоже видите только вы', $bad, 'Пусто — и хорошо'],
                ['Перешли к другим', null, $lost, null],
            ] as [$title, $hint, $items, $empty])
                @continue($items->isEmpty() && $empty === null)
                <section class="ui-card overflow-hidden">
                    <div class="dr-head"><h3 class="dr-title">{{ $title }}</h3>@if($hint)<span class="dr-hint">{{ $hint }}</span>@endif</div>
                    @if($items->isEmpty())
                        <p class="dr-empty">{{ $empty }}</p>
                    @else
                        <div class="ach-grid">@foreach($items as $a)<x-achievement :a="$a" :own="true" />@endforeach</div>
                    @endif
                </section>
            @endforeach

            @if($locked)
                <section class="ui-card overflow-hidden">
                    <div class="dr-head"><h3 class="dr-title">Ещё не открыты</h3><span class="dr-hint">личные и шуточные, секретные — под вопросом</span></div>
                    <div class="ach-grid">
                        @foreach($locked as $l)
                            <article class="ach ach--locked">
                                <span class="ach__medal ach__medal--nut2" aria-hidden="true"><img src="{{ $l['art'] }}" alt="" width="68" height="68" loading="lazy" decoding="async"></span>
                                <div class="ach__text"><div class="ach__title">{{ $l['title'] }}</div><div class="ach__sub">{{ $l['hint'] }}</div></div>
                            </article>
                        @endforeach
                    </div>
                </section>
            @endif
        @endif
    </div>
</x-app-layout>
