<?php

declare(strict_types=1);

namespace App\Http\Controllers;

use App\Models\ClientErrorReport;
use App\Models\License;
use App\Services\LicenseException;
use App\Services\LicenseKey;
use App\Services\Token;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\View\View;

class ClientErrorController extends Controller
{
    public function report(Request $request): JsonResponse
    {
        $data = $request->validate([
            'id' => ['required', 'uuid'],
            'token' => ['required', 'string', 'max:4000'],
            'machine_code' => ['required', 'string', 'max:40'],
            'client_version' => ['required', 'string', 'max:32'],
            'section' => ['required', 'string', 'max:40', 'regex:/^[a-z0-9_-]+$/'],
            'exception' => ['required', 'string', 'max:200'],
            'message' => ['required', 'string', 'max:4000'],
            'traceback' => ['required', 'string', 'max:30000'],
            'occurred_at' => ['required', 'date'],
            'context' => ['nullable', 'array'],
            'context.os' => ['nullable', 'string', 'max:200'],
            'context.python' => ['nullable', 'string', 'max:40'],
            'context.thread' => ['nullable', 'string', 'max:120'],
        ]);

        $payload = Token::read($data['token']);
        if ($payload === null) {
            return response()->json(['error' => 'токен не подлинный'], 403);
        }
        try {
            $machine = LicenseKey::normalizeMachine($data['machine_code']);
            $tokenMachine = LicenseKey::normalizeMachine((string) $payload['machine']);
        } catch (LicenseException $e) {
            return response()->json(['error' => $e->getMessage()], 422);
        }
        if ($tokenMachine !== $machine) {
            return response()->json(['error' => 'ключ выдан для другого компьютера'], 403);
        }
        $license = License::where('serial', (int) $payload['serial'])->first();
        if ($license === null || $license->revoked_at !== null) {
            return response()->json(['error' => 'ключ не действует'], 403);
        }

        $existing = ClientErrorReport::where('uuid', $data['id'])->first(['id']);
        if ($existing !== null) {
            return response()->json(['ok' => true, 'id' => $existing->id, 'duplicate' => true]);
        }
        $report = ClientErrorReport::create([
            'uuid' => $data['id'],
            'license_serial' => $license->serial,
            'machine_code' => $machine,
            'client_version' => $data['client_version'],
            'section' => $data['section'],
            'exception_type' => $data['exception'],
            'message' => $data['message'],
            'traceback' => $data['traceback'],
            'context' => $data['context'] ?? null,
            'occurred_at' => $data['occurred_at'],
        ]);

        return response()->json(['ok' => true, 'id' => $report->id, 'duplicate' => false], 201);
    }

    public function index(Request $request): View
    {
        $section = (string) $request->query('section', '');
        $version = (string) $request->query('version', '');
        $reports = ClientErrorReport::query()
            ->when($section !== '', fn ($query) => $query->where('section', $section))
            ->when($version !== '', fn ($query) => $query->where('client_version', $version))
            ->orderByDesc('occurred_at')
            ->paginate(40)
            ->withQueryString();

        return view('system.client-errors', [
            'reports' => $reports,
            'sections' => ClientErrorReport::query()->distinct()->orderBy('section')->pluck('section'),
            'versions' => ClientErrorReport::query()->distinct()->orderByDesc('client_version')->pluck('client_version'),
            'section' => $section,
            'version' => $version,
        ]);
    }
}
