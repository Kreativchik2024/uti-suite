<x-app-layout>
    <x-slot name="header">
        <h2>Узлы после ремонта</h2>
        <p class="text-sm" style="color:var(--ui-muted)">Успех подтверждает сдача борта с этим узлом на ПГП.</p>
    </x-slot>
    @push('styles')
        <link rel="stylesheet" href="{{ asset('css/repair-outcomes.css') }}?v={{ filemtime(public_path('css/repair-outcomes.css')) }}">
    @endpush
    @php($known = $counts['ok'] + $counts['bad'])
    <div class="outcomes">
        <div class="outcomes-bar">
            <a href="{{ route('records.index', 'research') }}">← Исследования</a>
            <form method="get" action="{{ route('repair-outcomes.index') }}">
                <input type="hidden" name="status" value="{{ $status }}">
                <input type="search" name="q" value="{{ $q }}" maxlength="120" placeholder="Узел, номер, борт, ремонтник…" aria-label="Поиск по узлам, номерам и ремонтникам">
                <button class="ui-btn ui-btn--primary">Найти</button>
                @if($q !== '')
                    <a href="{{ route('repair-outcomes.index') }}">Сбросить</a>
                @endif
            </form>
        </div>
        <nav aria-label="Результат ремонта">
            @foreach($statuses as $key => $label)
                <a href="{{ route('repair-outcomes.index', ['q' => $q, 'status' => $key]) }}" @if($key === $status) aria-current="page" @endif>
                    {{ $label }} · {{ $counts[$key] }}
                </a>
            @endforeach
        </nav>
        <p>Успешность: <b>{{ $known ? number_format(100 * $counts['ok'] / $known, 1, ',', ' ').'%' : '—' }}</b>
            · {{ $counts['ok'] }} из {{ $known }} с известным исходом. Ожидание и сверка в расчёт не входят.</p>
        <div class="outcomes-grid">
            <div>
                <section aria-label="Список узлов">
                    <div class="outcome-row outcome-head"><span>Узел / серийный номер</span><span>Ремонтник / борт</span><span>Результат</span></div>
                    @forelse($rows as $row)
                        <a class="outcome-row" href="{{ route('repair-outcomes.index', ['q' => $q, 'status' => $status, 'page' => $rows->currentPage(), 'id' => $row->id]) }}#outcome"
                           @if($selected->id === $row->id) aria-current="true" @endif>
                            <span><b>{{ $row->category ?: 'Без категории' }}</b><small>{{ $row->module_serial ?: 'Без номера' }} · №{{ $row->id }}</small></span>
                            <span>{{ $row->names ?: 'Не указан' }}<small>{{ $row->board ? 'Борт № '.$row->board : 'Борт не указан' }}</small></span>
                            <b class="outcome-tag outcome-{{ $row->status }}">{{ $statuses[$row->status] }}</b>
                        </a>
                    @empty
                        <p class="p-4">Узлы не найдены. Проверьте поиск и фильтр.</p>
                    @endforelse
                </section>
                {{ $rows->links() }}
            </div>
            @if($selected)
                @php($research = $history['research'])
                <aside id="outcome">
                    <b class="outcome-tag outcome-{{ $selected->status }}">{{ $statuses[$selected->status] }}</b>
                    <h3>{{ $selected->category }} · {{ $selected->module_serial ?: 'Без номера' }}</h3>
                    <p>Ремонтник: {{ $selected->names ?: 'не указан' }}</p>
                    <ol>
                        <li>
                            <small>{{ $research->record_date->format('d.m.Y') }}</small>
                            <a href="{{ route('records.show', ['research', $research->id]) }}">Исследование №{{ $research->id }}</a>
                            <p>{{ $research->found_defect ?: $research->reported_defect }}</p>
                        </li>
                        @forelse($research->repairItems as $item)
                            <li><small>{{ ($item->repaired_at ?? $item->created_at)?->format('d.m.Y H:i') }}</small>
                                {{ $item->action === 'replacement' ? 'Замена' : 'Ремонт' }}: {{ $item->label }}</li>
                        @empty
                            <li>{{ $research->repair_item ?: 'Подробности ремонта не указаны' }}</li>
                        @endforelse
                        <li>Отправлен на испытания</li>
                        @foreach($history['events'] as $event)
                            <li><small>{{ $event['date'] }}</small>
                                <a href="{{ route('records.show', [$event['slug'], $event['id']]) }}">{{ $event['title'] }} · №{{ $event['id'] }}</a>
                                <p>{{ $event['note'] }}</p></li>
                        @endforeach
                    </ol>
                    <div class="outcome-reason outcome-{{ $selected->status }}">{{ $history['reason'] }}</div>
                </aside>
            @endif
        </div>
    </div>
</x-app-layout>
