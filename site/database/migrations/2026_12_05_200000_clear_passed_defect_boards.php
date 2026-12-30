<?php

use App\Models\PgpRecord;
use App\Services\DefectBoards;
use Illuminate\Database\Migrations\Migration;
use Illuminate\Support\Facades\Schema;

/**
 * Разовая правка журнала брака: борта «В ремонте», сданные на ПГП более поздней записью с тем же № фюзеляжа,
 * переходят в «Поступил повторно на испытание» (DefectBoards::retestPassed). Ничего не удаляется.
 */
return new class extends Migration
{
    public function up(): void
    {
        if (! Schema::hasTable('defect_boards') || ! Schema::hasTable('pgp_records')) return;

        $service = app(DefectBoards::class);
        PgpRecord::query()->where('status', 'Сдан')
            ->whereNotNull('fuselage_number')->where('fuselage_number', '!=', '')
            // только борта, что сейчас «В ремонте»
            ->whereRaw("TRIM(fuselage_number) IN (SELECT TRIM(fuselage_number) FROM defect_boards WHERE status = 'repair' AND fuselage_number IS NOT NULL)")
            ->chunkById(500, function ($records) use ($service) {
                foreach ($records as $pgp) $service->retestPassed($pgp);
            });
    }

    public function down(): void
    {
        // переход в «Повторно на испытание» не откатывается
    }
};
