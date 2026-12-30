<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/**
 * Станция (рабочее место флешеров) со своим ключом X-Station-Key. В базе — только sha256 ключа.
 * Ключ случайный (192 бита), поэтому быстрый sha256 без соли достаточен: подбор невозможен.
 */
class Station extends Model
{
    protected $fillable = ['name', 'key_hash', 'key_hint', 'last_used_at', 'last_ip', 'revoked_at'];

    protected $hidden = ['key_hash'];

    protected function casts(): array
    {
        return ['last_used_at' => 'datetime', 'revoked_at' => 'datetime'];
    }

    public static function hashKey(string $key): string
    {
        return hash('sha256', $key);
    }

    /** Новый ключ: [ключ (показать один раз), поля для сохранения]. */
    public static function newKey(): array
    {
        $key = bin2hex(random_bytes(24));

        return [$key, ['key_hash' => self::hashKey($key), 'key_hint' => substr($key, -4)]];
    }

    /** Действующая станция по ключу из заголовка или null. */
    public static function findByKey(string $key): ?self
    {
        if ($key === '') return null;

        return self::where('key_hash', self::hashKey($key))->whereNull('revoked_at')->first();
    }

    public function isActive(): bool
    {
        return $this->revoked_at === null;
    }

    /** Отметить обращение: не чаще раза в минуту (без записи в базу на каждый запрос). */
    public function touchUsage(?string $ip): void
    {
        if ($this->last_used_at && $this->last_used_at->gt(now()->subMinute()) && $this->last_ip === $ip) return;
        $this->forceFill(['last_used_at' => now(), 'last_ip' => $ip])->saveQuietly();
    }
}
