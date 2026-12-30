<?php

namespace App\Events;

use Illuminate\Broadcasting\PrivateChannel;
use Illuminate\Contracts\Broadcasting\ShouldBroadcastNow;

/**
 * Метка «пульса» сменилась (App\Support\Pulse) — сразу всем открытым страницам через Reverb (WebSocket).
 * В событии нет данных — только тема и новая метка: что изменилось, страница догружает обычным запросом.
 * Канал private-pulse — только вошедшим (routes/channels.php).
 */
class PulseChanged implements ShouldBroadcastNow
{
    public function __construct(public string $topic, public string $version) {}

    public function broadcastOn(): array
    {
        return [new PrivateChannel('pulse')];
    }

    public function broadcastAs(): string
    {
        return 'pulse';
    }
}
