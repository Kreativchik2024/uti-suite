<?php

/*
 * УТИ Флешер: лицензии станций и обновления программы.
 * Приватный ключ лицензий на сервере не хранится — только публичный (проверка подписи ключей и манифеста).
 */
return [

    // Ключ подписи ТОКЕНОВ сервера (Ed25519, PEM PKCS8) — файл вне папки проекта.
    'token_key_file' => env('UTI_TOKEN_KEY_FILE', ''),

    // Публичный ключ токенов (hex) — сверяется с ключом из файла при каждой подписи.
    'token_public_key' => env('UTI_TOKEN_PUBLIC_KEY', ''),

    // Публичный ключ лицензий (Ed25519, hex) — из licensing/utilic/pubkey.py.
    'license_public_key' => env('UTI_LICENSE_PUBLIC_KEY', ''),

    // Админ-маршруты /api/admin/*: только токен (заголовок X-Admin-Token).
    'admin_token' => env('UTI_ADMIN_TOKEN', ''),

    // Каталог релизов: manifest.json и UTIFlasher_{version}.zip. Не в public/.
    'releases_path' => storage_path('app/releases'),

    // Манифест и пакет обновления — только с действующим токеном лицензии (заголовки X-License-Token + X-Machine-Code,
    // как токен в /counters). false — мягкий режим: без токена или с плохим токеном отдаётся, но пишется в журнал
    // (флешеры до версии с передачей токена). Включить, когда все копии обновятся.
    'update_require_token' => (bool) env('UTI_UPDATE_REQUIRE_TOKEN', false),
];
