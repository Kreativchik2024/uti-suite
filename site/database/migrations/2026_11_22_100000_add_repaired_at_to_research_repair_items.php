<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

/**
 * Когда выполнен ремонт / замена (пункт исследования). Статистика «Ремонт и замена» считает период по этой дате,
 * а не по дате исследования. При пересохранении панели «Ремонт» дата у тех же пунктов сохраняется.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::table('research_repair_items', function (Blueprint $table) {
            $table->timestamp('repaired_at')->nullable()->after('item_id');
            $table->index('repaired_at');
        });

        // Уже указанные пункты: когда пункт был записан
        DB::table('research_repair_items')->whereNull('repaired_at')->update(['repaired_at' => DB::raw('created_at')]);
    }

    public function down(): void
    {
        Schema::table('research_repair_items', function (Blueprint $table) {
            $table->dropIndex(['repaired_at']);
            $table->dropColumn('repaired_at');
        });
    }
};
