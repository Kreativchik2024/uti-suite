<?php

namespace App\Models;

/** Поля дата, исполнители, примечание, код неисправности, автор — в RecordModel. */
class SoftwareInstallRecord extends RecordModel
{
    protected $fillable = ['qty'];
}
