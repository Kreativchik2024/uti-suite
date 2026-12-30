<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    private const SHEETS = [
        'pgp', 'comm_module', 'cross1', 'cross3', 'cross5', 'mini_pc', 'research', 'pc_check',
        'sophon_check', 'software_install', 'motor_regulator', 'bch', 'power_wires', 'data15',
        'data17', 'camera_bracket', 'night_camera_assembly', 'router_firmware', 'speed_sensor', 'screw_check',
    ];

    public function up(): void
    {
        Schema::create('stats_versions', function (Blueprint $table) {
            $table->string('sheet', 48)->primary();
            $table->string('version', 64);
        });
        Schema::create('stats_pending', function (Blueprint $table) {
            $table->string('sheet', 48);
            $table->date('record_date');
            $table->unsignedBigInteger('revision')->default(1);
            $table->primary(['sheet', 'record_date']);
        });
        $day = static function (Blueprint $table): void {
            $table->string('sheet', 48);
            $table->date('record_date');
            $table->index(['sheet', 'record_date']);
        };
        Schema::create('stats_daily', function (Blueprint $table) use ($day) {
            $day($table);
            $table->unsignedBigInteger('created_by')->nullable();
            $table->date('next_date')->nullable();
            $table->string('board_type')->nullable();
            $table->string('technologist')->nullable();
            foreach (['total', 'defects', 'delivered', 'after_repair', 'first_total', 'first_defect'] as $field) {
                $table->bigInteger($field)->default(0);
            }
        });
        Schema::create('stats_board_history', function (Blueprint $table) use ($day) {
            $day($table);
            $table->unsignedBigInteger('record_id');
            $table->string('serial', 160)->nullable();
            $table->date('next_date')->nullable();
            $table->boolean('first_check');
            $table->boolean('previous_defect');
            $table->boolean('previous_site_defect')->nullable();
            $table->boolean('defect');
            $table->primary(['sheet', 'record_id']);
            $table->index(['sheet', 'serial', 'record_date']);
        });
        Schema::create('stats_workers_daily', function (Blueprint $table) use ($day) {
            $day($table);
            $table->text('worker')->nullable();
            $table->unsignedBigInteger('employee_id')->nullable();
            $table->unsignedInteger('participations')->default(0);
            $table->bigInteger('quantity')->default(0);
            $table->unsignedInteger('operations')->default(0);
            $table->double('units')->default(0);
            $table->longText('metrics')->nullable();
            $table->index(['employee_id', 'record_date']);
        });
        Schema::create('stats_defects_daily', function (Blueprint $table) use ($day) {
            $day($table);
            $table->text('fault_code')->nullable();
            $table->unsignedInteger('total');
            $table->unsignedInteger('defects');
            $table->unsignedInteger('fixed');
        });
        Schema::create('stats_posts_daily', function (Blueprint $table) use ($day) {
            $day($table);
            $table->integer('post_number')->nullable();
            $table->unsignedInteger('total');
            $table->unsignedInteger('delivered');
        });
        Schema::create('stats_repairs_daily', function (Blueprint $table) use ($day) {
            $day($table);
            $table->date('repair_date');
            $table->text('label')->nullable();
            $table->string('action', 32);
            $table->string('category')->nullable();
            $table->unsignedInteger('total');
            $table->index('repair_date');
        });
        try {
            $this->triggers(true);
        } catch (Throwable $e) {
            $this->down();
            throw $e;
        }
    }

    /** Изменения через массовый SQL и откаты транзакций должны учитываться так же, как сохранение модели. */
    private function triggers(bool $create): void
    {
        $sqlite = DB::getDriverName() === 'sqlite';
        foreach ([...self::SHEETS, 'repair_items', 'imports', 'employees', 'users'] as $sheet) {
            $table = match ($sheet) {
                'repair_items' => 'research_repair_items',
                'imports' => 'imported_records',
                'employees', 'users' => $sheet,
                default => $sheet.'_records',
            };
            foreach (['insert' => ['NEW'], 'update' => ['OLD', 'NEW'], 'delete' => ['OLD']] as $event => $refs) {
                $name = "stats_{$sheet}_{$event}";
                if (! $create) {
                    DB::unprepared("DROP TRIGGER IF EXISTS `$name`");

                    continue;
                }
                if (! Schema::hasTable($table) || ($sheet === 'users' && $event !== 'delete')) {
                    continue;
                }
                $body = '';
                foreach ($refs as $ref) {
                    if ($sheet === 'employees' && $event === 'update') {
                        $fields = ['id', 'short_name', 'last_name', 'first_name', 'middle_name', 'role', 'is_active'];
                        $same = array_map(fn (string $field): string => $sqlite
                            ? "OLD.$field IS NEW.$field"
                            : "BINARY OLD.$field <=> BINARY NEW.$field", $fields);
                        $body = 'DELETE FROM stats_versions WHERE NOT ('.implode(' AND ', $same).');';
                        break;
                    }
                    if ($sheet === 'employees' || $sheet === 'users') {
                        $body = 'DELETE FROM stats_versions;';
                        break;
                    }
                    $source = match ($sheet) {
                        'repair_items' => "SELECT 'research', DATE(record_date) FROM research_records WHERE id = $ref.research_record_id",
                        'imports' => "SELECT $ref.sheet, '1000-01-01'",
                        default => "SELECT '$sheet', DATE($ref.record_date) WHERE $ref.record_date IS NOT NULL",
                    };
                    $conflict = $sqlite ? 'ON CONFLICT(sheet, record_date) DO UPDATE SET revision = revision + 1'
                        : 'ON DUPLICATE KEY UPDATE revision = stats_pending.revision + 1';
                    $body .= "INSERT INTO stats_pending(sheet, record_date) $source $conflict;";
                    if ($sheet === 'research' && $event === 'delete') {
                        $body .= "DELETE FROM stats_versions WHERE sheet = 'pgp';";
                    }
                }
                DB::unprepared("CREATE TRIGGER `$name` AFTER $event ON `$table` FOR EACH ROW BEGIN $body END");
            }
        }
    }

    public function down(): void
    {
        $this->triggers(false);
        foreach (['daily', 'workers_daily', 'defects_daily', 'posts_daily', 'repairs_daily', 'board_history', 'pending', 'versions'] as $suffix) {
            Schema::dropIfExists('stats_'.$suffix);
        }
    }
};
