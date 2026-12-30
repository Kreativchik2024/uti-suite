<?php

declare(strict_types=1);

namespace App\Http\Controllers;

use App\Http\Middleware\LicenseTokenForUpdates;
use App\Models\Setting;
use App\Models\Station;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\File;
use Illuminate\Support\Facades\Storage;

class CameraTrainingController extends Controller
{
    public const DEFAULT_TRAINER = -1;

    public const TRAINER_PC = 'TRAINING-PC';

    private const MACHINE = 'EXAMPLE-NOT-CONFIGURED';

    /** Имена соответствуют формату обмена flasher/sync.py. */
    private const SAMPLE = 'samples/[0-9]+-[a-f0-9]{12}';

    private const CHECK = 'checks/[0-9]+-[A-Za-z0-9_-]{1,80}/[0-9]{4}-[0-9]{2}-[0-9]{2}/[A-Za-z0-9_-]{1,160}';

    private const IMAGE = '[A-Za-z0-9_-]{1,120}\.(?:jpg|jpeg|png)';

    private const MODEL = 'model/shared_model.json';

    public function __invoke(Request $request): JsonResponse
    {
        $station = $request->attributes->get('station');
        abort_unless($station instanceof Station, 403, 'Для обучения нужен индивидуальный ключ станции.');
        $data = $request->validate([
            'action' => ['required', 'in:status,list,read,write,ack'],
            'path' => ['required_unless:action,status', 'string', 'max:320'],
            'data' => ['nullable', 'string', 'max:11184812'],
        ]);
        $action = $data['action'];
        $trainerId = (int) Setting::get('camera.trainer_station', self::DEFAULT_TRAINER);
        $trainer = $trainerId === $station->id;
        if ($trainerId === self::DEFAULT_TRAINER) {
            $trainer = $request->header('X-Machine-Code') === self::MACHINE
                && LicenseTokenForUpdates::check((string) $request->header('X-License-Token'), self::MACHINE) === null;
        }
        if ($action === 'status') {
            return response()->json(['ok' => true, 'station' => $station->id, 'trainer' => $trainer,
                'license_trainer' => $trainerId === self::DEFAULT_TRAINER,
                'trainer_name' => $trainerId === self::DEFAULT_TRAINER ? self::TRAINER_PC
                    : Station::whereNull('revoked_at')->whereKey($trainerId)->value('name')]);
        }

        $path = $data['path'];
        $sample = self::SAMPLE;
        $check = self::CHECK;
        $image = self::IMAGE;
        $own = str_starts_with($path, "samples/{$station->id}-") || str_starts_with($path, "checks/{$station->id}-");
        $disk = Storage::disk('local');
        $key = 'camera-training/'.$path;

        if ($action === 'list') {
            $images = preg_match("~\\A$sample/(zoom|thermal)/img\\z~", $path);
            $record = preg_match("~\\A$check\\z~", $path);
            $folders = preg_match('~\A(?:samples|checks(?:/[0-9]+-[A-Za-z0-9_-]{1,80}(?:/[0-9]{4}-[0-9]{2}-[0-9]{2})?)?)\z~', $path);
            abort_unless(($images && $own) || ($trainer && ($folders || $record)), 403);
            $items = $folders ? $disk->directories($key) : $disk->files($key);

            return response()->json(['ok' => true, 'items' => array_values(array_filter(array_map('basename', $items),
                static fn (string $item): bool => ! str_starts_with($item, '.')))]);
        }
        if ($action === 'ack') {
            abort_unless($trainer && preg_match("~\\A$check\\z~", $path), 403);
            abort_unless($disk->exists($key.'/result.json') && $disk->deleteDirectory($key), 409);

            return response()->json(['ok' => true]);
        }

        $model = $path === self::MODEL;
        $file = preg_match("~\\A(?:$sample/(?:info\\.json|(?:zoom|thermal)/(?:samples\\.jsonl|img/$image))|$check/(?:result\\.json|day\\.jpg|thermal\\.jpg|zoom_(?:before|in|out)\\.jpg))\\z~", $path);
        if ($action === 'read') {
            abort_unless($model || ($trainer && $file), 403);
            $bytes = $disk->get($key);

            return response()->json(['ok' => true, 'data' => $bytes === null ? null : base64_encode($bytes)]);
        }
        abort_unless(($model && $trainer) || ($file && $own), 403);
        abort_unless(array_key_exists('data', $data), 422);
        $bytes = base64_decode($data['data'] ?? '', true);
        abort_if($bytes === false || strlen($bytes) > 8388608, 422);
        $this->validateContent($path, $bytes);
        $target = $disk->path($key);
        File::ensureDirectoryExists(dirname($target));
        File::replace($target, $bytes);

        return response()->json(['ok' => true]);
    }

    private function validateContent(string $path, string $bytes): void
    {
        if (str_ends_with($path, '.jsonl')) {
            foreach (explode("\n", trim($bytes)) as $line) {
                if ($line === '') {
                    continue;
                }
                $row = json_decode($line, true, 32);
                abort_unless(is_string($row['key'] ?? null) && is_string($row['id'] ?? null)
                    && is_bool($row['good'] ?? null) && is_array($row['features'] ?? null)
                    && is_array($row['images'] ?? null), 422);
                foreach ($row['images'] as $name) {
                    abort_unless(is_string($name) && preg_match('~\Aimg/'.self::IMAGE.'\z~', $name), 422);
                }
            }
        } elseif (str_ends_with($path, '.json')) {
            $json = json_decode($bytes, true, 32);
            abort_unless(is_array($json), 422);
            if ($path === self::MODEL) {
                abort_unless(is_array($json['models']['thermal']['w'] ?? $json['models']['zoom']['w'] ?? null), 422);
            }
        } else {
            $size = @getimagesizefromstring($bytes);
            abort_unless($size && in_array($size[2], [IMAGETYPE_JPEG, IMAGETYPE_PNG], true)
                && $size[0] * $size[1] <= 24000000, 422);
        }
    }
}
