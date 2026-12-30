<?php

namespace App\Support;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Support\Facades\Schema;
use InvalidArgumentException;

/**
 * Белый список имён колонок для сырого SQL (whereRaw/selectRaw с `колонкой` в тексте запроса).
 * Пропускает только имя из [A-Za-z0-9_], которое реально есть в таблице модели. Сейчас имена берутся
 * из config/sheets.php, а не из запроса, — это страховка, если когда-нибудь придут извне.
 */
final class SqlColumn
{
    /** @var array<string, list<string>> колонки таблиц (на время процесса) */
    private static array $columns = [];

    /** @param class-string<Model>|Model $model */
    public static function of(string|Model $model, string $column): string
    {
        if (! preg_match('/^[A-Za-z_][A-Za-z0-9_]*$/', $column)) {
            throw new InvalidArgumentException("Недопустимое имя колонки: {$column}");
        }
        $table = ($model instanceof Model ? $model : new $model)->getTable();
        if (! in_array($column, self::$columns[$table] ??= Schema::getColumnListing($table), true)
            && ! in_array($column, self::$columns[$table] = Schema::getColumnListing($table), true)) {
            throw new InvalidArgumentException("Нет колонки {$column} в таблице {$table}");
        }

        return $column;
    }
}
