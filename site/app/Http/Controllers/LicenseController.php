<?php

namespace App\Http\Controllers;

use App\Support\ClientVersion;
use App\Models\License;
use App\Models\LicenseCheck;
use App\Services\LicenseException;
use App\Services\LicenseKey;
use App\Services\Token;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;

/** Программа «УТИ Флешер» на станции: активация ключа и проверка токена (доступ — ключ станции, см. StationKey). */
class LicenseController extends Controller
{
    public function activate(Request $r): JsonResponse
    {
        $data = $r->validate([
            'key' => ['required', 'string', 'max:400'],
            'machine_code' => ['required', 'string', 'max:40'],
            'client_version' => ['nullable', 'string', 'max:32'],
        ]);

        if (ClientVersion::tooOld($data['client_version'] ?? null)) {
            return $this->fail(ClientVersion::message(), 403);     // старые копии не активируются
        }

        try {
            $key = LicenseKey::parse($data['key']);
            $machine = LicenseKey::normalizeMachine($data['machine_code']);
        } catch (LicenseException $e) {
            return $this->fail($e->getMessage(), 422);
        }

        if ($key['machine'] !== $machine) {
            return $this->fail('ключ выдан для другого компьютера', 422);
        }
        if (License::where('serial', $key['serial'])->whereNotNull('revoked_at')->exists()) {
            return $this->fail('ключ отозван', 403);
        }
        if ($key['until'] < now()->toDateString()) {
            return $this->fail('срок истёк', 403);
        }

        $license = License::updateOrCreate(['serial' => $key['serial']], [
            'machine_code' => $key['machine'],
            'modules' => $key['modules'],
            'issued_on' => $key['issued'],
            'until_on' => $key['until'],
        ]);

        return $this->issue($license, $r, $data['client_version'] ?? null);
    }

    public function check(Request $r): JsonResponse
    {
        $data = $r->validate([
            'token' => ['required', 'string', 'max:4000'],
            'machine_code' => ['required', 'string', 'max:40'],
            'client_version' => ['nullable', 'string', 'max:32'],
        ]);

        if (ClientVersion::tooOld($data['client_version'] ?? null)) {
            return $this->fail(ClientVersion::message(), 403);     // 403 — допуск старой копии снимается сразу
        }

        $payload = Token::read($data['token']);
        if ($payload === null) {
            return $this->fail('токен не подлинный', 403);
        }

        try {
            $machine = LicenseKey::normalizeMachine($data['machine_code']);
            $tokenMachine = LicenseKey::normalizeMachine((string) $payload['machine']);
        } catch (LicenseException $e) {
            return $this->fail($e->getMessage(), 422);
        }
        if ($tokenMachine !== $machine) {
            return $this->fail('ключ выдан для другого компьютера', 403);
        }

        $license = License::where('serial', (int) $payload['serial'])->first();
        if ($license === null) {
            return $this->fail('ключ не найден на сервере', 403);
        }
        if ($license->revoked_at !== null) {
            return $this->fail('ключ отозван', 403);
        }
        if ($license->until_on->toDateString() < now()->toDateString()) {
            return $this->fail('срок истёк', 403);
        }

        return $this->issue($license, $r, $data['client_version'] ?? null);
    }

    /** Журнал проверки и ответ с новым токеном. */
    private function issue(License $license, Request $r, ?string $clientVersion): JsonResponse
    {
        $serverTime = now()->utc()->toIso8601String();
        $until = $license->until_on->toDateString();

        LicenseCheck::create([
            'serial' => $license->serial,
            'machine_code' => $license->machine_code,
            'client_version' => $clientVersion,
            'ip' => $r->ip(),
            'checked_at' => now(),
        ]);

        return response()->json([
            'token' => Token::issue($license->serial, LicenseKey::groupMachine($license->machine_code), $license->modules, $until),
            'until' => $until,
            'modules' => $license->modules,
            'server_time' => $serverTime,
        ]);
    }

    private function fail(string $message, int $status): JsonResponse
    {
        return response()->json(['error' => $message], $status);
    }
}
