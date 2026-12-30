<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/** Достижения и нормы за смену; у пунктов ремонта — кто ремонтировал (прежние пункты остаются без имени). */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('achievement_norms', function (Blueprint $table) {
            $table->id();
            $table->string('sheet', 64)->unique();
            $table->unsignedInteger('norm');            // изделий за рабочий день на человека
            $table->foreignId('updated_by')->nullable()->constrained('users')->nullOnDelete();
            $table->timestamps();
        });

        Schema::create('achievements', function (Blueprint $table) {
            $table->id();
            $table->foreignId('employee_id')->constrained()->cascadeOnDelete();
            $table->string('code', 80);                 // номинация: made:pgp, quality, norm_day, total:1000…
            $table->boolean('negative')->default(false);
            $table->string('period', 8);                // day | week | month | all (переходящая) | once (навсегда)
            $table->date('period_start');               // начало периода; у переходящей и вечной — день получения
            $table->unsignedInteger('level')->default(1);   // место 1–3, множитель нормы или порог
            $table->decimal('value', 14, 2)->default(0);
            $table->date('ended_on')->nullable();       // переходящая ушла к другому
            $table->boolean('is_public')->default(false);   // галочка «Показывать всем»
            $table->timestamp('seen_at')->nullable();   // сотрудник открыл страницу достижений
            $table->timestamps();

            $table->unique(['employee_id', 'code', 'negative', 'period', 'period_start'], 'achievements_unique');
            $table->index(['period', 'period_start']);
            $table->index(['is_public', 'ended_on']);
        });

        Schema::table('research_repair_items', function (Blueprint $table) {
            $table->foreignId('repaired_by')->nullable()->after('repaired_at')->constrained('users')->nullOnDelete();
        });
    }

    public function down(): void
    {
        Schema::table('research_repair_items', function (Blueprint $table) {
            $table->dropConstrainedForeignId('repaired_by');
        });
        Schema::dropIfExists('achievements');
        Schema::dropIfExists('achievement_norms');
    }
};
