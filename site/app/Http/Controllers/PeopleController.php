<?php

namespace App\Http\Controllers;

use App\Models\Achievement;
use App\Models\User;
use App\Support\PeopleLinks;

/** Профиль сотрудника: видят все вошедшие. Из достижений — только выставленные им самим. */
class PeopleController extends Controller
{
    public function show(User $user)
    {
        abort_unless(PeopleLinks::hasProfile($user), 404);
        $employee = $user->employee;

        return view('people.show', [
            'person'   => $user,
            'employee' => $employee,
            'name'     => $employee ? (trim("{$employee->last_name} {$employee->first_name} {$employee->middle_name}") ?: $user->name) : $user->name,
            'sections' => $user->sections()->active()->ordered()->pluck('name'),
            'badges'   => $employee
                ? AchievementController::collapse(Achievement::query()->shown()->where('employee_id', $employee->id)
                    ->orderBy('level')->orderByDesc('period_start')->get())
                : collect(),
            'mine'     => $user->id === auth()->id(),
        ]);
    }
}
