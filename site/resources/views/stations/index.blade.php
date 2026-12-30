<x-app-layout>
    <x-slot name="header">
        <div class="flex items-center gap-3.5">
            <span class="ui-icon-tile">
                <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 7a2 2 0 012 2m4 0a6 6 0 01-7.743 5.743L11 17H9v2H7v2H4a1 1 0 01-1-1v-2.586a1 1 0 01.293-.707l5.964-5.964A6 6 0 1121 9z"/></svg>
            </span>
            <div>
                <h2>Станции</h2>
                <p class="text-sm mt-0.5" style="color: var(--ui-muted)">У каждого рабочего места флешеров свой ключ: утечка с одного ПК — отзываете только его</p>
            </div>
        </div>
    </x-slot>

    <div class="py-6 max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
        <x-flash />

        @if($new = session('new_key'))
            <div class="ui-card p-4 space-y-2" style="border-color: var(--ui-good)">
                <div class="font-semibold">Ключ станции «{{ $new['name'] }}» — показывается один раз</div>
                <div class="flex flex-wrap items-center gap-2" x-data="{ copied: false }">
                    <code class="font-mono text-sm px-2 py-1 rounded" style="background: var(--ui-surface-2, rgba(0,0,0,.06)); user-select: all">{{ $new['key'] }}</code>
                    <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm"
                            @click="navigator.clipboard.writeText(@js($new['key'])); copied = true">
                        <span x-text="copied ? 'Скопировано' : 'Копировать'"></span>
                    </button>
                </div>
                <p class="text-xs" style="color: var(--ui-muted)">Впишите его во флешеры этой станции: настройки → «Сайт учёта» → «Ключ станции».
                    На сайте хранится только отпечаток ключа — потеряли, перевыпустите.</p>
            </div>
        @endif

        @if($legacyOn)
            <div class="ui-card px-4 py-3 text-sm space-y-1" style="color: var(--ui-warn, #b45309)">
                <div><b>Общий ключ STATION_API_KEY ещё действует.</b> Им может пользоваться любой ПК, у которого он есть.</div>
                <div>Последнее обращение по общему ключу:
                    {{ $legacyUsed ? \Carbon\Carbon::parse($legacyUsed['at'])->format('d.m.Y H:i') . ' с ' . $legacyUsed['ip'] : 'не было' }}.
                    Когда все станции получат свои ключи — удалите STATION_API_KEY из .env на сервере и выполните
                    <code>php artisan config:cache</code>.</div>
            </div>
        @endif

        <form class="ui-card p-4 space-y-2" method="POST" action="{{ route('stations.trainer') }}">
            @csrf
            <label class="font-semibold" for="camera-trainer">Обучение камер</label>
            <p class="text-sm" style="color: var(--ui-muted)">Выберите одну станцию с собственным ключом. На ней открытый флешер собирает снимки и публикует общую модель. Остальные станции отправляют примеры и получают модель автоматически.</p>
            <div class="flex flex-wrap items-center gap-2">
                <select id="camera-trainer" class="ui-input" name="station_id">
                    <option value="0" @selected($trainerId === 0)>Тренер не назначен</option>
                    <option value="-1" @selected($trainerId === -1)>{{ $trainerPc }} · по лицензии ПК (по умолчанию)</option>
                    @foreach($stations as $station)
                        @if($station->isActive())
                            <option value="{{ $station->id }}" @selected($trainerId === $station->id)>{{ $station->name }}</option>
                        @endif
                    @endforeach
                </select>
                <button class="ui-btn ui-btn--primary ui-btn--sm">Сохранить выбор</button>
            </div>
        </form>

        <div class="ui-card p-4 space-y-3">
            <form method="POST" action="{{ route('stations.store') }}" class="flex flex-wrap items-end gap-3">
                @csrf
                <label class="text-sm">Название станции (рабочее место)
                    <input name="name" value="{{ old('name') }}" maxlength="100" required class="ui-input mt-1 w-72" placeholder="Например: Пост прошивки 1">
                </label>
                <button class="ui-btn ui-btn--primary ui-btn--sm">Выдать ключ</button>
            </form>
            <table class="ui-table">
                <thead><tr><th>Станция</th><th>Ключ</th><th>Последнее обращение</th><th style="width: 250px"></th></tr></thead>
                <tbody>
                    @forelse($stations as $s)
                        <tr @unless($s->isActive()) style="opacity: .55" @endunless>
                            <td>{{ $s->name }}
                                @unless($s->isActive())<span class="ui-badge-warn">отозван {{ $s->revoked_at->format('d.m.Y') }}</span>@endunless
                            </td>
                            <td class="font-mono text-sm">…{{ $s->key_hint }}</td>
                            <td style="color: var(--ui-muted)">{{ $s->last_used_at ? $s->last_used_at->format('d.m.Y H:i') . ' · ' . $s->last_ip : 'ещё не было' }}</td>
                            <td class="text-right whitespace-nowrap">
                                <form method="POST" action="{{ route('stations.rotate', $s) }}" class="inline"
                                      data-confirm="Выдать станции новый ключ? Старый сразу перестанет действовать." data-confirm-object="{{ $s->name }}" data-confirm-title="Новый ключ" data-confirm-ok="Выдать ключ">@csrf
                                    <button class="ui-btn ui-btn--ghost ui-btn--sm">{{ $s->isActive() ? 'Перевыпустить' : 'Выдать заново' }}</button></form>
                                @if($s->isActive())
                                    <form method="POST" action="{{ route('stations.revoke', $s) }}" class="inline"
                                          data-confirm="Отозвать ключ станции? Её флешеры перестанут получать данные." data-confirm-object="{{ $s->name }}" data-confirm-title="Отзыв ключа" data-confirm-ok="Отозвать">@csrf
                                        <button class="ui-btn ui-btn--ghost ui-btn--sm" style="color: var(--ui-bad)">Отозвать</button></form>
                                @endif
                            </td>
                        </tr>
                    @empty
                        <tr><td colspan="4" class="text-center py-4" style="color: var(--ui-muted)">Станций нет — выдайте ключ первому рабочему месту</td></tr>
                    @endforelse
                </tbody>
            </table>
        </div>

        <section class="ui-card overflow-hidden">
            <div class="px-4 pt-4 font-semibold">История</div>
            <div class="px-1 pb-2">
                @forelse($history as $log)
                    <div class="ui-audit ui-audit--compact">
                        <div class="ui-audit__head">
                            <span class="ui-audit__badge ui-audit__badge--{{ $log->action }}">{{ $log->actionLabel() }}</span>
                            <span class="text-sm">{{ $log->summary }}</span>
                        </div>
                        <div class="ui-audit__meta">
                            <span>{{ $log->created_at->format('d.m.Y H:i') }}</span>
                            <span>{{ $log->user_name }}</span>
                        </div>
                    </div>
                @empty
                    <p class="px-3 py-3 text-sm" style="color: var(--ui-muted)">Ключи ещё не выдавались.</p>
                @endforelse
            </div>
        </section>
    </div>
</x-app-layout>
