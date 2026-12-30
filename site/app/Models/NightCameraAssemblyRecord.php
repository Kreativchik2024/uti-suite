<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Relations\HasMany;

class NightCameraAssemblyRecord extends RecordModel
{
    protected $fillable = [
        'record_date', 'camera_serial', 'thermal_serial', 'qty', 'flashed_with_day',
        'worker1', 'worker2', 'worker3', 'worker4', 'worker5',
        'notes', 'fault_code', 'created_by', 'updated_by',
    ];

    protected $casts = [
        'record_date' => 'date',
        'qty' => 'integer',
        'flashed_with_day' => 'boolean',
    ];

    /** Кронштейны, в которые поставили эту камеру (по № камеры). */
    public function brackets(): HasMany
    {
        return $this->hasMany(CameraBracketRecord::class, 'camera_serial', 'camera_serial');
    }
}
