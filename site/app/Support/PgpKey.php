<?php

declare(strict_types=1);

namespace App\Support;

use Illuminate\Support\Facades\Schema;

enum PgpKey: string
{
    case Fuselage = 'fuselage_number';
    case Frame = 'frame_serial';

    public function sql(string $alias): string
    {
        $column = match ($this) {
            self::Fuselage => 'fuselage_norm',
            self::Frame => 'frame_serial_norm',
        };

        // Локальные базы и SQLite из миграций могут не иметь вычисляемых столбцов.
        $columns = once(static fn () => Schema::getColumnListing('pgp_records'));

        return in_array($column, $columns, true)
            ? "`$alias`.`$column`"
            : "REPLACE(`$alias`.`{$this->value}`, ' ', '')";
    }
}
