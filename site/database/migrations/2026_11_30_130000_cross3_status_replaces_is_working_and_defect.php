<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/**
 * Кросс 3: «Статус проверки» = «Исправен» / «Неисправен» (по нему считается брак), поля «Исправен» и «Дефект» убраны.
 * Перенос: статус берётся из «Исправен» (если пусто — из старого статуса); текст дефекта и прежний статус
 * («В работе», «Требует ремонта»…) дописываются в примечание, чтобы ничего не потерять.
 */
return new class extends Migration
{
    private const OLD_TO_NEW = ['Проверен' => 'Исправен', 'Требует ремонта' => 'Неисправен', 'Брак' => 'Неисправен'];

    public function up(): void
    {
        DB::table('cross3_records')->orderBy('id')->select(['id', 'status', 'is_working', 'defect', 'notes'])
            ->chunkById(500, function ($rows) {
                foreach ($rows as $r) {
                    $old = trim((string) $r->status);
                    $status = in_array($r->is_working, ['Исправен', 'Неисправен'], true) ? $r->is_working : (self::OLD_TO_NEW[$old] ?? null);

                    $notes = array_filter([
                        trim((string) $r->notes),
                        trim((string) $r->defect) !== '' ? 'Дефект: ' . trim((string) $r->defect) : '',
                        $old !== '' && $old !== 'Проверен' && $old !== $status ? 'Статус проверки (прежний): ' . $old : '',
                    ], fn ($s) => $s !== '');

                    DB::table('cross3_records')->where('id', $r->id)->update([
                        'status' => $status,
                        'notes'  => $notes ? implode("\n", $notes) : null,
                    ]);
                }
            });

        Schema::table('cross3_records', function (Blueprint $t) {
            $t->dropColumn(['is_working', 'defect']);
        });
    }

    public function down(): void
    {
        Schema::table('cross3_records', function (Blueprint $t) {
            $t->text('defect')->nullable()->after('notes');
            $t->string('is_working')->nullable()->after('status');
        });
        DB::table('cross3_records')->update(['is_working' => DB::raw('status')]);
    }
};
