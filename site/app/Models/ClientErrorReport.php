<?php

declare(strict_types=1);

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

class ClientErrorReport extends Model
{
    protected $fillable = [
        'uuid', 'license_serial', 'machine_code', 'client_version', 'section', 'exception_type',
        'message', 'traceback', 'context', 'occurred_at',
    ];

    protected function casts(): array
    {
        return [
            'context' => 'array',
            'occurred_at' => 'datetime',
        ];
    }
}
