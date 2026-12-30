<?php

use App\Models\DefectBoard;
use App\Models\PgpRecord;
use Illuminate\Database\Migrations\Migration;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/**
 * Восстановление строк журнала брака, удалённых первой версией DefectBoards::clearPassed
 * (миграция 2026_12_05_200000 и сохранения ПГП «Сдан» до исправления).
 * Источник — журнал действий: «… убран из журнала брака: сдан на ПГП #N (брак ПГП #M)».
 * Строка воссоздаётся из записи ПГП #M с прежним id и ставится в «Поступил повторно на испытание»
 * (retest_at — время удаления). Уже существующие строки не трогаются; повторный запуск ничего не меняет.
 */
return new class extends Migration
{
    public function up(): void
    {
        if (! Schema::hasTable('defect_boards') || ! Schema::hasTable('audit_logs')) return;

        $logs = DB::table('audit_logs')
            ->where('area', 'defect_boards')->where('subject_type', 'defect_board')
            ->where('summary', 'like', '%убран из журнала брака%')
            ->orderBy('id')->get(['subject_id', 'summary', 'created_at']);

        foreach ($logs as $log) {
            if (! preg_match('/брак ПГП #(\d+)/u', (string) $log->summary, $m)) continue;
            $pgpId = (int) $m[1];
            if (DefectBoard::query()->where('pgp_record_id', $pgpId)->exists()) continue;

            $pgp = PgpRecord::query()->find($pgpId);
            if (! $pgp) continue;

            $research = $pgp->researches()->orderByDesc('id')->first();
            $row = new DefectBoard();
            if ($log->subject_id && ! DefectBoard::query()->whereKey($log->subject_id)->exists()) {
                $row->id = (int) $log->subject_id;                      // прежний id — ссылки из журнала действий сохраняются
            }
            $row->forceFill([
                'pgp_record_id'      => $pgp->id,
                'research_record_id' => $research?->id,
                'board_number'       => $pgp->board_number,
                'board_type'         => $pgp->board_type,
                'fuselage_number'    => $pgp->fuselage_number,
                'defect_reason'      => $pgp->defect_reason,
                'fault_code'         => $pgp->fault_code,
                'status'             => 'retest',
                'defect_at'          => $pgp->created_at ?? $log->created_at,
                'retest_at'          => Carbon::parse($log->created_at),
            ])->save();
        }
    }

    public function down(): void
    {
        // восстановленные строки не удаляются
    }
};
