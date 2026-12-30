<?php

namespace App\Http\Controllers;

use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\ValidationException;

class MiniPcReferenceController extends Controller
{
    public function index(Request $request): JsonResponse
    {
        $data = $request->validate(['cid' => ['nullable', 'regex:/\A[a-f0-9]{32}\z/i']]);
        $preferred = isset($data['cid'])
            ? DB::table('mini_pc_reference_links')->where('cid', strtolower($data['cid']))->value('fingerprint')
            : null;
        $items = DB::table('mini_pc_references')->orderByDesc('created_at')
            ->get(['fingerprint', 'name', 'mbr', 'files']);

        return response()->json(['ok' => true, 'preferred' => $preferred, 'items' => $items]);
    }

    public function show(string $fingerprint): JsonResponse
    {
        $item = DB::table('mini_pc_references')->where('fingerprint', $fingerprint)->first();
        if (! $item) {
            return response()->json(['ok' => false, 'error' => 'Эталон не найден.'], 404);
        }

        return response()->json(['ok' => true, 'item' => $item]);
    }

    public function store(Request $request): JsonResponse
    {
        $data = $request->validate([
            'fingerprint' => ['required', 'string', 'regex:/\A[a-f0-9]{64}\z/'],
            'name' => ['required', 'string', 'max:160', 'not_regex:~[/\\\\\x00-\x1f]~'],
            'mbr' => ['required', 'string', 'regex:/\A[a-f0-9]{64}\z/'],
            'checks' => ['required', 'string', 'max:6990508'],
        ]);
        $compressed = base64_decode($data['checks'], true);
        if ($compressed === false || strlen($compressed) > 5242880
            || ! hash_equals($data['fingerprint'], hash('sha256', $data['mbr'].$compressed))) {
            throw ValidationException::withMessages(['checks' => 'Неверная контрольная сумма эталона.']);
        }
        $json = @gzdecode($compressed, 16777216);
        $rows = $json !== false ? json_decode($json, true, 4) : null;
        if (! is_array($rows) || ! array_is_list($rows) || count($rows) > 100000) {
            throw ValidationException::withMessages(['checks' => 'Ожидается сжатый список SHA-256.']);
        }
        $paths = [];
        foreach ($rows as $row) {
            if (! is_array($row) || ! array_is_list($row) || count($row) !== 3
                || ! is_string($row[0]) || strlen($row[0]) > 1024 || isset($paths[$row[0]])
                || ! preg_match('~\A/(?:boot|usr|opt|etc/systemd/system|home/orangepi)/~', $row[0])
                || preg_match('~[\x00-\x1f]|/(?:\.{0,2})(?:/|\z)~', $row[0])
                || ! in_array($row[1], [0, 1], true)
                || ! is_string($row[2]) || ! preg_match('/\A[a-f0-9]{64}\z/', $row[2])) {
                throw ValidationException::withMessages(['checks' => 'Некорректная запись в эталоне.']);
            }
            $paths[$row[0]] = true;
        }
        if (! isset($paths['/boot/Image'], $paths['/usr/bin/bash'])) {
            throw ValidationException::withMessages(['checks' => 'Неполный эталон O1.']);
        }
        $added = DB::table('mini_pc_references')->insertOrIgnore($data + [
            'created_at' => now(), 'files' => count($rows),
        ]);
        if (! $added && ! DB::table('mini_pc_references')->where('fingerprint', $data['fingerprint'])->exists()) {
            return response()->json(['ok' => false, 'error' => 'Эталон не сохранён.'], 500);
        }

        return response()->json(['ok' => true, 'fingerprint' => $data['fingerprint']], $added ? 201 : 200);
    }
}
