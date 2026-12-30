{{--
    Форма ПГП: борт с введённым фюзеляжем уже есть (App\Services\PgpBoardLookup::target).
    Вернулся после ремонта — эта запись станет повторной проверкой; данные борта подставляются в пустые поля
    (data-board-prefill, public/js/record-form.js). Числится в ремонте — запись сохранится с предупреждением; уже сдан — не сохранится.
    $existing — PgpBoardLookup::target(); $isEdit — форма правки другой записи.
--}}
@php $rec = $existing['record']; $returned = $existing['state'] === 'returned'; $repair = $existing['state'] === 'repair'; @endphp
<div class="mb-4 rounded-lg px-4 py-3 text-sm" role="alert"
     style="background: {{ $returned ? 'var(--ui-accent-soft)' : ($repair ? 'var(--ui-warn-soft, var(--ui-surface-2))' : 'var(--ui-bad-soft, var(--ui-surface-2))') }}; color: var(--ui-text); border: 1px solid var(--ui-border)"
     @if(! $existing['blocked'] && ! $isEdit) data-board-prefill='@json($existing['prefill'])' @endif>
    <b>Фюзеляж {{ $rec->fuselage_number }} уже указан в заявках ПГП:</b>
    <ul class="my-2">
        @foreach($existing['matches'] as $match)
            <li>
                <a href="{{ route('records.show', ['pgp', $match->id]) }}" class="underline font-semibold">Открыть запись №{{ $match->id }}</a>
                от {{ $match->record_date?->format('d.m.Y') }} · {{ $match->status ?: 'без статуса' }}
                @if($match->board_number) · борт {{ $match->board_number }} @endif
            </li>
        @endforeach
    </ul>
    @if($existing['blocked'] && auth()->user()->canCreateDuplicateRecords())
        <b>Борт уже сдан.</b> В режиме суперадмина можно добавить новую запись.
    @elseif($isEdit && $existing['blocked'])
        <b>Борт уже сдан.</b> Присвоить этот номер другой записи или повторно сдать борт нельзя.
    @elseif(! $isEdit)
        <b>{{ $returned ? 'Повторная проверка после ремонта.' : ($repair ? 'Борт числится в ремонте.' : 'Новую запись по этому борту сейчас не завести.') }}</b> {{ $existing['text'] }}
    @endif
</div>
