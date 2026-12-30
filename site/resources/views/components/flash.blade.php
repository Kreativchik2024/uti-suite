{{--
    Сообщение «Сохранено / Ошибка» — одно на весь сайт (стили — public/css/interaction.css, .ui-flash).

    <x-flash />                         — session('ok') или session('status'), session('error'), все ошибки проверки
    <x-flash list="first" />          — из ошибок проверки только первая
    <x-flash list="none" />           — ошибки проверки выводит сама форма
    <x-flash list="general" />        — только $errors->first('general')
    <x-flash :keys="['ok']" />          — какие ключи сессии считать «успехом»

    Ссылка на добавленную запись: ->with('ok_link', ['url' => …, 'label' => 'Открыть запись №…']).
    Ничего нет — ничего не выводит (без пустых обёрток).
--}}
@props(['list' => 'all', 'keys' => ['ok', 'status']])
@php
    $okText = null;
    foreach ((array) $keys as $k) {
        $v = session($k);
        if (is_string($v) && $v !== '') { $okText = $v; break; }
    }
    $okLink = $okText ? session('ok_link') : null;
    // не «errors=»: $errors — общая сумка ошибок Laravel (приходит в компонент сама)
    $errors = $errors ?? null;
    $bag = $errors instanceof \Illuminate\Support\ViewErrorBag ? $errors : new \Illuminate\Support\ViewErrorBag;
    $errorText = session('error');
    $errorList = match ($list) {
        'all'     => $bag->all(),
        'first'   => $bag->any() ? [$bag->first()] : [],
        'general' => $bag->has('general') ? [$bag->first('general')] : [],
        default   => [],
    };
    if (is_string($errorText) && $errorText !== '') {
        $errorList = array_values(array_unique(array_merge([$errorText], $errorList)));
    }
@endphp
@if($okText)
    <div {{ $attributes->merge(['class' => 'ui-flash ui-flash--ok', 'role' => 'status']) }}>
        <svg class="ui-flash__icon" aria-hidden="true" fill="currentColor" viewBox="0 0 20 20"><path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd"/></svg>
        <div class="ui-flash__body">
            {{ $okText }}
            @if(is_array($okLink) && !empty($okLink['url']))
                <a href="{{ $okLink['url'] }}" class="ui-flash__link">{{ $okLink['label'] ?? 'Открыть' }} →</a>
            @endif
        </div>
    </div>
@endif
@if($errorList)
    <div {{ $attributes->merge(['class' => 'ui-flash ui-flash--error', 'role' => 'alert']) }}>
        <svg class="ui-flash__icon" aria-hidden="true" fill="currentColor" viewBox="0 0 20 20"><path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z" clip-rule="evenodd"/></svg>
        <div class="ui-flash__body">
            @if(count($errorList) === 1)
                {{ $errorList[0] }}
            @else
                <ul>@foreach($errorList as $e)<li>{{ $e }}</li>@endforeach</ul>
            @endif
        </div>
    </div>
@endif
