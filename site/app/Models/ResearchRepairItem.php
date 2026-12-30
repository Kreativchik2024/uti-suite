<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/** Пункт «Ремонт / Замена» в исследовании: что сделано (ремонт или замена) и какой узел. */
class ResearchRepairItem extends Model
{
    protected $fillable = ['position', 'action', 'label', 'group_id', 'item_id', 'repaired_at', 'repaired_by'];

    protected $casts = ['repaired_at' => 'datetime'];

    /** Ключ пункта: тот же пункт при пересохранении панели сохраняет дату ремонта. */
    public static function keyOf(string $action, string $label): string
    {
        return $action . '|' . mb_strtolower(trim($label));
    }

    public function research()
    {
        return $this->belongsTo(ResearchRecord::class, 'research_record_id');
    }

    public function repairItem()
    {
        return $this->belongsTo(RepairItem::class, 'item_id');
    }

    public function actionLabel(): string
    {
        return ResearchRecord::REPAIR_ACTIONS[$this->action] ?? $this->action;
    }
}
