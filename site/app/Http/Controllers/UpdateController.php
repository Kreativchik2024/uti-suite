<?php

namespace App\Http\Controllers;

use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\File;
use Symfony\Component\HttpFoundation\Response;

/**
 * Обновления программы «УТИ Флешер». Каталог релизов — config('uti.releases_path') (не в public/).
 * Манифест подписывает владелец на своём ПК; сервер подпись не проверяет — её проверяет клиент.
 */
class UpdateController extends Controller
{
    private const VERSION_RE = '/\A\d+(\.\d+)*\z/';

    /** Манифест отдаётся как есть. */
    public function manifest(): Response
    {
        $path = $this->dir() . DIRECTORY_SEPARATOR . 'manifest.json';
        if (!is_file($path)) {
            return response()->json(['error' => 'Манифест обновления не найден.'], 404);
        }

        return response()->file($path, ['Content-Type' => 'application/json']);
    }

    public function package(string $version): Response
    {
        if (!preg_match(self::VERSION_RE, $version)) {
            return response()->json(['error' => 'Некорректная версия.'], 404);
        }

        // Только текущая версия из манифеста: старые пакеты (в них могли остаться закрытые значения) не отдаются
        $current = json_decode((string) @file_get_contents($this->dir() . DIRECTORY_SEPARATOR . 'manifest.json'), true);
        if (!is_array($current) || ($current['version'] ?? null) !== $version) {
            return response()->json(['error' => 'Пакет обновления не найден.'], 404);
        }

        $name = "UTIFlasher_{$version}.zip";
        $path = $this->dir() . DIRECTORY_SEPARATOR . $name;
        if (!is_file($path)) {
            return response()->json(['error' => 'Пакет обновления не найден.'], 404);
        }

        return response()->file($path, [
            'Content-Type' => 'application/zip',
            'Content-Disposition' => 'attachment; filename="' . $name . '"',
        ]);
    }

    /** Загрузка релиза администратором: manifest.json + UTIFlasher_{version}.zip. Старые пакеты удаляются. */
    public function upload(Request $r): JsonResponse
    {
        $data = $r->validate([
            'manifest' => ['required', 'file', 'max:64'],
            'package' => ['required', 'file', 'max:307200'],
        ]);

        $manifestFile = $data['manifest'];
        $package = $data['package'];
        $manifestBytes = (string) file_get_contents($manifestFile->getRealPath());
        $manifest = json_decode($manifestBytes, true);

        if (!is_array($manifest)
            || !is_string($manifest['version'] ?? null) || !preg_match(self::VERSION_RE, $manifest['version'])
            || !is_string($manifest['sha256'] ?? null)
            || !is_int($manifest['size'] ?? null)) {
            return response()->json(['error' => 'Некорректный manifest.json: нужны version, sha256 и size.'], 422);
        }

        $version = $manifest['version'];
        if ($package->getClientOriginalName() !== "UTIFlasher_{$version}.zip") {
            return response()->json(['error' => "Имя пакета должно быть UTIFlasher_{$version}.zip (как version в манифесте)."], 422);
        }

        $path = $package->getRealPath();
        if (filesize($path) !== $manifest['size']) {
            return response()->json(['error' => 'Размер пакета не совпадает с манифестом.'], 422);
        }
        if (!hash_equals(strtolower($manifest['sha256']), hash_file('sha256', $path))) {
            return response()->json(['error' => 'SHA-256 пакета не совпадает с манифестом.'], 422);
        }
        if (file_get_contents($path, false, null, 0, 2) !== 'PK') {
            return response()->json(['error' => 'Пакет должен быть zip-архивом.'], 422);
        }

        $dir = $this->dir();
        File::ensureDirectoryExists($dir);
        $package->move($dir, "UTIFlasher_{$version}.zip");

        $tmp = $dir . DIRECTORY_SEPARATOR . 'manifest.json.tmp';
        file_put_contents($tmp, $manifestBytes);
        rename($tmp, $dir . DIRECTORY_SEPARATOR . 'manifest.json');

        // старые пакеты больше не нужны (отдаётся только текущая версия) — не хранить их на сервере
        foreach (glob($dir . DIRECTORY_SEPARATOR . 'UTIFlasher_*.zip') ?: [] as $old) {
            if (basename($old) !== "UTIFlasher_{$version}.zip") @unlink($old);
        }

        return response()->json(['ok' => true, 'version' => $version, 'size' => $manifest['size'], 'sha256' => strtolower($manifest['sha256'])], 201);
    }

    private function dir(): string
    {
        return rtrim((string) config('uti.releases_path'), '\\/');
    }
}
