<x-app-layout>
    <x-slot name="header">
        <div class="flex items-center gap-3.5">
            <span class="ui-icon-tile">
                <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4"/></svg>
            </span>
            <div>
                <h2>Журнал брака</h2>
                <p class="text-sm mt-0.5" style="color: var(--ui-muted)">Бракованные борта ПГП · учёт с {{ $since->format('d.m.Y') }}</p>
            </div>
        </div>
    </x-slot>

    @php
        $num = fn ($n) => number_format((int) $n, 0, ',', ' ');
        $periodWord = ['repair' => 'поступило в ремонт', 'retest' => 'поступило повторно на испытание', 'scrapped' => 'списано'];
        $fmt = fn ($dt) => $dt?->format('d.m.Y H:i') ?? '—';
    @endphp

    <div class="space-y-5">
        {{-- Период статистики --}}
        <form method="GET" class="ui-card p-4 flex flex-wrap gap-3 items-end">
            <input type="hidden" name="status" value="{{ $status }}">
            @if($q !== '')<input type="hidden" name="q" value="{{ $q }}">@endif
            <label class="block"><span class="ui-label">С</span><input type="date" name="from" value="{{ $from->format('Y-m-d') }}" min="{{ $since->format('Y-m-d') }}" class="ui-input"></label>
            <label class="block"><span class="ui-label">По</span><input type="date" name="to" value="{{ $to->format('Y-m-d') }}" class="ui-input"></label>
            <button class="ui-btn ui-btn--primary">Показать</button>
            <a href="{{ route('defect-boards.export', ['from' => $from->format('Y-m-d'), 'to' => $to->format('Y-m-d')]) }}"
               class="ui-btn ui-btn--ghost ml-auto" title="Сводка и борта каждой графы за выбранный период">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4"/></svg>
                Выгрузить в Excel
            </a>
        </form>

        {{-- Статистика за период --}}
        <section>
            <p class="text-sm mb-2" style="color: var(--ui-muted)">За период {{ $from->format('d.m.Y') }} — {{ $to->format('d.m.Y') }}</p>
            <div class="grid gap-3 sm:grid-cols-3">
                @foreach(\App\Models\DefectBoard::STATUSES as $key => $s)
                    <div class="ui-card p-4" data-stat="{{ $key }}">
                        <div class="flex items-center gap-2 text-sm" style="color: var(--ui-muted)">
                            <span class="ui-pill ui-pill--{{ $s['tone'] }}"><span class="ui-pill__dot" aria-hidden="true"></span>{{ $s['label'] }}</span>
                        </div>
                        @php
                            // «В ремонте»: крупно — сколько сейчас в ремонте, мелко — сколько поступило за период; остальные графы — наоборот
                            $nowFirst = $key === 'repair';
                            $big   = $nowFirst ? $stats['now'][$key] : $stats['period'][$key];
                            $small = $nowFirst ? "{$periodWord[$key]} за период: " . $num($stats['period'][$key])
                                               : "{$periodWord[$key]} · сейчас в графе: " . $num($stats['now'][$key]);
                            $listUrl = route('defect-boards.index', array_filter(['status' => $key, 'from' => $from->format('Y-m-d'), 'to' => $to->format('Y-m-d'), 'q' => $q])) . '#journal';
                        @endphp
                        <a href="{{ $listUrl }}" class="block text-3xl font-semibold mt-2 tabular-nums" style="color: inherit"
                           data-stat-link title="Открыть список: {{ $s['label'] }}">{{ $num($big) }}</a>
                        <div class="text-xs mt-1" style="color: var(--ui-muted)">{{ $small }}</div>
                    </div>
                @endforeach
            </div>
        </section>

        {{-- Графы журнала --}}
        <section id="journal" class="ui-card overflow-hidden" style="scroll-margin-top: 5rem">
            <div class="p-4 flex flex-wrap items-center justify-between gap-3">
                <nav class="ui-segment" aria-label="Графа журнала">
                    @foreach(\App\Models\DefectBoard::STATUSES as $key => $s)
                        <a href="{{ route('defect-boards.index', array_filter(['status' => $key, 'from' => $from->format('Y-m-d'), 'to' => $to->format('Y-m-d'), 'q' => $q])) }}"
                           class="ui-segment__item {{ $status === $key ? 'ui-segment__item--active' : '' }}">{{ $s['label'] }} ({{ $num($stats['now'][$key]) }})</a>
                    @endforeach
                </nav>
                <form method="GET" class="flex gap-2">
                    <input type="hidden" name="status" value="{{ $status }}">
                    <input type="hidden" name="from" value="{{ $from->format('Y-m-d') }}">
                    <input type="hidden" name="to" value="{{ $to->format('Y-m-d') }}">
                    <input type="search" name="q" value="{{ $q }}" placeholder="Борт, фюзеляж или код" class="ui-input">
                    <button class="ui-btn ui-btn--ghost">Найти</button>
                </form>
            </div>

            @if($rows->isEmpty())
                <div class="p-8 text-center" style="color: var(--ui-muted)">В этой графе бортов нет.</div>
            @else
                <div class="overflow-x-auto">
                    <table class="ui-table">
                        <thead>
                            <tr>
                                <th>Борт</th>
                                <th>Фюзеляж</th>
                                <th>Код неиспр.</th>
                                <th>Причина брака</th>
                                <th>Брак</th>
                                @if($status !== 'repair')<th>На испытании</th>@endif
                                @if($status === 'scrapped')<th>Списан</th>@endif
                                <th class="text-right">Действия</th>
                            </tr>
                        </thead>
                        <tbody>
                            @foreach($rows as $row)
                                @php $cardUrl = route('records.show', ['pgp', $row->pgp_record_id]); @endphp
                                {{-- Клик по строке (кроме кнопок, ссылок и полей) открывает карточку борта: data-href, public/js/interaction.js --}}
                                <tr class="hover:bg-black/5 dark:hover:bg-white/5" title="Открыть карточку борта"
                                    data-href="{{ $cardUrl }}">
                                    <td>
                                        <a href="{{ $cardUrl }}" class="font-medium underline underline-offset-2" style="color: var(--ui-accent-text)">{{ $row->board_number ?: '—' }}</a>
                                        @if($row->board_type)<div class="text-xs" style="color: var(--ui-muted)">{{ $row->board_type }}</div>@endif
                                    </td>
                                    <td>@if($row->fuselage_number)<a href="{{ $cardUrl }}" class="underline underline-offset-2" style="color: var(--ui-accent-text)">{{ $row->fuselage_number }}</a>@else — @endif</td>
                                    <td class="whitespace-nowrap">
                                        @if($row->fault_code)
                                            <x-fault-code :code="$row->fault_code" class="font-semibold" style="color: var(--ui-bad)" />
                                        @else — @endif
                                    </td>
                                    <td class="max-w-xs">{{ \Illuminate\Support\Str::limit((string) $row->defect_reason, 120) ?: '—' }}</td>
                                    <td class="whitespace-nowrap">{{ $fmt($row->defect_at) }}</td>
                                    @if($status !== 'repair')<td class="whitespace-nowrap">{{ $fmt($row->retest_at) }}</td>@endif
                                    @if($status === 'scrapped')
                                        <td>
                                            <div class="whitespace-nowrap">{{ $fmt($row->scrapped_at) }}</div>
                                            <div class="text-xs" style="color: var(--ui-muted)">{{ $row->scrapper?->name }}@if($row->scrap_reason) · {{ $row->scrap_reason }}@endif</div>
                                        </td>
                                    @endif
                                    <td class="text-right whitespace-nowrap">
                                        @if($row->research_record_id)
                                            <a href="{{ route('records.show', ['research', $row->research_record_id]) }}" class="ui-btn ui-btn--ghost ui-btn--sm">Исследование</a>
                                        @endif
                                        @if($status === 'scrapped')
                                            <form method="POST" action="{{ route('defect-boards.restore', $row) }}" class="inline">
                                                @csrf
                                                <button class="ui-btn ui-btn--ghost ui-btn--sm">Отменить списание</button>
                                            </form>
                                        @else
                                            <form method="POST" action="{{ route('defect-boards.scrap', $row) }}" class="inline-flex gap-2"
                                                  data-confirm="Списать борт?" data-confirm-object="{{ $row->board_number }}" data-confirm-title="Списание борта" data-confirm-ok="Списать">
                                                @csrf
                                                <input type="text" name="scrap_reason" maxlength="500" placeholder="Причина списания" class="ui-input w-44 py-1 text-sm">
                                                <button class="ui-btn ui-btn--ghost ui-btn--sm" style="color: var(--ui-bad, #dc2626)">Списать</button>
                                            </form>
                                        @endif
                                    </td>
                                </tr>
                            @endforeach
                        </tbody>
                    </table>
                </div>
                @if($rows->hasPages())<div class="p-4">{{ $rows->links() }}</div>@endif
            @endif
        </section>
    </div>
</x-app-layout>
