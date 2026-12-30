<?php

namespace App\Models;

/** Поля дата, исполнители, примечание, код неисправности, автор — в RecordModel. */
class RouterFirmwareRecord extends RecordModel
{
    protected $fillable = ['qty', 'mac_address', 'router_model', 'firmware'];
}
