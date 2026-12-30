<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/** Бракованный борт в журнале брака (одна строка — одна запись ПГП с браком). См. App\Services\DefectBoards. */
class DefectBoard extends Model
{
    /** Графы журнала: подпись и тон ui-pill. */
    public const STATUSES = [
        'repair'   => ['label' => 'В ремонте',                       'tone' => 'bad'],
        'retest'   => ['label' => 'Поступил повторно на испытание',  'tone' => 'good'],
        'scrapped' => ['label' => 'Списан',                          'tone' => 'neutral'],
    ];

    protected $guarded = ['id'];

    protected $casts = [
        'defect_at'   => 'datetime',
        'retest_at'   => 'datetime',
        'scrapped_at' => 'datetime',
    ];

    public function pgpRecord()
    {
        return $this->belongsTo(PgpRecord::class);
    }

    public function research()
    {
        return $this->belongsTo(ResearchRecord::class, 'research_record_id');
    }

    public function scrapper()
    {
        return $this->belongsTo(User::class, 'scrapped_by');
    }

    public function statusLabel(): string
    {
        return self::STATUSES[$this->status]['label'] ?? (string) $this->status;
    }
}
