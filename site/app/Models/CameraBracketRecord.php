<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Relations\HasMany;
use Illuminate\Database\Eloquent\Relations\HasOne;

class CameraBracketRecord extends RecordModel
{
    protected $fillable = [
        'record_date',
        'serial_number',
        'camera_serial',
        'thermal_serial',
        'assembled_by',
        'flash_worker', 'flash_record_date', 'flash_health', 'flash_status_text',
        'camera_status',
        'night_camera_status',
        'speed_sensor_status',
        // 'barometer_status',   // ← убрано, переехало в Cross3Record
        'suspension_status',
        'notes',
        'comments',
        'fault_code',
        'worker1', 'worker2', 'worker3', 'worker4', 'worker5',
        'created_by', 'updated_by',
    ];

    protected function casts(): array
    {
        return [
            'record_date' => 'date',
            'flash_record_date' => 'date',
        ];
    }

    /**
     * Прошивка камеры: последняя запись «Ночная камера в сборе с дневной» с тем же № камеры
     * (флешер вносит её после прошивки, считыватель кронштейна — № камеры).
     */
    public function cameraFlash(): HasOne
    {
        return $this->hasOne(NightCameraAssemblyRecord::class, 'camera_serial', 'camera_serial')->latestOfMany();
    }

    /** Все прошивки этой камеры (камеру могли перепрошивать). */
    public function cameraFlashes(): HasMany
    {
        return $this->hasMany(NightCameraAssemblyRecord::class, 'camera_serial', 'camera_serial')
            ->orderByDesc('record_date')->orderByDesc('id');
    }
}
