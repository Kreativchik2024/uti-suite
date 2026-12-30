<?php

namespace App\Services;

use RuntimeException;

/**
 * Токен станции: base64url(JSON) . base64url(подпись Ed25519 над байтами JSON).
 * Подписывает сервер ключом из UTI_TOKEN_KEY_FILE.
 */
class Token
{
    public const VERSION = 1;

    /** Выдаёт токен: $until — 'YYYY-MM-DD', $machine — код ПК в формате XXXX-XXXX-XXXX-XXXX. */
    public static function issue(int $serial, string $machine, array $modules, string $until): string
    {
        $json = json_encode([
            'v' => self::VERSION,
            'serial' => $serial,
            'machine' => $machine,
            'modules' => array_values($modules),
            'until' => $until,
            'server_time' => now()->utc()->toIso8601String(),
        ], JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);

        $signature = sodium_crypto_sign_detached($json, self::secretKey());

        return self::b64($json) . '.' . self::b64($signature);
    }

    /** Проверяет подпись и версию. Возвращает данные токена или null, если токен не подлинный. */
    public static function read(string $token): ?array
    {
        $parts = explode('.', $token);
        if (count($parts) !== 2) {
            return null;
        }

        $json = self::unb64($parts[0]);
        $signature = self::unb64($parts[1]);
        if ($json === null || $signature === null || strlen($signature) !== SODIUM_CRYPTO_SIGN_BYTES) {
            return null;
        }

        $publicKey = hex2bin((string) config('uti.token_public_key'));
        if ($publicKey === false || !sodium_crypto_sign_verify_detached($signature, $json, $publicKey)) {
            return null;
        }

        $data = json_decode($json, true);

        return is_array($data) && ($data['v'] ?? null) === self::VERSION ? $data : null;
    }

    /** Секретная часть ключа из PEM (последние 32 байта PKCS8 — seed). Проверяет соответствие публичному ключу. */
    private static function secretKey(): string
    {
        $file = (string) config('uti.token_key_file');
        if ($file === '' || !is_file($file)) {
            throw new RuntimeException('Не найден ключ подписи токенов (UTI_TOKEN_KEY_FILE).');
        }

        $pem = (string) file_get_contents($file);
        if (!preg_match('/-----BEGIN PRIVATE KEY-----(.+?)-----END PRIVATE KEY-----/s', $pem, $m)) {
            throw new RuntimeException('Ключ подписи токенов: ожидается PEM PKCS8.');
        }

        $der = base64_decode(preg_replace('/\s+/', '', $m[1]), true);
        if ($der === false || strlen($der) < SODIUM_CRYPTO_SIGN_SEEDBYTES) {
            throw new RuntimeException('Ключ подписи токенов повреждён.');
        }

        $keypair = sodium_crypto_sign_seed_keypair(substr($der, -SODIUM_CRYPTO_SIGN_SEEDBYTES));
        if (!hash_equals((string) config('uti.token_public_key'), bin2hex(sodium_crypto_sign_publickey($keypair)))) {
            throw new RuntimeException('Ключ подписи токенов не соответствует публичному ключу токенов.');
        }

        return sodium_crypto_sign_secretkey($keypair);
    }

    private static function b64(string $bytes): string
    {
        return rtrim(strtr(base64_encode($bytes), '+/', '-_'), '=');
    }

    private static function unb64(string $text): ?string
    {
        $raw = base64_decode(strtr($text, '-_', '+/') . str_repeat('=', (4 - strlen($text) % 4) % 4), true);

        return $raw === false ? null : $raw;
    }
}
