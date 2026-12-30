<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/** «Итог смены» УТИ Флешера: учёт по дням с каждого компьютера (день + операция + исполнители). */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('flasher_shifts', function (Blueprint $table) {
            $table->id();
            $table->string('machine_code', 16);
            $table->date('day')->index();
            $table->string('op', 32);
            $table->string('operator', 255);
            $table->char('operator_hash', 32);          // уникальность без учёта правил сравнения строк в MySQL
            $table->unsignedInteger('ok')->default(0);
            $table->unsignedInteger('err')->default(0);
            $table->decimal('sec', 12, 1)->default(0);  // сумма времени и число устройств со временем — для среднего
            $table->unsignedInteger('n')->default(0);
            $table->timestamps();
            $table->unique(['machine_code', 'day', 'op', 'operator_hash'], 'flasher_shifts_unique');
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('flasher_shifts');
    }
};
