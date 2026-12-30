<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/** Счётчики операций «УТИ Флешер»: последние числа каждой копии (одна строка на лицензию = на компьютер). */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('flasher_counters', function (Blueprint $table) {
            $table->id();
            $table->unsignedBigInteger('license_serial')->unique();
            $table->string('machine_code', 16);
            $table->json('counts');
            $table->date('since')->nullable();
            $table->string('client_version', 32)->nullable();
            $table->timestamp('reported_at');
            $table->timestamps();
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('flasher_counters');
    }
};
