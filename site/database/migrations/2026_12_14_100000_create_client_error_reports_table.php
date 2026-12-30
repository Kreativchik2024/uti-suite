<?php

declare(strict_types=1);

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::create('client_error_reports', function (Blueprint $table) {
            $table->id();
            $table->uuid('uuid')->unique();
            $table->unsignedBigInteger('license_serial')->index();
            $table->string('machine_code', 40);
            $table->string('client_version', 32)->index();
            $table->string('section', 40)->index();
            $table->string('exception_type', 200);
            $table->text('message');
            $table->mediumText('traceback');
            $table->json('context')->nullable();
            $table->timestamp('occurred_at')->index();
            $table->timestamps();
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('client_error_reports');
    }
};
