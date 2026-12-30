<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/** Норма за рабочий день на человека по вкладке учёта. Нет строки — норма не задана. */
class AchievementNorm extends Model
{
    protected $fillable = ['sheet', 'norm', 'updated_by'];

    protected $casts = ['norm' => 'integer'];

    /** @return array<string, int> вкладка => норма */
    public static function map(): array
    {
        return static::query()->where('norm', '>', 0)->pluck('norm', 'sheet')->map(fn ($n) => (int) $n)->all();
    }
}
