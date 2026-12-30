<?php

namespace App\Models;

/** Поля дата, исполнители, примечание, код неисправности, автор — в RecordModel. */
class PcCheckRecord extends RecordModel
{
    protected $fillable = ['qty'];
}
