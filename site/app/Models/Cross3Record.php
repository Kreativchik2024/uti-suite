<?php

namespace App\Models;


class Cross3Record extends RecordModel
{
    protected $fillable = [
        'record_date',
        'serial_number',
        'pc_version',
        'ahrs',
        'compass_version',
        'flight_controller_status', 'pcb_status', 'mini_pc_status', 'compass_status', 'radio_status',
        'notes',
        'status',
        'fault_code',
        'worker1', 'worker2', 'worker3', 'worker4', 'worker5',
        'created_by', 'updated_by',
    ];

    protected function casts(): array
    {
        return [
            'record_date' => 'date',
        ];
    }

    protected static function booted(): void
    {
        parent::booted();   // сначала код неисправности → «Неисправен»

        // Статус «Исправен» — все узлы «Работает» (как в форме; и при импорте, и при правке в обход формы)
        static::saving(function (self $r) {
            $sp = config('sheets.map.cross3.status_parts');
            if (! $sp || $r->{$sp['field']} !== $sp['good']) return;
            foreach ($sp['parts'] as $p) $r->{$p} = $sp['ok'];
        });
    }
}
