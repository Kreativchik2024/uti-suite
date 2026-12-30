<?php

namespace App\Support;

/**
 * Проверка модуля с кодом неисправности — «Внимание» и «Неисправен», что бы ни стояло в остальных полях.
 * Работает на вкладках с 'fault_marks' (config/sheets.php): все, кроме ПГП (борт с кодом может быть уже сдан)
 * и исследований (там свой статус ремонта).
 */
final class RecordHealth
{
    public static function faulty(array $cfg, object $record): bool
    {
        return ! empty($cfg['fault_marks']) && filled($record->fault_code ?? null);
    }
}
