<x-app-layout>
    <x-slot name="header">
        <h2>Загрузить файл (прошивку / инструкцию)</h2>
    </x-slot>

    <div class="py-8 max-w-2xl mx-auto px-4 sm:px-6 lg:px-8">
        <form method="POST" action="{{ route('firmware.store') }}" enctype="multipart/form-data"
              class="ui-card p-6 space-y-4">
            @csrf

            <x-flash />

            <div>
                <label class="block text-sm text-gray-600 mb-1">Выберите категорию</label>
                <select name="category_id" id="cat_select" class="ui-input w-full">
                    <option value="">— выберите из списка —</option>
                    @foreach($categories as $c)
                        <option value="{{ $c->id }}" @selected(old('category_id') == $c->id)>{{ $c->title }}</option>
                    @endforeach
                </select>
            </div>

            <div>
                <label class="block text-sm text-gray-600 mb-1">…или создайте новую категорию</label>
                <input name="new_category" id="new_cat_input" value="{{ old('new_category') }}" maxlength="100"
                       class="ui-input w-full" placeholder="Например: Инструкции по настройке">
                <p class="text-xs text-gray-500 mt-1">Если вы впишете новую категорию, список выше будет проигнорирован.</p>
            </div>

            <div class="border-t pt-4">
                <label class="block text-sm text-gray-600 mb-1">Версия</label>
                <input name="version" value="{{ old('version') }}" required maxlength="80"
                       class="ui-input w-full font-mono" placeholder="например 4738 или 1.1.0">
            </div>

            <div>
                <label class="block text-sm text-gray-600 mb-1">Файл (до 500 МБ)</label>
                <input type="file" name="file" required>
            </div>

            <div>
                <label class="block text-sm text-gray-600 mb-1">Описание (опционально)</label>
                <textarea name="notes" rows="3" class="ui-input w-full">{{ old('notes') }}</textarea>
            </div>

            <label class="flex items-center gap-2">
                <input type="checkbox" name="make_actual" value="1" @checked(old('make_actual', true))>
                <span>Сделать актуальной (старая актуальная уйдёт в устаревшие)</span>
            </label>

            <div class="flex gap-2">
                <button class="ui-btn ui-btn--primary">Загрузить</button>
                <a href="{{ route('firmware.index') }}" class="ui-btn ui-btn--ghost">Отмена</a>
            </div>
        </form>
    </div>

    {{-- Небольшой скрипт, чтобы визуально развести выбор и ввод новой категории --}}
    <script>
        document.addEventListener('DOMContentLoaded', function() {
            const select = document.getElementById('cat_select');
            const input  = document.getElementById('new_cat_input');

            select.addEventListener('change', () => {
                if (select.value !== '') input.value = '';
            });

            input.addEventListener('input', () => {
                if (input.value.trim() !== '') select.value = '';
            });
        });
    </script>
</x-app-layout>