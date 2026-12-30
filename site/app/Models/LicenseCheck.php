<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/** Проверка лицензии программой на станции. */
class LicenseCheck extends Model
{
    public $timestamps = false;

    protected $fillable = ['serial', 'machine_code', 'client_version', 'ip', 'checked_at'];

    protected function casts(): array
    {
        return ['serial' => 'integer', 'checked_at' => 'datetime'];
    }
}
