<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/** Журнал проверок лицензий программой на станции (активация и проверка токена). */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('license_checks', function (Blueprint $table) {
            $table->id();
            $table->unsignedBigInteger('serial')->index();
            $table->string('machine_code', 16);
            $table->string('client_version', 32)->nullable();
            $table->string('ip', 45)->nullable();
            $table->dateTime('checked_at')->index();
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('license_checks');
    }
};
