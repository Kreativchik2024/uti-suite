<?php

namespace App\Support;

use App\Models\User;
use Illuminate\Support\Facades\DB;

/** Ссылка на профиль по ФИО исполнителя из записи. Справочник читается один раз за запрос (scoped). */
class PeopleLinks
{
    /** @var array<string, int|null>|null ключ ФИО => id учётной записи; null — таких двое, не угадываем */
    private ?array $map = null;

    public function forName(?string $name): ?string
    {
        $key = WorkerNames::key((string) $name);
        $id = $key === '' ? null : ($this->map()[$key] ?? null);

        return $id ? route('people.show', $id) : null;
    }

    private function map(): array
    {
        if ($this->map !== null) return $this->map;

        $this->map = [];
        $rows = DB::table('employees')->join('users', 'users.id', '=', 'employees.user_id')
            ->where('users.is_active', true)->where('users.role', '!=', 'otk')
            ->get(['users.id', 'employees.short_name', 'employees.last_name', 'employees.first_name', 'employees.middle_name']);
        foreach ($rows as $r) {
            $key = WorkerNames::key(trim((string) $r->short_name) ?: trim("{$r->last_name} {$r->first_name} {$r->middle_name}"));
            if ($key !== '') $this->map[$key] = array_key_exists($key, $this->map) ? null : (int) $r->id;
        }

        return $this->map;
    }

    /** Профиль есть у действующих учёток, кроме представителей ОТК (они на сайт не входят). */
    public static function hasProfile(?User $user): bool
    {
        return $user !== null && $user->is_active && ! $user->isOtk();
    }
}
