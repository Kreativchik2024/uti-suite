<?php

namespace App\Services\Space;

use Illuminate\Http\Client\ConnectionException;
use Illuminate\Http\Client\Response;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Sleep;
use Illuminate\Support\Facades\Storage;

class SpaceAssetGenerator
{
    /**
     * @return array{hash: string, path: string, mime: string, model: string, cached: bool}
     */
    public function generate(string $prompt, ?string $model = null, ?string $size = null): array
    {
        $model ??= config('space.default_model');
        $size ??= config('space.default_size');
        $account = config('space.account_id');
        $token = config('space.token');

        if (! is_string($account) || $account === '' || ! is_string($token) || $token === '') {
            throw new SpaceAssetException('Генерация изображений не настроена на сервере.', 503);
        }

        $hash = hash('sha256', $model."\0".$prompt."\0".$size);
        $cached = $this->cached($hash);
        if ($cached !== null) {
            return $cached + ['cached' => true];
        }

        try {
            $asset = $this->create($model, $prompt, $size);
        } catch (SpaceAssetException $e) {
            $fallback = config('space.fallback_model');
            if ($e->status === 429 || $model === $fallback || ! $this->canFallback($e)) {
                throw $e;
            }
            $asset = $this->create($fallback, $prompt, $size);
        }

        $directory = config('space.directory');
        $path = $directory.'/'.$hash.'.'.$asset['extension'];
        Storage::disk(config('space.disk'))->put($path, $asset['binary']);
        Storage::disk(config('space.disk'))->put($directory.'/'.$hash.'.json', json_encode([
            'path' => $path,
            'mime' => $asset['mime'],
            'model' => $asset['model'],
        ], JSON_THROW_ON_ERROR));

        return [
            'hash' => $hash,
            'path' => $path,
            'mime' => $asset['mime'],
            'model' => $asset['model'],
            'cached' => false,
        ];
    }

    /**
     * @return array{hash: string, path: string, mime: string, model: string}|null
     */
    public function cached(string $hash): ?array
    {
        if (! preg_match('/^[a-f0-9]{64}$/', $hash)) {
            return null;
        }

        $disk = Storage::disk(config('space.disk'));
        $metaPath = config('space.directory').'/'.$hash.'.json';
        if (! $disk->exists($metaPath)) {
            return null;
        }

        try {
            $meta = json_decode($disk->get($metaPath), true, 3, JSON_THROW_ON_ERROR);
        } catch (\JsonException) {
            return null;
        }

        if (! is_array($meta) || ! isset($meta['path'], $meta['mime'], $meta['model'])
            || ! is_string($meta['path']) || ! is_string($meta['mime']) || ! is_string($meta['model'])
            || basename($meta['path']) !== $hash.'.'.pathinfo($meta['path'], PATHINFO_EXTENSION)
            || ! str_starts_with($meta['path'], config('space.directory').'/') || ! $disk->exists($meta['path'])) {
            return null;
        }

        return ['hash' => $hash, 'path' => $meta['path'], 'mime' => $meta['mime'], 'model' => $meta['model']];
    }

    /**
     * @return array{binary: string, mime: string, extension: string, model: string}
     */
    private function create(string $model, string $prompt, string $size): array
    {
        $definition = config("space.models.$model");
        $dimensions = config("space.sizes.$size");
        $payload = [
            'prompt' => $prompt,
            $definition['step_parameter'] => $definition['steps'],
        ];
        if ($definition['dimensions']) {
            $payload = [...$payload, ...$dimensions];
        }
        $response = $this->send($definition, $payload);

        if ($response->status() === 429) {
            throw new SpaceAssetException('Сервис генерации временно перегружен. Попробуйте позже.', 429, 30);
        }
        if ($response->serverError()) {
            throw new SpaceAssetException('Модель генерации временно недоступна.', 502);
        }
        if (! $response->successful()) {
            throw new SpaceAssetException('Сервис генерации отклонил запрос.', 502);
        }

        $encoded = $response->json('result.image');
        if (! is_string($encoded) || $encoded === '') {
            throw new SpaceAssetException('Сервис генерации вернул неизвестный формат ответа.');
        }

        $binary = base64_decode($encoded, true);
        if ($binary === false || strlen($binary) > config('space.max_image_bytes')) {
            throw new SpaceAssetException('Сервис генерации вернул повреждённое изображение.');
        }

        $mime = (new \finfo(FILEINFO_MIME_TYPE))->buffer($binary);
        $extension = match ($mime) {
            'image/png' => 'png',
            'image/jpeg' => 'jpg',
            'image/webp' => 'webp',
            default => null,
        };
        if ($extension === null) {
            throw new SpaceAssetException('Сервис генерации вернул неподдерживаемый формат изображения.');
        }

        return ['binary' => $binary, 'mime' => $mime, 'extension' => $extension, 'model' => $model];
    }

    /**
     * @param  array{id: string, transport: string}  $definition
     * @param  array<string, int|string>  $payload
     */
    private function send(array $definition, array $payload): Response
    {
        $url = config('space.endpoint').'/'.rawurlencode(config('space.account_id')).'/ai/run/'.$definition['id'];
        $attempts = max(1, (int) config('space.attempts'));

        for ($attempt = 1; $attempt <= $attempts; $attempt++) {
            try {
                $client = Http::withToken(config('space.token'))
                    ->acceptJson()
                    ->timeout(config('space.timeout'))
                    ->connectTimeout(config('space.connect_timeout'));
                $requestPayload = $payload;
                if ($definition['transport'] === 'multipart') {
                    $client = $client->asMultipart();
                    $requestPayload = array_map(fn ($value, $name) => [
                        'name' => $name,
                        'contents' => (string) $value,
                    ], $payload, array_keys($payload));
                }
                $response = $client->post($url, $requestPayload);
            } catch (ConnectionException $e) {
                if ($attempt === $attempts) {
                    throw new SpaceAssetException('Не удалось связаться с сервисом генерации.', 502, previous: $e);
                }
                $this->backoff($attempt, null);
                continue;
            }

            if ($response->status() !== 429 || $attempt === $attempts) {
                return $response;
            }
            $this->backoff($attempt, $response);
        }

        throw new \LogicException('Unreachable retry state.');
    }

    private function backoff(int $attempt, ?Response $response): void
    {
        $retryAfter = $response?->header('Retry-After');
        $milliseconds = is_numeric($retryAfter)
            ? min(5000, max(0, (int) $retryAfter * 1000))
            : (int) config('space.backoff_ms') * (2 ** ($attempt - 1));
        if ($milliseconds > 0) {
            Sleep::usleep($milliseconds * 1000);
        }
    }

    private function canFallback(SpaceAssetException $e): bool
    {
        return $e->getPrevious() instanceof ConnectionException || $e->getMessage() === 'Модель генерации временно недоступна.';
    }
}
