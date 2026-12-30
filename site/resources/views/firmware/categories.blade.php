<x-app-layout>
    <x-slot name="header">
        <div class="page-head">
            <h2>Категории прошивок</h2>
            <a href="{{ route('firmware.index') }}" class="ui-btn ui-btn--ghost">← К прошивкам</a>
        </div>
    </x-slot>

    <div class="py-8 max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
        <x-flash />

        <form method="POST" action="{{ route('firmware.categories.store') }}"
              class="firmware-cat-form ui-card p-4">
            @csrf
            <input name="title" placeholder="Название" required class="tap-44 ui-input cat-title">
            <input name="slug" placeholder="slug (латиница, опц.)" class="tap-44 ui-input">
            <button class="tap-44 ui-btn ui-btn--primary">Добавить</button>
        </form>

        <div class="ui-card overflow-x-auto table-scroll">
            <table class="ui-table">
                <thead>
                <tr>
                    <th>Slug</th>
                    <th>Название</th>
                    <th>Системная</th>
                    <th>Версий</th>
                    <th>Действия</th>
                </tr>
                </thead>
                <tbody>
                @foreach($categories as $c)
                    <tr>
                        <td class="font-mono">{{ $c->slug }}</td>
                        <td>{{ $c->title }}</td>
                        <td>{{ $c->is_system ? 'да' : 'нет' }}</td>
                        <td>{{ $c->versions()->count() }}</td>
                        <td>
                            @unless($c->is_system)
                                <form method="POST" action="{{ route('firmware.categories.destroy', $c) }}"
                                      class="inline" data-confirm="Удалить категорию?" data-confirm-object="{{ $c->title }}">
                                    @csrf @method('DELETE')
                                    <button class="ui-btn ui-btn--danger ui-btn--sm">Удалить</button>
                                </form>
                            @endunless
                        </td>
                    </tr>
                @endforeach
                </tbody>
            </table>
        </div>
    </div>
</x-app-layout>