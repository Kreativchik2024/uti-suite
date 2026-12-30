<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

/**
 * Индексы для частых запросов: created_at во всех таблицах записей (выборки «за сегодня», журнал),
 * (serial_number, record_date) — поиск того же модуля / кронштейна за день у станций,
 * record_date у датчиков скорости, employees.short_name — поиск сотрудника по ФИО (ПИН, исполнители).
 *
 * Индекс создаётся, только если такого (с теми же первыми колонками) ещё нет; down() удаляет только свои.
 */
return new class extends Migration
{
    private const RECORD_TABLES = [
        'pgp_records', 'comm_module_records', 'cross1_records', 'cross3_records', 'cross5_records', 'mini_pc_records',
        'research_records', 'pc_check_records', 'sophon_check_records', 'software_install_records',
        'motor_regulator_records', 'bch_records', 'power_wires_records', 'data15_records', 'data17_records',
        'camera_bracket_records', 'night_camera_assembly_records', 'router_firmware_records',
        'speed_sensor_records', 'screw_check_records',
    ];

    /** @return array<int, array{0: string, 1: list<string>, 2: string}> [таблица, колонки, имя индекса] */
    private function wanted(): array
    {
        $list = [];
        foreach (self::RECORD_TABLES as $table) {
            $list[] = [$table, ['created_at'], "{$table}_created_at_idx"];
        }
        $list[] = ['comm_module_records', ['serial_number', 'record_date'], 'comm_module_records_sn_date_idx'];
        $list[] = ['camera_bracket_records', ['serial_number', 'record_date'], 'camera_bracket_records_sn_date_idx'];
        $list[] = ['speed_sensor_records', ['record_date'], 'speed_sensor_records_record_date_idx'];
        $list[] = ['employees', ['short_name'], 'employees_short_name_idx'];

        return $list;
    }

    /** Есть ли уже индекс, начинающийся с этих колонок (тогда новый не нужен). */
    private function covered(string $table, array $columns): bool
    {
        foreach (Schema::getIndexes($table) as $index) {
            if (array_slice(array_map('strtolower', $index['columns']), 0, count($columns)) === $columns) {
                return true;
            }
        }

        return false;
    }

    public function up(): void
    {
        foreach ($this->wanted() as [$table, $columns, $name]) {
            if (!Schema::hasTable($table) || !Schema::hasColumns($table, $columns) || $this->covered($table, $columns)) {
                continue;
            }
            Schema::table($table, fn (Blueprint $t) => $t->index($columns, $name));
        }
    }

    public function down(): void
    {
        foreach ($this->wanted() as [$table, , $name]) {
            if (Schema::hasTable($table) && Schema::hasIndex($table, $name)) {
                Schema::table($table, fn (Blueprint $t) => $t->dropIndex($name));
            }
        }
    }
};
