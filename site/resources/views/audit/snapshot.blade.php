<x-app-layout>
    <x-slot name="header">
        <div class="flex items-center gap-3 flex-wrap">
            <a href="{{ route('audit.index') }}" class="ui-btn ui-btn--ghost ui-btn--sm">← Журнал</a>
            <h2>{{ $title }} · снимок удалённой записи №{{ $log->subject_id }}</h2>
        </div>
    </x-slot>

    <div class="py-6 max-w-3xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
        <section class="ui-card p-4 text-sm space-y-1">
            <div style="color: var(--ui-text)">{{ $log->summary }}</div>
            <div style="color: var(--ui-muted)">
                Удалено: {{ $log->created_at?->format('d.m.Y H:i') }} · {{ $log->user_name ?? '—' }}
            </div>
            @if($live)
                <a href="{{ route('records.show', [$log->subject_type, $log->subject_id]) }}" class="ui-audit__link">Запись №{{ $log->subject_id }} существует — открыть</a>
            @endif
        </section>

        <section class="ui-card p-4">
            @if($fields)
                <dl class="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2 text-sm">
                    @foreach($fields as $f)
                        <div>
                            <dt class="ui-table__muted">{{ $f['label'] }}</dt>
                            <dd class="break-words">{{ $f['value'] }}</dd>
                        </div>
                    @endforeach
                </dl>
            @else
                <p class="text-sm" style="color: var(--ui-muted)">Снимок пуст.</p>
            @endif
        </section>
    </div>
</x-app-layout>
