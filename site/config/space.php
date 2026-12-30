<?php

return [
    'account_id' => env('CLOUDFLARE_ACCOUNT_ID'),
    'token' => env('CLOUDFLARE_AI_TOKEN'),
    'endpoint' => 'https://api.cloudflare.com/client/v4/accounts',
    'default_model' => 'flux-1-schnell',
    'fallback_model' => 'sdxl',
    'models' => [
        'flux-2-klein-4b' => [
            'id' => '@cf/black-forest-labs/flux-2-klein-4b',
            'steps' => 4,
            'step_parameter' => 'steps',
            'transport' => 'multipart',
            'dimensions' => true,
        ],
        'flux-1-schnell' => [
            'id' => '@cf/black-forest-labs/flux-1-schnell',
            'steps' => 4,
            'step_parameter' => 'steps',
            'transport' => 'json',
            'dimensions' => false,
        ],
        'flux-2-dev' => [
            'id' => '@cf/black-forest-labs/flux-2-dev',
            'steps' => 8,
            'step_parameter' => 'steps',
            'transport' => 'multipart',
            'dimensions' => true,
        ],
        'sdxl' => [
            'id' => '@cf/stabilityai/stable-diffusion-xl-base-1.0',
            'steps' => 8,
            'step_parameter' => 'num_steps',
            'transport' => 'json',
            'dimensions' => true,
        ],
    ],
    'sizes' => [
        '512x512' => ['width' => 512, 'height' => 512],
        '768x768' => ['width' => 768, 'height' => 768],
        '1024x1024' => ['width' => 1024, 'height' => 1024],
        '1536x864' => ['width' => 1536, 'height' => 864],
    ],
    'default_size' => '1024x1024',
    'timeout' => 90,
    'connect_timeout' => 10,
    'attempts' => 3,
    'backoff_ms' => (int) env('CLOUDFLARE_AI_BACKOFF_MS', 250),
    'max_image_bytes' => 12 * 1024 * 1024,
    'disk' => 'local',
    'directory' => 'space-assets',
];
