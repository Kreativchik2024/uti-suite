<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Станции (рабочие места флешеров): у каждой свой ключ X-Station-Key. Хранится только sha256 ключа —
 * сам ключ показывается один раз при создании/перевыпуске. revoked_at — ключ отозван.
 */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('stations', function (Blueprint $table) {
            $table->id();
            $table->string('name', 100)->unique();
            $table->char('key_hash', 64)->unique();
            $table->string('key_hint', 8);                 // последние символы ключа — узнать, какой вписан
            $table->timestamp('last_used_at')->nullable();
            $table->string('last_ip', 45)->nullable();
            $table->timestamp('revoked_at')->nullable();
            $table->timestamps();
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('stations');
    }
};
