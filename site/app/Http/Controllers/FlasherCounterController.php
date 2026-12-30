<?php

namespace App\Http\Controllers;

use App\Models\License;
use App\Services\LicenseException;
use App\Services\LicenseKey;
use App\Services\Token;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

/**
 * Общий счётчик «УТИ Флешер»: каждая копия присылает свои числа (за всё время на своём компьютере),
 * в ответ получает сумму по всем копиям. Подтверждение — токен лицензии (подписан сервером, привязан к ПК).
 * Числа копии только растут: пришло меньше, чем было (переустановка, потерян файл), — старое не уменьшается.
 */
class FlasherCounterController extends Controller
{
    /** Что считается (ключи — как в uti_flasher/uti/counters.py). */
    public const KEYS = ['camera_flash', 'thermal_flash', 'camera_check', 'bracket', 'manet_flash', 'manet_check', 'minipc_flash', 'router_flash'];

    public function report(Request $r): JsonResponse
    {
        $data = $r->validate([
            'token' => ['required', 'string', 'max:4000'],
            'machine_code' => ['required', 'string', 'max:40'],
            'client_version' => ['nullable', 'string', 'max:32'],
            'since' => ['nullable', 'date_format:Y-m-d'],
            'counts' => ['present', 'array'],
            'counts.*' => ['integer', 'min:0', 'max:100000000'],
        ]);

        $payload = Token::read($data['token']);
        if ($payload === null) return $this->fail('токен не подлинный', 403);
        try {
            $machine = LicenseKey::normalizeMachine($data['machine_code']);
            $tokenMachine = LicenseKey::normalizeMachine((string) $payload['machine']);
        } catch (LicenseException $e) {
            return $this->fail($e->getMessage(), 422);
        }
        if ($tokenMachine !== $machine) return $this->fail('ключ выдан для другого компьютера', 403);

        $license = License::where('serial', (int) $payload['serial'])->first();
        if ($license === null || $license->revoked_at !== null) return $this->fail('ключ не действует', 403);

        DB::transaction(function () use ($license, $data) {
            $row = DB::table('flasher_counters')->where('license_serial', $license->serial)->lockForUpdate()->first();
            $old = $row ? (json_decode($row->counts, true) ?: []) : [];
            $counts = [];
            foreach (self::KEYS as $k) {
                $counts[$k] = max((int) ($old[$k] ?? 0), (int) ($data['counts'][$k] ?? 0));
            }
            $since = $data['since'] ?? null;
            if ($row && $row->since && (! $since || $row->since < $since)) $since = $row->since;

            DB::table('flasher_counters')->updateOrInsert(['license_serial' => $license->serial], [
                'machine_code' => $license->machine_code,
                'counts' => json_encode($counts),
                'since' => $since,
                'client_version' => $data['client_version'] ?? null,
                'reported_at' => now(),
                'updated_at' => now(),
                'created_at' => $row->created_at ?? now(),
            ]);
        });

        return response()->json(self::totals());
    }

    /** Сумма по всем копиям, число копий и самая ранняя дата начала учёта. */
    public static function totals(): array
    {
        $sum = array_fill_keys(self::KEYS, 0);
        $copies = 0; $since = null;
        foreach (DB::table('flasher_counters')->get(['counts', 'since']) as $row) {
            $copies++;
            foreach ((json_decode($row->counts, true) ?: []) as $k => $v) {
                if (isset($sum[$k])) $sum[$k] += (int) $v;
            }
            if ($row->since && (! $since || $row->since < $since)) $since = $row->since;
        }

        return ['totals' => $sum, 'copies' => $copies, 'since' => $since, 'server_time' => now()->utc()->toIso8601String()];
    }

    private function fail(string $message, int $status): JsonResponse
    {
        return response()->json(['error' => $message], $status);
    }
}
