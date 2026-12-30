<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    /**
     * Run the migrations.
     */
    public function up(): void
    {
        Schema::table('mini_pc_records', function (Blueprint $table): void {
            $table->string('serial_number', 120)->nullable();
            $table->string('serial_source', 16)->nullable();
            $table->unique(['serial_number', 'record_date']);
        });
    }

    /**
     * Reverse the migrations.
     */
    public function down(): void
    {
        Schema::table('mini_pc_records', function (Blueprint $table): void {
            $table->dropUnique(['serial_number', 'record_date']);
            $table->dropColumn(['serial_number', 'serial_source']);
        });
    }
};
