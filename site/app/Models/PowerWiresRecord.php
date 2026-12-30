<?php

namespace App\Models;

/** Поля дата, исполнители, примечание, код неисправности, автор — в RecordModel. */
class PowerWiresRecord extends RecordModel
{
    protected $fillable = ['qty'];

    protected $casts = ['qty' => 'integer'];
}
