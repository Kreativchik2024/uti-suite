<x-app-layout>
    <x-slot name="header">
        <h2>Нормы за смену</h2>
        <p class="text-sm mt-0.5" style="color: var(--ui-muted)">Сколько изделий один человек делает за рабочий день. По нормам считаются множители ×2, ×3 и КПД</p>
    </x-slot>

    <div class="py-6 max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
        <x-flash />

        <form method="POST" action="{{ route('achievements.norms.save') }}" class="ui-card overflow-hidden">
            @csrf @method('PUT')
            <table class="ui-table">
                <thead><tr><th>Вкладка</th><th class="text-right">Норма, шт.</th></tr></thead>
                <tbody>
                    @foreach($sheets as $slug => $cfg)
                        <tr>
                            <td><label for="norm-{{ $slug }}">{{ $cfg['title'] }}</label></td>
                            <td class="text-right"><input id="norm-{{ $slug }}" type="number" min="0" max="100000" step="1" inputmode="numeric" name="norms[{{ $slug }}]"
                                value="{{ old("norms.$slug", $norms[$slug] ?? '') }}" placeholder="не задана" class="ui-input text-right" style="width: 9rem"></td>
                        </tr>
                    @endforeach
                </tbody>
            </table>
            <div class="p-4 space-y-3" style="border-top: 1px solid var(--ui-border)">
                <p class="text-sm" style="color: var(--ui-muted)">Пустое поле — норма не задана. Если в записи несколько исполнителей, количество делится поровну. Если человек за день работал на разных вкладках, доли норм складываются. Новая норма действует и на последние дни, итог которых ещё не закреплён (3 дня).</p>
                <button class="ui-btn ui-btn--primary">Сохранить</button>
            </div>
        </form>
    </div>
</x-app-layout>
