<?php

namespace App\Http\Controllers;

use App\Http\Middleware\LicenseTokenForUpdates;
use App\Services\LicenseKey;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\Rule;

/**
 * «Итог смены» УТИ Флешера по всем копиям: копия присылает свой учёт по дням и получает сумму за выбранный день.
 * Один исполнитель может работать на нескольких компьютерах — его числа складываются.
 * Подтверждение — токен лицензии (как у общего счётчика). Учёт ведётся по компьютеру, а не по лицензии: новый ключ
 * на том же ПК числа не удваивает. Повторная отправка безопасна: по каждой строке хранится наибольшее значение.
 */
class FlasherShiftController extends Controller
{
    private const FIELDS = ['ok', 'err', 'sec', 'n'];

    public function report(Request $r): JsonResponse
    {
        $data = $r->validate([
            'token' => ['required', 'string', 'max:4000'],
            'machine_code' => ['required', 'string', 'max:40'],
            'day' => ['required', 'date_format:Y-m-d'],
            'rows' => ['present', 'array', 'max:3000'],
            'rows.*.day' => ['required', 'date_format:Y-m-d'],
            'rows.*.key' => ['required', 'string', Rule::in(FlasherCounterController::KEYS)],
            'rows.*.operator' => ['present', 'nullable', 'string', 'max:255'],
            'rows.*.ok' => ['required', 'integer', 'min:0', 'max:1000000'],
            'rows.*.err' => ['required', 'integer', 'min:0', 'max:1000000'],
            'rows.*.sec' => ['required', 'numeric', 'min:0', 'max:1000000000'],
            'rows.*.n' => ['required', 'integer', 'min:0', 'max:1000000'],
        ]);

        $error = LicenseTokenForUpdates::check($data['token'], $data['machine_code']);
        if ($error !== null) return response()->json(['error' => $error], 403);

        if ($data['rows']) $this->store(LicenseKey::normalizeMachine($data['machine_code']), $data['rows']);

        return response()->json($this->summary($data['day']));
    }

    private function store(string $machine, array $rows): void
    {
        DB::transaction(function () use ($machine, $rows) {
            $save = [];
            foreach (DB::table('flasher_shifts')->where('machine_code', $machine)
                ->whereIn('day', array_values(array_unique(array_column($rows, 'day'))))->lockForUpdate()->get() as $old) {
                $save[substr($old->day, 0, 10) . "|$old->op|$old->operator_hash"] = [
                    'ok' => (int) $old->ok, 'err' => (int) $old->err, 'sec' => (float) $old->sec, 'n' => (int) $old->n,
                ];
            }

            $upsert = [];
            foreach ($rows as $row) {
                $operator = trim((string) ($row['operator'] ?? ''));
                $hash = md5($operator);
                $id = "{$row['day']}|{$row['key']}|$hash";
                foreach (self::FIELDS as $f) {
                    $save[$id][$f] = max($save[$id][$f] ?? 0, $row[$f] + 0);
                }
                $upsert[$id] = ['machine_code' => $machine, 'day' => $row['day'], 'op' => $row['key'], 'operator' => $operator,
                    'operator_hash' => $hash, 'created_at' => now(), 'updated_at' => now()] + $save[$id];
            }
            foreach (array_chunk(array_values($upsert), 200) as $chunk) {
                DB::table('flasher_shifts')->upsert($chunk, ['machine_code', 'day', 'op', 'operator_hash'], [...self::FIELDS, 'updated_at']);
            }
        });
    }

    /** Сумма всех копий за день: строка на операцию и состав исполнителей (порядок фамилий не важен). */
    private function summary(string $day): array
    {
        $out = [];
        $machines = [];
        foreach (DB::table('flasher_shifts')->where('day', $day)->orderBy('id')->get() as $row) {
            $machines[$row->machine_code] = true;
            $names = array_values(array_unique(array_filter(array_map('trim', preg_split('/[,;]/u', $row->operator)), fn ($n) => $n !== '')));
            sort($names);
            $operator = implode(', ', $names);
            $cur = $out["$row->op|$operator"] ?? ['key' => $row->op, 'operator' => $operator, 'ok' => 0, 'err' => 0, 'sec' => 0.0, 'n' => 0];
            $cur['ok'] += (int) $row->ok;
            $cur['err'] += (int) $row->err;
            $cur['sec'] = round($cur['sec'] + (float) $row->sec, 1);
            $cur['n'] += (int) $row->n;
            $out["$row->op|$operator"] = $cur;
        }

        return [
            'day' => $day,
            'rows' => array_values($out),
            'copies' => count($machines),
            'days' => DB::table('flasher_shifts')->distinct()->orderByDesc('day')->limit(400)->pluck('day')
                ->map(fn ($d) => substr((string) $d, 0, 10))->values()->all(),
            'server_time' => now()->utc()->toIso8601String(),
        ];
    }
}
