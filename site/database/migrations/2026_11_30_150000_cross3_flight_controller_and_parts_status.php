<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/**
 * Кросс 3: «Барометр» заменён на «Полётный контроллер»; добавлены «Печатная плата», «Mini PC», «Компас», «Радио»
 * (Исправен / Неисправен). Барометр — другой узел, поэтому его значения в полётный контроллер не переносятся,
 * а дописываются в примечание («Барометр: …»).
 */
return new class extends Migration
{
    private const PARTS = ['flight_controller_status', 'pcb_status', 'mini_pc_status', 'compass_status', 'radio_status'];

    public function up(): void
    {
        Schema::table('cross3_records', function (Blueprint $t) {
            $after = 'compass_version';
            foreach (self::PARTS as $col) {
                $t->string($col, 20)->nullable()->after($after);
                $after = $col;
            }
        });

        DB::table('cross3_records')->whereNotNull('barometer_status')->where('barometer_status', '!=', '')
            ->orderBy('id')->select(['id', 'notes', 'barometer_status'])
            ->chunkById(500, function ($rows) {
                foreach ($rows as $r) {
                    $notes = array_filter([trim((string) $r->notes), 'Барометр: ' . trim($r->barometer_status)], fn ($s) => $s !== '');
                    DB::table('cross3_records')->where('id', $r->id)->update(['notes' => implode("\n", $notes)]);
                }
            });

        Schema::table('cross3_records', fn (Blueprint $t) => $t->dropColumn('barometer_status'));
    }

    public function down(): void
    {
        Schema::table('cross3_records', function (Blueprint $t) {
            $t->string('barometer_status')->nullable()->after('compass_version');
            $t->dropColumn(self::PARTS);
        });
    }
};
