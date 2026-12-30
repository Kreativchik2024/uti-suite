<x-app-layout>
    <x-slot name="header">
        <h2 class="font-semibold text-xl text-gray-800 leading-tight">
            Пользователи
        </h2>
    </x-slot>

    <div class="py-8 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">

        <x-flash />

        {{-- Фильтры --}}
        <form method="GET" class="bg-white p-4 rounded shadow flex gap-3 flex-wrap">
            <input name="q" value="{{ request('q') }}" placeholder="Имя или email" class="border rounded px-3 py-1">
            <select name="role" class="border rounded px-3 py-1">
                <option value="">Все роли</option>
                @foreach(\App\Models\User::ROLES as $k=>$v)
                    <option value="{{ $k }}" @selected(request('role')===$k)>{{ $v }}</option>
                @endforeach
            </select>
            <select name="status" class="border rounded px-3 py-1">
                <option value="">Все статусы</option>
                <option value="active" @selected(request('status')==='active')>Активные</option>
                <option value="pending" @selected(request('status')==='pending')>Ожидают</option>
            </select>
            <button class="bg-blue-600 text-white px-4 py-1 rounded">Фильтр</button>
        </form>

        {{-- Таблица без горизонтальной прокрутки: имя и email — одной ячейкой, действия — в меню «⋯» --}}
        <div class="ui-card adm-table-wrap">
            <table class="ui-table adm-table">
                <thead>
                <tr>
                    <th scope="col">Пользователь</th>
                    <th scope="col">Роль</th>
                    <th scope="col">Участки</th>
                    <th scope="col">Статус</th>
                    <th scope="col" class="adm-actions"><span class="sr-only">Действия</span></th>
                </tr>
                </thead>
                <tbody>
                @foreach($users as $u)
                    <tr>
                        <td>
                            <span class="adm-name">{{ $u->name }}</span>
                            <span class="adm-sub">{{ $u->email }} · ID {{ $u->id }}</span>
                        </td>
                        <td>
                            {{-- Роль меняется в карточке сотрудника --}}
                            <div>{{ \App\Models\User::ROLES[$u->role] ?? $u->role }}</div>
                            @if($u->employee)
                                <a href="{{ route('employees.edit', $u->employee->id) }}" class="text-xs underline" style="color: var(--ui-accent-text)">изменить у сотрудника</a>
                            @else
                                <a href="{{ route('employees.create', ['user_id' => $u->id]) }}" class="text-xs underline" style="color: var(--ui-bad)">нет карточки — создать</a>
                            @endif
                        </td>
                        <td>
                            {{-- Участки пользователя: список + назначение --}}
                            <div x-data="{ open: false }" class="relative" @click.outside="open = false" @keydown.escape="open = false">
                                <button type="button" @click="open = !open" :aria-expanded="open" class="text-left text-xs leading-snug hover:underline" title="Назначить участки">
                                    @if($u->isAdmin())
                                        <span style="color: var(--ui-muted)">все (админ)</span>
                                    @elseif($u->sections->isEmpty())
                                        <span style="color: var(--ui-bad)">не назначен</span>
                                    @else
                                        {{ $u->sections->pluck('name')->implode(', ') }}
                                    @endif
                                </button>
                                <form x-show="open" x-cloak method="POST" action="{{ route('users.sections', $u) }}"
                                      class="ui-menu absolute left-0 top-full mt-1 z-30 w-64 space-y-1">
                                    @csrf @method('PATCH')
                                    <div class="ui-menu__label">Участки: {{ $u->name }}</div>
                                    @foreach($sections as $sec)
                                        <label class="ui-menu__item cursor-pointer">
                                            <input type="checkbox" name="sections[]" value="{{ $sec->id }}" @checked($u->sections->contains('id', $sec->id))>
                                            <span class="{{ $sec->is_active ? '' : 'line-through opacity-60' }}">{{ $sec->name }}</span>
                                        </label>
                                    @endforeach
                                    <div class="px-1 pt-1"><button class="ui-btn ui-btn--primary ui-btn--sm w-full">Сохранить</button></div>
                                </form>
                            </div>
                        </td>
                        <td>
                            @if($u->is_active)
                                <span style="color: var(--ui-good)">Активен</span>
                            @else
                                <span style="color: var(--ui-warn)">Ожидает</span>
                            @endif
                            <span class="adm-sub" title="Последний вход">вход: {{ $u->last_login_at?->format('d.m.Y H:i') ?? '—' }}</span>
                        </td>
                        <td class="adm-actions">
                            <x-row-menu :label="'Действия: ' . $u->name" :up="$loop->remaining < 2 && $loop->count > 3">
                                @if(! $u->is_active)
                                    <form method="POST" action="{{ route('users.approve', $u) }}">
                                        @csrf @method('PATCH')
                                        <button class="ui-menu__item" role="menuitem">Активировать</button>
                                    </form>
                                @else
                                    <form method="POST" action="{{ route('users.deactivate', $u) }}">
                                        @csrf @method('PATCH')
                                        <button class="ui-menu__item" role="menuitem">Деактивировать</button>
                                    </form>
                                @endif

                                @if($u->hasPin())
                                    <form method="POST" action="{{ route('users.pin', $u) }}"
                                          data-confirm="Сбросить ПИН? Пользователь задаст новый в профиле." data-confirm-object="{{ $u->name }}" data-confirm-title="Сброс ПИН" data-confirm-ok="Сбросить ПИН">
                                        @csrf @method('PATCH')
                                        <button class="ui-menu__item" role="menuitem">Сбросить ПИН</button>
                                    </form>
                                @endif

                                {{-- Новый пароль: поля раскрываются по нажатию --}}
                                <div x-data="{ pw: false }">
                                    <button type="button" class="ui-menu__item" role="menuitem" @click="pw = !pw" :aria-expanded="pw">Задать новый пароль…</button>
                                    <form x-show="pw" x-cloak method="POST" action="{{ route('users.password', $u) }}" class="ui-rowmenu__form"
                                          data-confirm="Задать пользователю новый пароль из полей рядом?" data-confirm-object="{{ $u->name }}" data-confirm-title="Сброс пароля" data-confirm-ok="Сбросить">
                                        @csrf @method('PATCH')
                                        <input type="password" name="password" required placeholder="Новый пароль" autocomplete="new-password" aria-label="Новый пароль">
                                        <input type="password" name="password_confirmation" required placeholder="Повтор пароля" autocomplete="new-password" aria-label="Повтор пароля">
                                        <button class="ui-btn ui-btn--primary ui-btn--sm">Сбросить пароль</button>
                                    </form>
                                </div>

                                @if($u->id !== auth()->id())
                                    <div class="ui-menu__sep"></div>
                                    <form method="POST" action="{{ route('users.destroy', $u) }}"
                                          data-confirm="Удалить пользователя?" data-confirm-object="{{ $u->name }}">
                                        @csrf @method('DELETE')
                                        <button class="ui-menu__item ui-rowmenu__item--danger" role="menuitem">Удалить</button>
                                    </form>
                                @endif
                            </x-row-menu>
                        </td>
                    </tr>
                @endforeach
                </tbody>
            </table>
        </div>

        <div>{{ $users->links() }}</div>
    </div>
</x-app-layout>