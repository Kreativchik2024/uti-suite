<?php

namespace App\Services\Space;

use RuntimeException;
use Throwable;

class SpaceAssetException extends RuntimeException
{
    public function __construct(string $message, public readonly int $status = 502, public readonly ?int $retryAfter = null, ?Throwable $previous = null)
    {
        parent::__construct($message, 0, $previous);
    }
}
