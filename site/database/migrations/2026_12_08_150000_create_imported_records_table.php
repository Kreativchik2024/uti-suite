<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/** Какие записи учёта загружены из файла, а не внесены на сайте: в достижениях они не участвуют. Сами записи не меняются. */
return new class extends Migration
{
    public function up(): void
    {
        Schema::create('imported_records', function (Blueprint $table) {
            $table->string('sheet', 64);
            $table->unsignedBigInteger('record_id');
            $table->primary(['sheet', 'record_id']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('imported_records');
    }
};
