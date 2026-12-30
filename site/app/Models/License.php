<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/** Лицензия «УТИ Флешер»: ключ (serial) привязан к коду компьютера. revoked_at — отзыв. */
class License extends Model
{
    protected $fillable = ['serial', 'machine_code', 'modules', 'issued_on', 'until_on', 'revoked_at', 'note'];

    protected function casts(): array
    {
        return [
            'serial' => 'integer',
            'modules' => 'array',
            'issued_on' => 'date',
            'until_on' => 'date',
            'revoked_at' => 'datetime',
        ];
    }
}
