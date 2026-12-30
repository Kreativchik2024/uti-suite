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
        Schema::create('mini_pc_references', function (Blueprint $table): void {
            $table->char('fingerprint', 64)->primary();
            $table->string('name', 160);
            $table->char('mbr', 64);
            $table->unsignedInteger('files');
            $table->longText('checks');
            $table->timestamp('created_at');
        });
        Schema::create('mini_pc_reference_links', function (Blueprint $table): void {
            $table->char('cid', 32)->primary();
            $table->char('fingerprint', 64);
            $table->foreign('fingerprint')->references('fingerprint')->on('mini_pc_references');
            $table->timestamp('updated_at');
        });
    }

    /**
     * Reverse the migrations.
     */
    public function down(): void
    {
        Schema::dropIfExists('mini_pc_reference_links');
        Schema::dropIfExists('mini_pc_references');
    }
};
