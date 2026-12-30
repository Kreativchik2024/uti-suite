<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * «Прошивка роутеров»: каждый роутер отдельной записью от флешера — MAC, модель, версия прошивки.
 * Прежние записи (только количество за день) не меняются: новые колонки у них пустые.
 */
return new class extends Migration
{
    private const TABLE = 'router_firmware_records';
    private const INDEX = 'router_firmware_records_mac_date_idx';

    public function up(): void
    {
        Schema::table(self::TABLE, function (Blueprint $t) {
            $t->string('mac_address', 17)->nullable()->after('record_date');
            $t->string('router_model', 120)->nullable()->after('mac_address');
            $t->string('firmware', 120)->nullable()->after('router_model');
            $t->index(['mac_address', 'record_date'], self::INDEX);
        });
    }

    public function down(): void
    {
        Schema::table(self::TABLE, function (Blueprint $t) {
            $t->dropIndex(self::INDEX);
            $t->dropColumn(['mac_address', 'router_model', 'firmware']);
        });
    }
};
