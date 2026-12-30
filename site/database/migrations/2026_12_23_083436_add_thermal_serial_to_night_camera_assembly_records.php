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
        Schema::table('night_camera_assembly_records', function (Blueprint $table): void {
            $table->string('thermal_serial', 120)->nullable()->after('camera_serial');
        });
    }

    /**
     * Reverse the migrations.
     */
    public function down(): void
    {
        Schema::table('night_camera_assembly_records', function (Blueprint $table): void {
            $table->dropColumn('thermal_serial');
        });
    }
};
