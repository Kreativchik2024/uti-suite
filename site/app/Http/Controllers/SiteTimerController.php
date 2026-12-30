<?php

declare(strict_types=1);

namespace App\Http\Controllers;

use App\Services\SiteTimer;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;

class SiteTimerController extends Controller
{
    public function show(SiteTimer $timer): JsonResponse
    {
        return response()->json($timer->state())->header('Cache-Control', 'no-store');
    }

    public function update(Request $request, SiteTimer $timer): JsonResponse
    {
        $data = $request->validate([
            'action' => ['required', 'string', 'in:set,reset'],
            'ends_at' => ['exclude_unless:action,set', 'required', 'date_format:Y-m-d\TH:i', 'after:now'],
        ], [
            'ends_at.required' => 'Укажите дату и время окончания.',
            'ends_at.date_format' => 'Проверьте дату и время окончания.',
            'ends_at.after' => 'Дата и время окончания должны быть в будущем.',
        ]);

        $timer->setDeadline($data['ends_at'] ?? null);

        return $this->show($timer);
    }
}
