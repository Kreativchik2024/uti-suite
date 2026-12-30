<?php

declare(strict_types=1);

namespace App\Services;

use App\Models\Setting;
use Illuminate\Support\Carbon;

class SiteTimer
{
    private const KEY = 'site.timer.ends_at';

    /** @return array{ends_at:?string, remaining:int, now:int} Остаток в миллисекундах по часам сервера. */
    public function state(): array
    {
        $now = now();
        $end = (int) Setting::get(self::KEY, 0);

        return [
            'ends_at' => $end ? $now->copy()->setTimestamp($end)->format('Y-m-d\TH:i') : null,
            'remaining' => max(0, $end * 1000 - $now->getTimestampMs()),
            'now' => $now->getTimestampMs(),
        ];
    }

    public function setDeadline(?string $deadline): void
    {
        Setting::set(self::KEY, $deadline ? Carbon::parse($deadline)->getTimestamp() : 0);
    }
}
