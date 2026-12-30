<?php

namespace App\Models;

/** Поля дата, исполнители, примечание, код неисправности, автор — в RecordModel. */
class MiniPcRecord extends RecordModel
{
    protected $fillable = ['qty', 'serial_number', 'serial_source'];
}
