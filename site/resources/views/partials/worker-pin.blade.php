{{-- Общее окно ввода ПИН сотрудника: Uti.workerPin.ask(name) — public/js/worker-pin.js. Проверка — на сервере (records.pinCheck). --}}
@once
    <script src="{{ asset('js/worker-pin.js') }}?v={{ filemtime(public_path('js/worker-pin.js')) }}" data-url="{{ route('records.pinCheck') }}"></script>
@endonce
