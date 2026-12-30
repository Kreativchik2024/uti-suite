{{-- Сводка ошибок вверху формы записи: что не так и ссылка к полю (public/js/workflow.js, data-focus-field).
     Под каждым полем ошибка по-прежнему выводится отдельно. --}}
@if($errors->any())
    @php
        $errFields = collect($errors->getMessages())->map(fn ($m) => $m[0] ?? '')->filter();
    @endphp
    <div class="ui-flash ui-flash--error ui-errsum" role="alert" tabindex="-1" id="form-errors">
        <svg class="ui-flash__icon" aria-hidden="true" fill="currentColor" viewBox="0 0 20 20"><path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z" clip-rule="evenodd"/></svg>
        <div class="ui-flash__body">
            @if($errFields->count() === 1 && $errFields->keys()->first() === 'general')
                {{ $errFields->first() }}
            @else
                <p class="ui-errsum__title">Запись не сохранена — исправьте {{ $errFields->count() === 1 ? 'поле' : 'поля' }}:</p>
                <ul>
                    @foreach($errFields as $field => $message)
                        <li>
                            @if($field === 'general')
                                {{ $message }}
                            @else
                                <a href="#form-errors" data-focus-field="{{ \Illuminate\Support\Str::before((string) $field, '.') }}">{{ $message }}</a>
                            @endif
                        </li>
                    @endforeach
                </ul>
            @endif
        </div>
    </div>
@endif
