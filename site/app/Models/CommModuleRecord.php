<?php

namespace App\Models;

/** Поля дата, исполнители, примечание, код неисправности, автор — в RecordModel. */
class CommModuleRecord extends RecordModel
{
    protected $fillable = ['serial_number', 'ip_address'];
}
