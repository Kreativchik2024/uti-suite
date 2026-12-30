@php($timerState = app(\App\Services\SiteTimer::class)->state())
@php($minutesLeft = (int) ceil($timerState['remaining'] / 60000))
<div id="site-timer" data-state="{{ json_encode($timerState) }}" data-url="{{ route('site-timer.show') }}"
     @if(!$user->isAdmin() && !$timerState['ends_at']) hidden @endif>
    <div class="site-clock" role="timer" aria-label="Осталось до окончания">
        <span data-clock-label @if($minutesLeft) hidden @endif>{{ $timerState['ends_at'] ? 'Время вышло' : 'Задать таймер' }}</span>
        <span data-digits @if(!$minutesLeft) hidden @endif>
            @foreach(['дн' => intdiv($minutesLeft, 1440), 'ч' => intdiv($minutesLeft % 1440, 60), 'мин' => $minutesLeft % 60] as $unit => $number)
                <span><b>{{ sprintf('%02d', $number) }}</b><small>{{ $unit }}</small></span>
            @endforeach
        </span>
    </div>
    @if(!request()->ajax() && session()->pull('timer_intro_until', 0) > now()->timestamp && $minutesLeft)
        <dialog id="timer-intro" aria-labelledby="timer-intro-heading">
            <div>
                <h2 id="timer-intro-heading">ОСТАЛОСЬ</h2>
                <div class="timer-intro-values">
                    <span><b></b>дней</span>
                    <span><b></b>часов</span>
                    <span><b></b>минут</span>
                </div>
            </div>
        </dialog>
    @endif
    @if($user->isAdmin())
        <button type="button" data-open aria-haspopup="dialog" aria-controls="timer-controls" aria-label="Настроить общий таймер" title="Настроить общий таймер"></button>
        <dialog id="timer-controls" aria-labelledby="timer-heading">
            <form method="post" action="{{ route('site-timer.update') }}">
                @csrf
                <div class="timer-heading">
                    <h2 id="timer-heading">Общий таймер</h2>
                    <button type="button" class="ui-iconbtn" aria-label="Закрыть" data-close>×</button>
                </div>
                <p>Все вошедшие пользователи увидят, сколько дней, часов и минут осталось.</p>
                <label>Дата и время окончания
                    <input type="datetime-local" name="ends_at" required value="{{ $timerState['ends_at'] }}">
                </label>
                <p>Время сайта: {{ config('app.timezone') === 'Europe/Moscow' ? 'Москва (МСК)' : config('app.timezone') }}</p>
                <p role="alert" hidden></p>
                <div class="timer-actions">
                    <button type="submit" class="ui-btn ui-btn--primary" name="action" value="set">Сохранить</button>
                    <button type="submit" class="ui-btn ui-btn--ghost" name="action" value="reset" formnovalidate>Выключить</button>
                </div>
            </form>
        </dialog>
    @endif
</div>
