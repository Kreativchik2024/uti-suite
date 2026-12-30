<x-app-layout>
    <x-slot name="header">
        <h2>Новый сотрудник</h2>
    </x-slot>

    <div class="py-8 max-w-3xl mx-auto px-4 sm:px-6 lg:px-8">
        <form method="POST" action="{{ route('employees.store') }}"
              class="ui-card p-6 space-y-4">
            @csrf

            <x-flash />

            <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                    <label class="block text-sm text-gray-600 mb-1">Фамилия <span class="text-red-600">*</span></label>
                    <input type="text" name="last_name" value="{{ old('last_name') }}" required
                           class="ui-input w-full">
                </div>
                <div>
                    <label class="block text-sm text-gray-600 mb-1">Имя <span class="text-red-600">*</span></label>
                    <input type="text" name="first_name" value="{{ old('first_name') }}" required
                           class="ui-input w-full">
                </div>
                <div>
                    <label class="block text-sm text-gray-600 mb-1">Отчество</label>
                    <input type="text" name="middle_name" value="{{ old('middle_name') }}"
                           class="ui-input w-full">
                </div>
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                    <label class="block text-sm text-gray-600 mb-1">Должность</label>
                    <input type="text" name="position" value="{{ old('position') }}"
                           class="ui-input w-full">
                </div>
                <div>
                    <label class="block text-sm text-gray-600 mb-1">Участок / отдел</label>
                    <input type="text" name="department" value="{{ old('department') }}"
                           class="ui-input w-full">
                </div>
            </div>

            <div>
                <label class="block text-sm text-gray-600 mb-1">Учётная запись (логин)</label>
                @php
                    // Пришли со страницы пользователей («нет карточки — создать») — учётка уже выбрана, роль — её текущая
                    $preUser = (string) old('user_id', request('user_id'));
                    $preRole = old('role', $users->firstWhere('id', (int) $preUser)?->role ?? 'executor');
                @endphp
                <select name="user_id" class="ui-input w-full">
                    <option value="">— не привязан —</option>
                    @foreach($users as $u)
                        <option value="{{ $u->id }}" @selected($preUser === (string) $u->id)>
                            {{ $u->name }} ({{ $u->email }})
                        </option>
                    @endforeach
                </select>
                @error('user_id') <div class="text-red-600 text-xs mt-1">{{ $message }}</div> @enderror
                <p class="text-xs text-gray-500 mt-1">
                    Сотрудник без привязки к учётке не появляется в форме записи.
                    Один логин можно привязать только к одному сотруднику.
                </p>
            </div>

            <div>
                <label class="block text-sm text-gray-600 mb-1">Роль</label>
                <select name="role" required class="ui-input w-full">
                    @foreach(\App\Models\User::ROLES as $k => $v)
                        <option value="{{ $k }}" @selected($preRole === $k)>{{ $v }}</option>
                    @endforeach
                </select>
                @error('role') <div class="text-red-600 text-xs mt-1">{{ $message }}</div> @enderror
                <p class="text-xs text-gray-500 mt-1">Права в системе. Привязанная учётная запись получает эту роль.</p>
            </div>

            <div>
                <label class="inline-flex items-center">
                    <input type="hidden" name="is_active" value="0">
                    <input type="checkbox" name="is_active" value="1" @checked(old('is_active', true))
                           class="rounded border-gray-300">
                    <span class="ml-2 text-sm text-gray-700">Активен (участвует в работе)</span>
                </label>
            </div>

            <div class="flex gap-2">
                <button class="ui-btn ui-btn--primary">Сохранить</button>
                <a href="{{ route('employees.index') }}" class="ui-btn ui-btn--ghost">Отмена</a>
            </div>
        </form>
    </div>
</x-app-layout>