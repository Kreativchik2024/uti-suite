<x-app-layout>
    <x-slot name="header">
        <div class="flex items-center gap-3.5">
            <span class="ui-icon-tile">
                <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 9a2 2 0 012-2h.93a2 2 0 001.664-.89l.812-1.22A2 2 0 0110.07 4h3.86a2 2 0 011.664.89l.812 1.22A2 2 0 0018.07 7H19a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V9z"/><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 13a3 3 0 11-6 0 3 3 0 016 0z"/></svg>
            </span>
            <div>
                <h2>Профиль камер</h2>
                <p class="text-sm mt-0.5" style="color: var(--ui-muted)">Прошивки дневной камеры и тепловизора, конфигурация и параметры — общие для всех флешеров камер (УТИ Флешер → Камера)</p>
            </div>
        </div>
    </x-slot>

    <div class="py-6 max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 space-y-4">
        <x-flash />

        {{-- файлы: по каждому виду — загрузка с кнопки и выбор рабочего --}}
        @foreach($kinds as $kind => $k)
            <div class="ui-card p-4 space-y-3">
                <div class="flex flex-wrap items-center justify-between gap-2">
                    <div class="font-semibold">{{ $k['label'] }} <span class="font-mono text-sm" style="color: var(--ui-muted)">.{{ implode(' / .', $k['ext']) }}</span></div>
                    <form method="POST" action="{{ route('camera-profile.upload', $kind) }}" enctype="multipart/form-data" class="flex flex-wrap items-center gap-3">
                        @csrf
                        <input type="file" name="file" id="file-{{ $kind }}" accept="{{ collect($k['ext'])->map(fn ($e) => '.' . $e)->implode(',') }}"
                               class="hidden" onchange="this.form.submit(); this.closest('form').querySelector('button').disabled = true; this.closest('form').querySelector('button').textContent = 'Загрузка…'">
                        <label class="text-sm flex items-center gap-1.5"><input type="checkbox" name="make_active" value="1" checked> сделать рабочим</label>
                        <button type="button" class="ui-btn ui-btn--primary ui-btn--sm" onclick="document.getElementById('file-{{ $kind }}').click()">Загрузить файл…</button>
                    </form>
                </div>
                @if($k['max_mb'] > $limit_mb)
                    <p class="text-xs" style="color: var(--ui-muted)">Сервер принимает файлы до {{ $limit_mb }} МБ (upload_max_filesize / post_max_size PHP и client_max_body_size nginx) — прошивка дневной камеры ~65 МБ.</p>
                @endif
                <table class="ui-table">
                    <thead><tr><th>Файл</th><th style="width: 110px">Размер</th><th style="width: 140px">Загружен</th><th style="width: 220px"></th></tr></thead>
                    <tbody>
                        @forelse($files[$kind] as $f)
                            <tr>
                                <td>
                                    <a href="{{ route('camera-profile.download', [$kind, $f['name']]) }}" class="font-mono text-sm break-all">{{ $f['name'] }}</a>
                                    @if($f['active'])<span class="ui-badge-warn" style="background: rgba(34,197,94,.15); color: var(--ui-good)">рабочий</span>@endif
                                </td>
                                <td class="font-mono text-sm">{{ number_format($f['size'] / 1048576, 1, ',', ' ') }} МБ</td>
                                <td style="color: var(--ui-muted)">{{ date('d.m.Y H:i', $f['mtime']) }}</td>
                                <td class="text-right whitespace-nowrap">
                                    @unless($f['active'])
                                        <form method="POST" action="{{ route('camera-profile.activate', [$kind, $f['name']]) }}" class="inline">@csrf
                                            <button class="ui-btn ui-btn--ghost ui-btn--sm">Сделать рабочим</button></form>
                                    @endunless
                                    <form method="POST" action="{{ route('camera-profile.destroy', [$kind, $f['name']]) }}" class="inline" data-confirm="Удалить файл?" data-confirm-object="{{ $f['name'] }}">
                                        @csrf @method('DELETE')
                                        <button class="ui-btn ui-btn--ghost ui-btn--sm" style="color: var(--ui-bad)" aria-label="Удалить">✕</button>
                                    </form>
                                </td>
                            </tr>
                        @empty
                            <tr><td colspan="4" class="text-center py-4" style="color: var(--ui-muted)">Файлов нет — флешеры берут свой локальный файл</td></tr>
                        @endforelse
                    </tbody>
                </table>
            </div>
        @endforeach

        {{-- параметры --}}
        <form method="POST" action="{{ route('camera-profile.params') }}" class="ui-card p-4 space-y-4">
            @csrf
            <div class="flex items-center justify-between">
                <div class="font-semibold">Параметры прошивки</div>
                @if($settings['saved'] && $settings['updated_at'])
                    <div class="text-xs" style="color: var(--ui-muted)">изменено {{ \Carbon\Carbon::parse($settings['updated_at'])->format('d.m.Y H:i') }}{{ $settings['updated_by'] ? ' · ' . $settings['updated_by'] : '' }}</div>
                @endif
            </div>
            @unless($settings['saved'])
                <p class="text-sm" style="color: var(--ui-muted)">Ещё не сохранялись — флешеры работают по своим настройкам. После «Сохранить» значения отсюда главнее локальных.</p>
            @endunless
            @foreach($groups as $title => $params)
                <div>
                    <div class="text-sm font-semibold mb-2" style="color: var(--ui-muted)">{{ $title }}</div>
                    <div class="grid gap-3 sm:grid-cols-2">
                        @foreach($params as $key => $p)
                            @php $val = old($key, $settings['params'][$key]); @endphp
                            @if($p['type'] === 'bool')
                                <label class="text-sm flex items-center gap-2">
                                    <input type="hidden" name="{{ $key }}" value="0">
                                    <input type="checkbox" name="{{ $key }}" value="1" @checked($val)> {{ $p['label'] }}
                                </label>
                            @else
                                <label class="text-sm">{{ $p['label'] }}
                                    <input name="{{ $key }}" value="{{ $val }}" class="ui-input mt-1 w-full font-mono"
                                           @if($p['type'] !== 'str') inputmode="decimal" @endif>
                                </label>
                            @endif
                        @endforeach
                    </div>
                </div>
            @endforeach
            <button class="ui-btn ui-btn--primary">Сохранить</button>
        </form>

        {{-- история изменений --}}
        <section class="ui-card overflow-hidden">
            <div class="px-4 pt-4 font-semibold">История изменений</div>
            <div class="px-1 pb-2">
                @forelse($history as $log)
                    <div class="ui-audit ui-audit--compact">
                        <div class="ui-audit__head">
                            <span class="ui-audit__badge ui-audit__badge--{{ $log->action }}">{{ $log->actionLabel() }}</span>
                            <span class="text-sm">{{ $log->summary }}</span>
                        </div>
                        <div class="ui-audit__meta">
                            <span>{{ $log->created_at->format('d.m.Y H:i') }}</span>
                            <span>{{ $log->user_name }}</span>
                        </div>
                        @if($log->action === 'updated' && $log->changes)
                            @include('audit._changes', ['log' => $log, 'labels' => $labels])
                        @endif
                    </div>
                @empty
                    <p class="px-3 py-3 text-sm" style="color: var(--ui-muted)">Изменений пока не было.</p>
                @endforelse
            </div>
        </section>
    </div>
</x-app-layout>
