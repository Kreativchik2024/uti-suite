<?php

namespace App\Http\Controllers;

use App\Models\License;
use App\Models\LicenseCheck;
use App\Services\LicenseException;
use App\Services\LicenseKey;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;

/** Администратор: лицензии «УТИ Флешер» — список, регистрация выданного ключа, отзыв и возврат. */
class LicenseAdminController extends Controller
{
    public function index(): JsonResponse
    {
        $lastChecks = LicenseCheck::query()
            ->selectRaw('serial, MAX(checked_at) AS last_checked_at')
            ->groupBy('serial')
            ->pluck('last_checked_at', 'serial');

        $licenses = License::orderBy('serial')->get()->map(fn (License $l) => [
            'serial' => $l->serial,
            'machine_code' => LicenseKey::groupMachine($l->machine_code),
            'modules' => $l->modules,
            'issued_on' => $l->issued_on->toDateString(),
            'until_on' => $l->until_on->toDateString(),
            'revoked_at' => $l->revoked_at?->toIso8601String(),
            'note' => $l->note,
            'last_check_at' => $lastChecks[$l->serial] ?? null,
        ]);

        return response()->json(['licenses' => $licenses->values()]);
    }

    /** Регистрация выданного ключа без активации на станции. Статус отзыва не меняется. */
    public function store(Request $r): JsonResponse
    {
        $data = $r->validate([
            'key' => ['required', 'string', 'max:400'],
            'note' => ['nullable', 'string', 'max:255'],
        ]);

        try {
            $key = LicenseKey::parse($data['key']);
        } catch (LicenseException $e) {
            return response()->json(['error' => $e->getMessage()], 422);
        }

        $attributes = [
            'machine_code' => $key['machine'],
            'modules' => $key['modules'],
            'issued_on' => $key['issued'],
            'until_on' => $key['until'],
        ];
        if (filled($data['note'] ?? null)) {
            $attributes['note'] = $data['note'];
        }

        $license = License::updateOrCreate(['serial' => $key['serial']], $attributes);

        return response()->json(['ok' => true, 'serial' => $license->serial], 201);
    }

    public function revoke(string $serial): JsonResponse
    {
        $license = License::where('serial', $serial)->firstOrFail();
        $license->update(['revoked_at' => $license->revoked_at ?? now()]);

        return response()->json(['ok' => true, 'serial' => $license->serial, 'revoked_at' => $license->revoked_at->toIso8601String()]);
    }

    public function restore(string $serial): JsonResponse
    {
        $license = License::where('serial', $serial)->firstOrFail();
        $license->update(['revoked_at' => null]);

        return response()->json(['ok' => true, 'serial' => $license->serial, 'revoked_at' => null]);
    }
}
