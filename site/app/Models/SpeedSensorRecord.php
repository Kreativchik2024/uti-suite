<?php

namespace App\Models;

/** Поля дата, исполнители, примечание, код неисправности, автор — в RecordModel. */
class SpeedSensorRecord extends RecordModel
{
    protected $fillable = ['serial_number', 'is_working', 'runs_count'];

    protected $casts = [
        'is_working' => 'string',
        'runs_count' => 'integer',
    ];
}
