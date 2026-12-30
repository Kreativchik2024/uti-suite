<?php

namespace App\Services;

use Carbon\Carbon;

/**
 * Ключ лицензии «УТИ Флешер»: разбор, проверка подписи и кода компьютера.
 * Повторяет licensing/utilic/core.py (parse_key, code_to_hash): base32 без «=», 135 знаков, группы по 5 через «-».
 * Payload (20 байт, big-endian): версия 1 | хеш ПК 10 | биты разделов 1 | выдан 2 | до 2 | номер 4; далее подпись Ed25519 64.
 */
class LicenseKey
{
    public const VERSION = 1;
    public const KEY_CHARS = 135;
    public const MODULES = ['camera' => 1, 'manet' => 2, 'minipc' => 4];

    private const PAYLOAD_BYTES = 20;
    private const EPOCH = '2026-01-01';
    private const B32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
    private const CYR_TO_LAT = [
        'А' => 'A', 'В' => 'B', 'Е' => 'E', 'К' => 'K', 'М' => 'M', 'Н' => 'H',
        'О' => 'O', 'Р' => 'P', 'С' => 'C', 'Т' => 'T', 'Х' => 'X', 'У' => 'Y',
    ];

    /**
     * Проверка подписи и разбор. Код ПК и срок здесь не проверяются.
     *
     * @return array{machine:string,modules:array,issued:string,until:string,serial:int}
     *
     * @throws LicenseException
     */
    public static function parse(string $key): array
    {
        $s = self::normalize($key);
        if (strlen($s) === 16) {
            throw new LicenseException('это код компьютера, а не ключ. Код отправьте владельцу программы, а сюда вставьте '
                . 'полученный от него ключ — он длинный (' . self::KEY_CHARS . ' знаков, группы по 5)');
        }
        if (strlen($s) !== self::KEY_CHARS) {
            throw new LicenseException('ключ неполный: ' . strlen($s) . ' знаков из ' . self::KEY_CHARS
                . ' — скопируйте его целиком');
        }

        $raw = self::base32Decode($s);
        if ($raw === null || strlen($raw) !== self::PAYLOAD_BYTES + SODIUM_CRYPTO_SIGN_BYTES) {
            throw new LicenseException('ключ повреждён — скопируйте его целиком');
        }

        $payload = substr($raw, 0, self::PAYLOAD_BYTES);
        if (!self::verifySignature($payload, substr($raw, self::PAYLOAD_BYTES))) {
            throw new LicenseException('ключ не подлинный (подпись не сходится)');
        }

        $version = ord($payload[0]);
        if ($version !== self::VERSION) {
            throw new LicenseException("ключ для другой версии программы ({$version})");
        }

        $bits = ord($payload[11]);
        $epoch = Carbon::parse(self::EPOCH);

        return [
            'machine' => self::encodeMachine(substr($payload, 1, 10)),
            'modules' => array_keys(array_filter(self::MODULES, fn (int $bit) => ($bits & $bit) !== 0)),
            'issued' => $epoch->copy()->addDays(unpack('n', substr($payload, 12, 2))[1])->toDateString(),
            'until' => $epoch->copy()->addDays(unpack('n', substr($payload, 14, 2))[1])->toDateString(),
            'serial' => unpack('N', substr($payload, 16, 4))[1],
        ];
    }

    /** Ключ из буфера обмена: верхний регистр, кириллица → латиница, только буквы и цифры. */
    public static function normalize(string $key): string
    {
        $s = strtr(mb_strtoupper($key, 'UTF-8'), self::CYR_TO_LAT);

        return preg_replace('/[^A-Z0-9]/', '', $s);
    }

    /** Код ПК от оператора (XXXX-XXXX-XXXX-XXXX или 16 знаков) → 16 знаков без «-». */
    public static function normalizeMachine(string $code): string
    {
        $s = strtoupper(str_replace(['-', ' '], '', $code));
        if (!preg_match('/\A[A-Z2-7]{16}\z/', $s)) {
            throw new LicenseException('код компьютера — 16 знаков (XXXX-XXXX-XXXX-XXXX)');
        }

        return $s;
    }

    /** 16 знаков → XXXX-XXXX-XXXX-XXXX. */
    public static function groupMachine(string $raw): string
    {
        return implode('-', str_split($raw, 4));
    }

    /** 10 байт хеша ПК → 16 знаков base32. */
    public static function encodeMachine(string $hash): string
    {
        return self::base32Encode($hash);
    }

    public static function base32Encode(string $bytes): string
    {
        $bits = '';
        foreach (str_split($bytes) as $ch) {
            $bits .= str_pad(decbin(ord($ch)), 8, '0', STR_PAD_LEFT);
        }

        $out = '';
        foreach (str_split($bits, 5) as $chunk) {
            $out .= self::B32[bindec(str_pad($chunk, 5, '0'))];
        }

        return $out;
    }

    private static function base32Decode(string $s): ?string
    {
        $bits = '';
        for ($i = 0, $n = strlen($s); $i < $n; $i++) {
            $value = strpos(self::B32, $s[$i]);
            if ($value === false) {
                return null;
            }
            $bits .= str_pad(decbin($value), 5, '0', STR_PAD_LEFT);
        }

        $out = '';
        for ($i = 0, $n = strlen($bits); $i + 8 <= $n; $i += 8) {
            $out .= chr(bindec(substr($bits, $i, 8)));
        }

        return $out;
    }

    private static function verifySignature(string $payload, string $sig): bool
    {
        $publicKey = hex2bin((string) config('uti.license_public_key'));

        return $publicKey !== false
            && strlen($publicKey) === SODIUM_CRYPTO_SIGN_PUBLICKEYBYTES
            && sodium_crypto_sign_verify_detached($sig, $payload, $publicKey);
    }
}
