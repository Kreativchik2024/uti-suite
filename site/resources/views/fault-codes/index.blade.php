<x-app-layout>
    <x-slot name="header">
        <div class="flex items-center gap-3.5">
            <span class="ui-icon-tile">
                <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M7 7h.01M7 3h5a1.99 1.99 0 011.414.586l7 7a2 2 0 010 2.828l-7 7a2 2 0 01-2.828 0l-7-7A1.994 1.994 0 013 12V7a4 4 0 014-4z"/></svg>
            </span>
            <div>
                <h2>Коды неисправностей</h2>
                <p class="text-sm mt-0.5" style="color: var(--ui-muted)">В формах учёта выпадают коды подгрупп, привязанных к вкладке, и общие · всего {{ $total }}</p>
            </div>
        </div>
    </x-slot>

    @push('styles')
        <link rel="stylesheet" href="{{ asset('css/fault-tree.css') }}?v={{ filemtime(public_path('css/fault-tree.css')) }}">
    @endpush
    @push('scripts')
        <script defer src="{{ asset('js/fault-move.js') }}?v={{ filemtime(public_path('js/fault-move.js')) }}"></script>
        <script defer src="{{ asset('js/fault-tree.js') }}?v={{ filemtime(public_path('js/fault-tree.js')) }}"></script>
    @endpush
    <div id="fault-editor" data-highlight="{{ implode(',', session('fault_highlight', [])) }}" class="py-6 max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
        <x-flash list="first" />
        {{-- Подгруппы и разделы --}}
        <section class="ui-card" x-data="{ adding: false }">
            <div class="flex flex-wrap items-center justify-between gap-2 px-4 pt-3 pb-2">
                <h3 class="font-semibold" style="color: var(--ui-text)">Дерево неисправностей</h3>
                <span class="flex flex-wrap gap-2">
                    <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" data-files>Импорт и экспорт</button>
                    <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" @click="adding = !adding">+ Подгруппа / раздел</button>
                    <button type="button" class="ui-btn ui-btn--primary ui-btn--sm" data-add="{{ $focus ? $group : '' }}">+ Код</button>
                </span>
            </div>
            <p class="px-4 pb-2 text-xs" style="color: var(--ui-muted)">
                Перетащите код за точки на название раздела. Чтобы перенести или объединить несколько кодов, отметьте их галочками.
            </p>

            <form id="ft-new-group" x-show="adding" x-cloak method="POST" action="{{ route('fault-codes.groups.store') }}" class="px-4 pb-4">
                @csrf
                @include('fault-codes._group_fields', ['g' => null])
                <button class="ui-btn ui-btn--primary ui-btn--sm mt-2">Создать</button>
            </form>

            @if($groups->isNotEmpty() || $total)
                @php $kids = $groups->groupBy(fn ($g) => $g->parent_id ?? 0); $loose = $treeCodes[0] ?? collect(); @endphp
                <div class="ft-tools">
                    <input type="search" class="ui-input" id="ft-search" aria-label="Поиск по дереву" value="{{ $q }}" placeholder="Код, описание, разъяснение или раздел">
                    <select id="ft-status" class="ui-input" aria-label="Состояние кода">
                        <option value="">Все коды</option>
                        <option value="review" @selected($review)>На проверке ({{ $toReview }})</option>
                        <option value="off">Отключённые</option>
                        <option value="picked">Выбранные</option>
                    </select>
                    <button class="ui-btn ui-btn--ghost ui-btn--sm" id="ft-clear">Сбросить</button>
                    <button class="ui-btn ui-btn--ghost ui-btn--sm" id="ft-move" disabled>Перенести</button>
                    <button class="ui-btn ui-btn--primary ui-btn--sm" id="ft-merge" disabled>Объединить</button>
                </div>
                <div class="fc-tree">
                    <div class="fc-tree__bar">
                        <span>
                            <span id="ft-count" aria-live="polite"></span>
                            @if($group)
                                Показана ветка выбранного уровня · <a href="{{ route('fault-codes.index') }}" class="underline">всё дерево</a>
                            @endif
                            <button id="ft-unpick" class="underline" hidden>Снять выделение</button>
                        </span>
                        <span class="flex gap-1">
                            <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" data-expand="1">Развернуть всё</button>
                            <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" data-expand="0">Свернуть всё</button>
                        </span>
                    </div>
                    @foreach($kids[0] ?? [] as $g)
                        @continue($group && (!$focus || $g->id !== $focus['root']))
                        @include('fault-codes._tree_node', ['g' => $g])
                    @endforeach
                    @if(! $focus)
                        <div class="fc-node" data-node="0" data-label="Общие без подгруппы">
                            <div class="fc-node__row is-top">
                                <button type="button" class="fc-node__toggle" aria-expanded="true" aria-label="Раскрыть общие коды">
                                    <svg viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><path d="M7 5l6 5-6 5z"/></svg>
                                </button>
                                <button type="button" class="fc-node__name">Общие (без подгруппы)</button>
                                <span class="fc-node__meta"><span>{{ $loose->count() }} код.</span></span>
                            </div>
                            <div class="fc-node__body">
                                <ul class="fc-codes">
                                    @foreach($loose as $c)
                                        @include('fault-codes._leaf')
                                    @endforeach
                                </ul>
                            </div>
                        </div>
                    @endif
                </div>
            @else
                <p class="px-4 pb-4 text-sm" style="color: var(--ui-muted)">Подгрупп пока нет. Все коды — общие и выпадают во всех вкладках. Загрузите таблицу кодов — подгруппы и разделы создадутся по ней.</p>
            @endif
        </section>

        <dialog id="ft-transfer" class="ui-card" aria-labelledby="ft-move-title">
            <form method="POST" action="{{ route('fault-codes.move') }}" class="space-y-3">
                @csrf
                <h3 id="ft-move-title" class="font-semibold">Перенести в другой раздел</h3>
                <p id="ft-moving"></p>
                <div id="ft-payload" hidden></div>
                <label class="block"><span class="ui-label">Куда перенести</span>
                    <select class="ui-input w-full" name="group_id">
                        <option value="">Общие (без подгруппы)</option>
                        @foreach($groups as $g)<option value="{{ $g->id }}">{{ $g->label() }} ({{ $g->prefix }})</option>@endforeach
                    </select>
                </label>
                <p class="text-sm">Номера сохранятся. Доступность во вкладках будет зависеть от нового раздела.</p>
                <div class="ft-line">
                    <button type="button" class="ui-btn ui-btn--ghost" data-close>Отмена</button>
                    <button type="submit" class="ui-btn ui-btn--primary">Перенести</button>
                </div>
            </form>
        </dialog>
        <dialog id="ft-files" class="ui-card" aria-label="Импорт и экспорт">
            <div class="ft-line">
                <a href="{{ route('fault-codes.export') }}" class="ui-btn ui-btn--ghost">Выгрузить в Excel</a>
                <button class="ui-btn ui-btn--ghost" data-close>Закрыть</button>
            </div>
            {{-- Загрузка файла --}}
            <form method="POST" action="{{ route('fault-codes.import') }}" enctype="multipart/form-data" class="ui-card p-4 space-y-3">
                @csrf
                <h3 class="font-semibold" style="color: var(--ui-text)">Загрузить из файла</h3>
                <p class="text-sm" style="color: var(--ui-muted)">
                    Excel или CSV, как таблица предприятия: уровни <strong>Р1</strong>, <strong>Р2</strong>, <strong>Р3</strong>, <strong>Описание</strong>,
                    <strong>общий вид</strong> (это код), <strong>Разъяснение</strong>. «СМ Р3», «СМ ОПИСАНИЕ», «Нет» — уровня нет.
                    Уровни создаются сами, вкладки подбираются по названию.
                    Можно загрузить и журнал анализа отказов («Код», «Код первопричины», «Формализованный дефект») —
                    коды соберутся сами: SYS_CAM_N.HW-CONN-PIN.1.
                    Выгруженный файл можно поправить и загрузить обратно.
                </p>
                <input type="file" name="file" required accept=".xlsx,.xls,.csv,.txt" class="block w-full text-sm">
                <label class="block">
                    <span class="ui-label">Для участка</span>
                    <select name="section_id" class="ui-input w-full">
                        <option value="">Для всех участков</option>
                        @foreach($sections as $s)<option value="{{ $s->id }}">{{ $s->name }}</option>@endforeach
                    </select>
                </label>
                <div class="flex flex-wrap gap-2">
                    <button class="ui-btn ui-btn--primary">Загрузить</button>
                    <a href="{{ route('fault-codes.template') }}" class="ui-btn ui-btn--ghost">Скачать шаблон</a>
                </div>
            </form>

            @if($total)
                <form method="POST" action="{{ route('fault-codes.wipe') }}"
                      onsubmit="const w = prompt('Стереть все {{ $total }} кодов и уровни справочника? В записях учёта коды останутся. Сначала сохраните Excel. Для подтверждения введите СТЕРЕТЬ'); if (w === null) return false; this.confirm.value = w.trim().toUpperCase();">
                    @csrf
                    <input type="hidden" name="confirm">
                    <button class="ui-btn ui-btn--ghost ui-btn--sm" style="color: var(--ui-bad)">Стереть все коды</button>
                </form>
            @endif
        </dialog>
        <dialog id="ft-edit" class="ui-card" aria-labelledby="ft-title">
            <form method="POST" action="{{ route('fault-codes.store') }}" class="space-y-3">
                @csrf
                <input type="hidden" name="_method" value="PATCH" disabled>
                <h3 id="ft-title" class="font-semibold">Добавить код</h3>
                <label class="block"><span class="ui-label">Описание неисправности</span><input name="description" maxlength="255" class="ui-input w-full" placeholder="Неисправен компас" required></label>
                <label class="block"><span class="ui-label">Разъяснение (необязательно)</span><input name="hint" maxlength="1000" class="ui-input w-full" placeholder="Как понять, что это именно эта неисправность"></label>
                <div class="grid grid-cols-2 gap-3">
                    <label class="block">
                        <span class="ui-label">Подгруппа / раздел</span>
                        <select name="group_id" class="ui-input w-full">
                            <option value="">Общий (без подгруппы)</option>
                            @foreach($groups as $g)<option value="{{ $g->id }}">{{ $g->label() }} ({{ $g->prefix }})</option>@endforeach
                        </select>
                    </label>
                    <label class="block"><span class="ui-label">Код</span><input name="code" maxlength="100" class="ui-input w-full" placeholder="Авто для раздела"></label>
                </div>
                <p class="text-xs" style="color: var(--ui-muted)">Если выбрать раздел и не указывать код — подставится следующий по номеру: C(3).3.11.</p>
                <label class="block"><span class="ui-label">Участок</span>
                    <select name="section_id" class="ui-input w-full">
                        <option value="">Все участки</option>
                        @foreach($sections as $s)<option value="{{ $s->id }}">{{ $s->name }}</option>@endforeach
                    </select>
                </label>
                <label id="ft-active"><input type="checkbox" name="is_active" value="1"> Активен</label>
                <p id="ft-warning" class="text-sm" hidden>В старых записях останется прежний код. Чтобы заменить его в записях, используйте объединение.</p>
                <div class="ft-line">
                    <button id="ft-delete" type="button" class="ui-btn ui-btn--ghost" style="color: var(--ui-bad)" hidden>Удалить код</button>
                    <button type="button" class="ui-btn ui-btn--ghost" data-close>Отмена</button>
                    <button class="ui-btn ui-btn--primary">Сохранить</button>
                </div>
            </form>
        </dialog>
        @include('fault-codes._merge')

        <details @if(request()->hasAny(['page','q','review','group'])) open @endif>
        <summary class="ui-btn ui-btn--ghost">Таблица кодов и фильтры</summary>
        {{-- Фильтры --}}
        <form method="GET" class="ui-card p-3 flex flex-wrap gap-2 items-center">
            <input type="search" name="q" value="{{ $q }}" class="ui-input flex-1" style="min-width: 200px" placeholder="Поиск по коду или описанию">
            <select name="group" class="ui-input">
                <option value="">Все подгруппы</option>
                <option value="none" @selected($group === 'none')>Общие (без подгруппы)</option>
                @foreach($groups as $g)<option value="{{ $g->id }}" @selected((string) $group === (string) $g->id)>{{ $g->label() }}</option>@endforeach
            </select>
            <label class="text-sm flex items-center gap-1.5"><input type="checkbox" name="review" value="1" @checked($review)> только новые</label>
            <button class="ui-btn ui-btn--ghost">Показать</button>
        </form>

        <div class="ui-card overflow-hidden" id="fc-table">
            <div class="overflow-x-auto">
                <table class="ui-table">
                    <thead><tr><th style="width: 120px">Код</th><th>Описание</th><th style="width: 200px">Подгруппа · раздел</th><th style="width: 80px">Активен</th><th style="width: 210px"></th></tr></thead>
                    <tbody>
                        @forelse($codes as $c)
                            <tr>
                                <td class="font-mono font-semibold">{{ $c->code }}</td>
                                <td>
                                    {{ $c->description ?: '—' }}
                                    @if($c->hint)<div class="text-xs mt-0.5" style="color: var(--ui-muted)">{{ $c->hint }}</div>@endif
                                    @if($c->needs_review)
                                        <span class="ui-badge-warn" title="Добавлен автоматически при вводе записи{{ $c->creator ? ' — ' . $c->creator->name : '' }}">новый{{ $c->creator ? ' · ' . $c->creator->name : '' }}</span>
                                    @endif
                                </td>
                                <td style="color: var(--ui-muted)">{{ $c->group ? $c->group->label() : 'общий' }}</td>
                                <td>{{ $c->is_active ? 'да' : 'нет' }}</td>
                                <td class="text-right whitespace-nowrap">
                                    @if($c->needs_review)
                                        <form method="POST" action="{{ route('fault-codes.approve', $c) }}" class="inline">@csrf @method('PATCH')<button class="ui-btn ui-btn--ghost ui-btn--sm" style="color: var(--ui-good)" title="Описание верное">Проверено</button></form>
                                    @endif
                                    <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" data-merge="{{ $c->id }}">Объединить</button>
                                    <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" data-edit="{{ $c->id }}">Изменить</button>
                                    <button type="submit" form="ft-delete-{{ $c->id }}" class="ui-btn ui-btn--ghost ui-btn--sm" style="color: var(--ui-bad)">Удалить код</button>
                                </td>
                            </tr>
                        @empty
                            <tr><td colspan="5" class="text-center py-8" style="color: var(--ui-muted)">Кодов нет</td></tr>
                        @endforelse
                    </tbody>
                </table>
            </div>
        </div>
        {{ $codes->links() }}
        </details>
    </div>
</x-app-layout>
