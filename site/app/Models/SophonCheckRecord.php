<?php

namespace App\Models;

/** Поля дата, исполнители, примечание, код неисправности, автор — в RecordModel. */
class SophonCheckRecord extends RecordModel
{
    protected $fillable = ['reported_defect', 'rejected_by', 'found_defect', 'work_done', 'stand_test', 'status'];
}
