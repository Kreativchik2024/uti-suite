<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/** Журнал брака: код неисправности из записи ПГП (расшифровка — по наведению и в выгрузке). */
return new class extends Migration
{
    public function up(): void
    {
        // На новой базе колонка уже создана вместе с таблицей
        if (Schema::hasColumn('defect_boards', 'fault_code')) return;

        Schema::table('defect_boards', function (Blueprint $t) {
            $t->string('fault_code')->nullable()->after('defect_reason');
        });

        DB::table('defect_boards')->orderBy('id')->each(function ($row) {
            DB::table('defect_boards')->where('id', $row->id)
                ->update(['fault_code' => DB::table('pgp_records')->where('id', $row->pgp_record_id)->value('fault_code')]);
        });
    }

    public function down(): void
    {
        // колонка принадлежит таблице (создаётся в create_defect_boards) — откат таблицы её и уберёт
    }
};
