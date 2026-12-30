<x-app-layout>
    <x-slot name="header">
        <div class="flex items-center gap-3.5">
            <span class="ui-icon-tile">
                <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"/></svg>
            </span>
            <div>
                <h2>Ошибки флешеров</h2>
                <p class="text-sm mt-0.5" style="color: var(--ui-muted)">Отчёты рабочих станций · версия, раздел и стек вызовов</p>
            </div>
        </div>
    </x-slot>

    <div class="py-6 max-w-6xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
        <div class="flex flex-wrap items-center gap-2">
            <a href="{{ route('system.index') }}" class="ui-btn ui-btn--ghost ui-btn--sm">← Состояние сервера</a>
            <a href="{{ route('system.errors') }}" class="ui-btn ui-btn--ghost ui-btn--sm">Ошибки сайта</a>
            <span class="ml-auto text-sm" style="color: var(--ui-muted)">Всего отчётов: <strong style="color: var(--ui-text)">{{ $reports->total() }}</strong></span>
        </div>

        <form method="get" class="ui-card flex flex-wrap items-end gap-3 p-4">
            <label class="text-sm">Раздел
                <select name="section" class="ui-input mt-1">
                    <option value="">Все</option>
                    @foreach($sections as $item)<option value="{{ $item }}" @selected($section === $item)>{{ $item }}</option>@endforeach
                </select>
            </label>
            <label class="text-sm">Версия
                <select name="version" class="ui-input mt-1">
                    <option value="">Все</option>
                    @foreach($versions as $item)<option value="{{ $item }}" @selected($version === $item)>{{ $item }}</option>@endforeach
                </select>
            </label>
            <button class="ui-btn ui-btn--primary ui-btn--sm">Показать</button>
            @if($section !== '' || $version !== '')<a href="{{ route('system.client-errors') }}" class="ui-btn ui-btn--ghost ui-btn--sm">Сбросить</a>@endif
        </form>

        @forelse($reports as $report)
            <details class="ui-card ui-errlog">
                <summary class="ui-errlog__head">
                    <span class="min-w-0 flex-1">
                        <span class="ui-errlog__msg">{{ $report->exception_type }}: {{ $report->message }}</span>
                        <span class="ui-errlog__meta">
                            <span>{{ $report->occurred_at->format('d.m.Y H:i:s') }}</span>
                            <span>раздел: {{ $report->section }}</span>
                            <span>версия: {{ $report->client_version }}</span>
                            <span>ПК: {{ $report->machine_code }}</span>
                        </span>
                    </span>
                    <svg class="ui-errlog__chev w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 9l-7 7-7-7"/></svg>
                </summary>
                <div class="ui-errlog__body">
                    @if($report->context)
                        <div class="mb-2" style="color: var(--ui-muted)">
                            {{ $report->context['os'] ?? '' }} · Python {{ $report->context['python'] ?? '—' }} · поток {{ $report->context['thread'] ?? '—' }}
                        </div>
                    @endif
                    <pre class="ui-errlog__trace">{{ $report->traceback }}</pre>
                </div>
            </details>
        @empty
            <div class="ui-card p-10 text-center">
                <div class="text-lg font-semibold" style="color: var(--ui-good)">Ошибок нет</div>
                <p class="text-sm mt-1" style="color: var(--ui-muted)">Отчёты появятся здесь автоматически после сбоя во флешере</p>
            </div>
        @endforelse
        {{ $reports->links() }}
    </div>
</x-app-layout>
