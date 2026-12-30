<x-app-layout>
    <x-slot name="header">
        <div class="flex flex-wrap justify-between items-center gap-2">
            <h2 class="font-semibold text-xl text-gray-800">Сотрудники</h2>
            @if(auth()->user()->isAdmin())
            <div class="flex flex-wrap gap-2">
                <a href="{{ route('employees.template') }}"
                   class="bg-gray-200 hover:bg-gray-300 text-gray-800 px-3 py-2 rounded shadow text-sm">
                    Скачать шаблон
                </a>
                <a href="{{ route('employees.export') }}"
                   class="bg-green-600 hover:bg-green-700 text-white px-3 py-2 rounded shadow text-sm">
                    Экспорт в Excel
                </a>
                <a href="{{ route('employees.importForm') }}"
                   class="bg-amber-600 hover:bg-amber-700 text-white px-3 py-2 rounded shadow text-sm">
                    Импорт из Excel
                </a>
                <a href="{{ route('employees.create') }}"
                   class="bg-blue-600 hover:bg-blue-700 text-white px-3 py-2 rounded shadow text-sm">
                    Добавить сотрудника
                </a>
            </div>
            @endif
        </div>
    </x-slot>

    <div class="py-8 max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">

        <x-flash list="none" />

        @if(session('import_errors') && count(session('import_errors')))
            <div class="bg-amber-100 text-amber-900 p-3 rounded">
                <div class="font-semibold mb-1">Предупреждения при импорте:</div>
                <ul class="list-disc list-inside text-sm">
                    @foreach(session('import_errors') as $err)
                        <li>{{ $err }}</li>
                    @endforeach
                </ul>
            </div>
        @endif

        <form method="GET" action="{{ route('employees.index') }}"
              class="bg-white rounded-lg shadow-sm border border-gray-100 p-4 flex flex-wrap gap-2 items-end">
            <div class="flex-1 min-w-0">
                <label class="block text-xs text-gray-500 mb-1">Поиск</label>
                <input type="text" name="q" value="{{ $q }}"
                       placeholder="Фамилия, имя, должность, участок..."
                       class="tap-44 border rounded px-3 py-2 w-full">
            </div>
            <button class="tap-44 bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded">Найти</button>
            @if($q !== '')
                <a href="{{ route('employees.index') }}" class="text-sm text-gray-500 underline py-2">Сбросить</a>
            @endif
        </form>

        {{-- Таблица без горизонтальной прокрутки: ФИО одной ячейкой, должность с участком, действия — в меню «⋯» --}}
        <div class="ui-card adm-table-wrap">
            <table class="ui-table adm-table">
                <thead>
                    <tr>
                        <th scope="col" class="adm-hide-sm">#</th>
                        <th scope="col">Сотрудник</th>
                        <th scope="col">Должность · участок</th>
                        <th scope="col">Учётная запись</th>
                        <th scope="col">Роль</th>
                        <th scope="col" class="text-center">Активен</th>
                        @if(auth()->user()->isAdmin())<th scope="col" class="adm-actions"><span class="sr-only">Действия</span></th>@endif
                    </tr>
                </thead>
                <tbody>
                    @forelse($employees as $idx => $e)
                        @php $fio = trim($e->last_name . ' ' . $e->first_name . ' ' . $e->middle_name); @endphp
                        <tr>
                            <td class="adm-hide-sm ui-table__muted tabular-nums">{{ $employees->firstItem() + $idx }}</td>
                            <td>
                                <span class="adm-name">@if(\App\Support\PeopleLinks::hasProfile($e->user))<x-person :name="$fio" :user-id="$e->user_id" />@else{{ $fio }}@endif</span>
                                <span class="adm-sub font-mono">{{ $e->short_name }}</span>
                            </td>
                            <td>
                                {{ $e->position ?: '—' }}
                                @if($e->department)<span class="adm-sub">{{ $e->department }}</span>@endif
                            </td>
                            <td>
                                @if($e->user)
                                    <span style="color: var(--ui-text)">{{ $e->user->name }}</span>
                                    <span class="adm-sub">{{ $e->user->email }}</span>
                                @else
                                    <span class="text-xs" style="color: var(--ui-warn)">— не привязан —</span>
                                @endif
                            </td>
                            <td>{{ \App\Models\User::ROLES[$e->role ?? 'executor'] ?? $e->role }}</td>
                            <td class="text-center">
                                @if($e->is_active)
                                    <span style="color: var(--ui-good)" title="Активен">✓<span class="sr-only"> активен</span></span>
                                @else
                                    <span style="color: var(--ui-bad)" title="Не активен">✗<span class="sr-only"> не активен</span></span>
                                @endif
                            </td>
                            @if(auth()->user()->isAdmin())
                            <td class="adm-actions">
                                <x-row-menu :label="'Действия: ' . $fio" :up="$loop->remaining < 2 && $loop->count > 3">
                                    <a href="{{ route('employees.edit', $e) }}" class="ui-menu__item" role="menuitem">Изменить</a>
                                    <div class="ui-menu__sep"></div>
                                    <form method="POST" action="{{ route('employees.destroy', $e) }}"
                                          data-confirm="Удалить сотрудника? Записи, где он был исполнителем, останутся без ссылки." data-confirm-object="{{ $fio }}">
                                        @csrf
                                        @method('DELETE')
                                        <button class="ui-menu__item ui-rowmenu__item--danger" role="menuitem">Удалить</button>
                                    </form>
                                </x-row-menu>
                            </td>
                            @endif
                        </tr>
                    @empty
                        <tr><td colspan="7" class="py-6 text-center ui-table__muted">Сотрудников пока нет</td></tr>
                    @endforelse
                </tbody>
            </table>
        </div>

        <div>{{ $employees->links() }}</div>
    </div>
</x-app-layout>