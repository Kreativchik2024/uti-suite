<?php

namespace App\Http\Controllers\Auth;

use App\Http\Controllers\Controller;
use App\Http\Requests\Auth\LoginRequest;
use App\Models\ActiveWorkerSession;
use App\Support\RecordPeriod;
use Illuminate\Http\RedirectResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Auth;
use Illuminate\View\View;

class AuthenticatedSessionController extends Controller
{
    public function create(): View
    {
        return view('auth.login');
    }

    public function store(LoginRequest $request): RedirectResponse
    {
        // В этом браузере уже открыта чья-то сессия: завершаем её, иначе вход пойдёт под старым логином
        if (Auth::check()) {
            $this->endCurrentSession($request);
        }

        $request->authenticate();

        if (! auth()->user()->is_active || ! auth()->user()->canLogin()) {
            $noLogin = auth()->user()->is_active;
            auth()->logout();
            $request->session()->invalidate();
            $request->session()->regenerateToken();

            return back()->withErrors([
                'email' => $noLogin ? 'Представитель ОТК не входит на сайт — обратитесь к администратору.'
                                    : 'Аккаунт ожидает подтверждения администратором.',
            ])->onlyInput('email');
        }

        $request->session()->regenerate();

        $user = auth()->user();

        // Single session: для executor запоминаем текущую сессию.
        if ($user->isWorker()) {
            $user->forceFill(['session_id' => session()->getId()])->saveQuietly();
        }

        $loginAt = now();
        [$shiftStart, $shiftEnd] = RecordPeriod::currentShift($loginAt);
        if (! $user->last_login_at || $user->last_login_at->lt($shiftStart)) {
            $request->session()->put('timer_intro_until', $shiftEnd->getTimestamp());
        }
        $user->forceFill(['last_login_at' => $loginAt])->saveQuietly();

        // Пересел за другой компьютер — освобождаем «своего» сотрудника от прежних рабочих мест
        if ($user->employee) {
            ActiveWorkerSession::releaseEmployeeElsewhere($user->employee->id, session()->getId());
        }

        // --- АВТОПОДСТАНОВКА ИСПОЛНИТЕЛЯ ---
        // Если к аккаунту привязан сотрудник, ставим его в сессию по умолчанию.
        // При заходе на /workstation/select он уже будет выбран в первом слоте.
        if ($user->employee && $user->employee->short_name) {
            session([
                'workstation_workers' => [$user->employee->short_name],
            ]);
        }

        return redirect()->intended(route('dashboard', absolute: false));
    }

    public function destroy(Request $request): RedirectResponse
    {
        $this->endCurrentSession($request);

        return redirect('/');
    }

    /** Завершить текущую сессию: освободить сотрудника и выйти из аккаунта. */
    private function endCurrentSession(Request $request): void
    {
        $user = $request->user();
        if ($user && $user->isWorker()) {
            $user->forceFill(['session_id' => null])->saveQuietly();
        }
        // Сотрудник свободен — его можно сразу поставить на другое рабочее место
        ActiveWorkerSession::releaseOnLogout($user, $request->session()->getId());

        Auth::guard('web')->logout();

        $request->session()->invalidate();
        $request->session()->regenerateToken();
    }
}
