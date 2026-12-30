<?php

namespace App\Http\Controllers;

use App\Http\Requests\SpaceAssetRequest;
use App\Services\Space\SpaceAssetException;
use App\Services\Space\SpaceAssetGenerator;
use Illuminate\Http\JsonResponse;
use Illuminate\Support\Facades\Storage;
use Symfony\Component\HttpFoundation\BinaryFileResponse;

class SpaceAssetController extends Controller
{
    public function store(SpaceAssetRequest $request, SpaceAssetGenerator $generator): JsonResponse
    {
        $data = $request->validated();

        try {
            $asset = $generator->generate($data['prompt'], $data['model'] ?? null, $data['size'] ?? null);
        } catch (SpaceAssetException $e) {
            $response = response()->json(['message' => $e->getMessage()], $e->status);
            if ($e->retryAfter !== null) {
                $response->header('Retry-After', (string) $e->retryAfter);
            }

            return $response;
        }

        return response()->json([
            'url' => route('space.asset.show', $asset['hash']),
            'cached' => $asset['cached'],
        ], $asset['cached'] ? 200 : 201);
    }

    public function show(string $hash, SpaceAssetGenerator $generator): BinaryFileResponse
    {
        $asset = $generator->cached($hash);
        abort_if($asset === null, 404);

        return response()->file(Storage::disk(config('space.disk'))->path($asset['path']), [
            'Content-Type' => $asset['mime'],
            'Cache-Control' => 'public, max-age=31536000, immutable',
            'X-Content-Type-Options' => 'nosniff',
        ]);
    }
}
