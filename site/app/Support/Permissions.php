<?php

namespace App\Support;

use App\Models\User;
use Illuminate\Support\Facades\Gate;

/**
 * Права ролей — в одном месте.
 *
 * Каждое право = список ролей, которым оно разрешено. Права регистрируются как Gate
 * (AppServiceProvider), поэтому в коде: $user->can('records.export'), Gate::allows(...),
 * в шаблонах: @can('records.export'). Без Gate — Permissions::allows($user, 'records.export').
 *
 * Маршруты по-прежнему защищены middleware role:… (routes/web/*.php) — списки ролей там
 * совпадают с правами ниже; это проверяет тест PermissionsTest.
 */
final class Permissions
{
    public const MAP = [
        // Управление контентом и чужими записями: новости, прошивки, удаление/правка записей, закрепы в чате
        'content.manage'      => ['admin', 'master'],
        // Пользователи, участки, системные разделы, игры (вкл./выкл.), новости для всех участков
        'admin'               => ['admin'],
        // Статистика по исполнителям, зоны 1/2/4/5 по людям, сводка по технологам, отчёты мастера
        'stats.workers'       => ['admin', 'master'],
        // Статистика по технологам, выгрузка списка записей, журнал брака, зона 8
        'stats.technologists' => ['admin', 'master', 'technologist'],
        'records.export'      => ['admin', 'master', 'technologist'],
        'defects.view'        => ['admin', 'master', 'technologist'],
        // Журнал изменений борта / модуля на карточке записи
        'board.changes'       => ['admin', 'master', 'technologist'],
        // Пометка технолога ПГП
        'records.tech'        => ['technologist'],
        // Исследования: статус и ремонт/замена — ремонтник; акт на замену — технолог (и мастер, админ)
        'research.repair'     => ['repair', 'master', 'admin'],
        'research.act'        => ['technologist', 'master', 'admin'],
    ];

    /** Роли, которым разрешено право (пустой список — неизвестное право). */
    public static function roles(string $ability): array
    {
        return self::MAP[$ability] ?? [];
    }

    public static function allows(?User $user, string $ability): bool
    {
        return $user !== null && in_array($user->role, self::roles($ability), true);
    }

    /** Регистрирует все права как Gate (вызов из AppServiceProvider::boot). */
    public static function register(): void
    {
        foreach (array_keys(self::MAP) as $ability) {
            Gate::define($ability, fn (User $user) => self::allows($user, $ability));
        }
    }
}
