<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Журнал бракованных бортов: «В ремонте» → «Поступил повторно на испытание» → (или) «Списан».
 * Учёт — с сегодняшнего дня: прошлые записи ПГП в журнал не попадают (Setting defect_boards.since).
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('defect_boards', function (Blueprint $t) {
            $t->id();
            $t->foreignId('pgp_record_id')->unique()->constrained('pgp_records')->cascadeOnDelete();
            $t->foreignId('research_record_id')->nullable()->constrained('research_records')->nullOnDelete();
            $t->string('board_number')->nullable();
            $t->string('board_type')->nullable();
            $t->string('fuselage_number')->nullable();
            $t->text('defect_reason')->nullable();
            $t->string('fault_code')->nullable();
            $t->string('status', 20)->default('repair')->index();   // repair | retest | scrapped
            $t->dateTime('defect_at')->index();
            $t->dateTime('retest_at')->nullable()->index();
            $t->dateTime('scrapped_at')->nullable()->index();
            $t->foreignId('scrapped_by')->nullable()->constrained('users')->nullOnDelete();
            $t->string('scrap_reason', 500)->nullable();
            $t->timestamps();
        });

        // Если запись уже есть (повторный прогон) — дату начала учёта не сдвигаем
        if (! \Illuminate\Support\Facades\DB::table('settings')->where('key', 'defect_boards.since')->exists()) {
            \Illuminate\Support\Facades\DB::table('settings')->insert([
                'key' => 'defect_boards.since', 'value' => now()->startOfDay()->format('Y-m-d H:i:s'),
                'created_at' => now(), 'updated_at' => now(),
            ]);
        }
        \App\Models\Setting::forgetMemo();

        // Брак, заведённый сегодня до выкладки, — тоже в журнал
        $service = app(\App\Services\DefectBoards::class);
        \App\Models\PgpRecord::query()->where('created_at', '>=', $service->since())->orderBy('id')
            ->each(fn ($pgp) => $service->syncPgp($pgp));
    }

    public function down(): void
    {
        Schema::dropIfExists('defect_boards');
        \Illuminate\Support\Facades\DB::table('settings')->where('key', 'defect_boards.since')->delete();
    }
};
