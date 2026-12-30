<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/**
 * Общая основа моделей записей вкладок учёта (config/sheets.php).
 *
 * Общие поля: дата, исполнители 1–5, примечание, код неисправности, кто создал/изменил —
 * добавляются к $fillable наследника сами. Дата записи — cast 'date'.
 * Наследник описывает только свои поля, касты и связи.
 */
abstract class RecordModel extends Model
{
    public const COMMON_FILLABLE = [
        'record_date',
        'worker1', 'worker2', 'worker3', 'worker4', 'worker5',
        'notes', 'fault_code', 'created_by', 'updated_by',
    ];

    public function __construct(array $attributes = [])
    {
        // До parent::__construct — он сразу заполняет атрибуты через fill()
        $this->mergeFillable(self::COMMON_FILLABLE);
        parent::__construct($attributes);
    }

    /**
     * Указан код неисправности — поля итога проверки сами становятся «неисправен» ('fault_sets' в config/sheets.php):
     * и из формы, и при загрузке из таблицы, и от станций. Наследник со своим booted() вызывает parent::booted().
     */
    protected static function booted(): void
    {
        static::saving(function (self $r) {
            if (blank($r->fault_code)) return;
            $cfg = collect(config('sheets.map'))->firstWhere('model', static::class);
            foreach ($cfg['fault_sets'] ?? [] as $field => $bad) $r->{$field} = $bad;
        });
    }

    /** Наследник, переопределяя casts(), сам указывает 'record_date' => 'date'. */
    protected function casts(): array
    {
        return ['record_date' => 'date'];
    }

    public function creator(): BelongsTo
    {
        return $this->belongsTo(User::class, 'created_by');
    }

    public function updater(): BelongsTo
    {
        return $this->belongsTo(User::class, 'updated_by');
    }
}
