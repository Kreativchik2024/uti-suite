<?php

namespace App\Services;

use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Storage;

/**
 * Профиль прошивки камер (раздел «Камера» УТИ Флешера) — общий для всех рабочих мест:
 *  - файлы: прошивка дневной камеры (.bin), прошивка тепловизора (.img), конфигурация дневной камеры (.backup);
 *    по каждому виду можно загрузить несколько, один из них — рабочий;
 *  - параметры (сеть, версия ПО, зум, тайм-ауты).
 * Хранение — storage (диск local): camera_profile/settings.json и camera_profile/<вид>/<файл>.
 * Флешер скачивает профиль и рабочие файлы, держит копию и работает по ней без связи; значения с сайта главнее локальных.
 */
class CameraProfile
{
    public const DIR = 'camera_profile';

    /** Виды файлов: ключ = поле Settings во флешере. */
    public const FILES = [
        'day_fw'     => ['label' => 'Прошивка дневной камеры', 'ext' => ['bin'], 'max_mb' => 200],
        'thermal_fw' => ['label' => 'Прошивка тепловизора', 'ext' => ['img'], 'max_mb' => 50],
        'day_cfg'    => ['label' => 'Конфигурация дневной камеры', 'ext' => ['backup'], 'max_mb' => 20],
    ];

    /** Параметры: ключ = поле Settings во флешере. type: int | num | bool | str. */
    public const PARAMS = [
        'Сеть' => [
            'old_ip' => ['label' => 'Заводской IP камеры', 'type' => 'str'],
            'new_ip' => ['label' => 'Новый IP камеры', 'type' => 'str'],
            'new_gw' => ['label' => 'Шлюз', 'type' => 'str'],
        ],
        'Проверки' => [
            'expected_fw_version' => ['label' => 'Версия ПО дневной камеры после прошивки', 'type' => 'str'],
            'require_arrow'       => ['label' => 'Требовать стрелку «вверх» на снимке', 'type' => 'bool'],
            'verify_reboot'       => ['label' => 'Перезагрузить камеру перед итоговой проверкой', 'type' => 'bool'],
            'zoom_hold'           => ['label' => 'Зум: держать, c', 'type' => 'num'],
            'zoom_speed'          => ['label' => 'Зум: скорость (1–8)', 'type' => 'int'],
            'focus_settle'        => ['label' => 'Фокус: пауза после зума, c', 'type' => 'num'],
            'focus_timeout'       => ['label' => 'Фокус: ждать не больше, c', 'type' => 'num'],
        ],
        'Тайм-ауты' => [
            'upgrade_timeout'      => ['label' => 'Прошивка дневной камеры, c', 'type' => 'int'],
            'reboot_timeout'       => ['label' => 'Перезагрузка, c', 'type' => 'int'],
            'thermal_usb_fallback' => ['label' => 'Тепловизор: по сети не вышло — прошить по USB Type-C', 'type' => 'bool'],
            'thermal_usb_wait'     => ['label' => 'Тепловизор: ждать подключения Type-C, c', 'type' => 'int'],
        ],
    ];

    private function log(string $action, string $summary, array $changes = []): void
    {
        \App\Models\AuditLog::write('camera_profile', $action, $summary,
            ['subject_type' => 'camera_profile', 'changes' => $changes ?: null, 'section_id' => null]);
    }

    /** Подписи полей для истории изменений. */
    public static function labels(): array
    {
        return array_map(fn ($p) => $p['label'], self::flatParams()) + array_map(fn ($f) => $f['label'], self::FILES);
    }

    private static function show(mixed $v): string
    {
        return is_bool($v) ? ($v ? 'да' : 'нет') : (string) $v;
    }

    private function disk()
    {
        return Storage::disk('local');
    }

    public static function flatParams(): array
    {
        return array_merge(...array_values(self::PARAMS));
    }

    public static function kind(string $kind): array
    {
        abort_unless(isset(self::FILES[$kind]), 404);

        return self::FILES[$kind];
    }

    public function settings(): array
    {
        $raw = $this->disk()->exists(self::DIR . '/settings.json')
            ? json_decode($this->disk()->get(self::DIR . '/settings.json'), true) ?: [] : [];
        $params = [];
        foreach (array_keys(self::flatParams()) as $k) {
            // значений по умолчанию нет: всё вводится на сайте вручную, незаданное — null
            $params[$k] = $raw['params'][$k] ?? null;
        }

        return ['params' => $params, 'saved' => isset($raw['params']), 'active' => $raw['active'] ?? [],
                'updated_at' => $raw['updated_at'] ?? null, 'updated_by' => $raw['updated_by'] ?? null];
    }

    private function save(array $s, ?string $by): void
    {
        $raw = $this->disk()->exists(self::DIR . '/settings.json')
            ? json_decode($this->disk()->get(self::DIR . '/settings.json'), true) ?: [] : [];
        $out = ['active' => $s['active'], 'updated_at' => now()->toIso8601String(), 'updated_by' => $by];
        if (!empty($s['saved']) || isset($raw['params'])) $out['params'] = $s['params'];   // параметры — только после «Сохранить»
        $this->disk()->put(self::DIR . '/settings.json', json_encode($out, JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT));
    }

    public function saveParams(array $input, ?string $by): void
    {
        $s = $this->settings();
        $before = $s['params'];
        $wasSaved = $s['saved'];
        foreach (self::flatParams() as $k => $p) {
            $v = $input[$k] ?? null;
            $s['params'][$k] = match ($p['type']) {
                'bool' => (bool) $v,
                'int'  => (int) $v,
                'num'  => is_numeric($v) && (float) $v == (int) $v ? (int) $v : (float) $v,
                default => trim((string) $v),
            };
        }
        $s['saved'] = true;
        $this->save($s, $by);

        $changes = [];
        foreach ($s['params'] as $k => $v) {
            if (self::show($before[$k] ?? null) !== self::show($v)) $changes[$k] = [self::show($before[$k] ?? null), self::show($v)];
        }
        if ($changes || !$wasSaved) {
            $this->log('updated', 'Параметры прошивки камер: ' . ($changes ? 'изменено ' . count($changes) : 'сохранены'), $changes);
        }
    }

    /** @return array<int, array{name: string, size: int, mtime: int, active: bool}> */
    public function files(string $kind): array
    {
        self::kind($kind);
        $active = $this->settings()['active'][$kind] ?? null;
        $out = [];
        foreach ($this->disk()->files(self::DIR . '/' . $kind) as $f) {
            $out[] = ['name' => basename($f), 'size' => $this->disk()->size($f), 'mtime' => $this->disk()->lastModified($f),
                      'active' => basename($f) === $active];
        }
        usort($out, fn ($a, $b) => $b['mtime'] <=> $a['mtime']);

        return $out;
    }

    /** Имя файла — как загрузили (без путей и опасных знаков); первый файл вида — сразу рабочий. */
    public function store(string $kind, UploadedFile $file, bool $makeActive, ?string $by): string
    {
        $k = self::kind($kind);
        $ext = strtolower($file->getClientOriginalExtension());
        if (!in_array($ext, $k['ext'], true)) {
            throw new \InvalidArgumentException("{$k['label']}: нужен файл ." . implode(' / .', $k['ext']));
        }
        $base = preg_replace('/[^A-Za-z0-9._-]+/', '_', pathinfo($file->getClientOriginalName(), PATHINFO_FILENAME));
        $name = trim($base, '._') !== '' ? trim($base, '._') . '.' . $ext : 'file_' . date('Ymd_His') . '.' . $ext;
        $file->storeAs(self::DIR . '/' . $kind, $name, 'local');
        $s = $this->settings();
        $was = $s['active'][$kind] ?? null;
        if ($makeActive || !$was) {
            $s['active'][$kind] = $name;
            $this->save($s, $by);
        }
        $this->log('created', "{$k['label']}: загружен {$name}" . (($s['active'][$kind] ?? null) === $name && $was !== $name ? ' — рабочий' : ''),
                   [$kind => [$was, $s['active'][$kind] ?? null]]);

        return $name;
    }

    public function activate(string $kind, string $name, ?string $by): void
    {
        $k = self::kind($kind);
        abort_unless($this->disk()->exists(self::DIR . "/$kind/" . basename($name)), 404);
        $s = $this->settings();
        $was = $s['active'][$kind] ?? null;
        $s['active'][$kind] = basename($name);
        $this->save($s, $by);
        if ($was !== basename($name)) $this->log('updated', "{$k['label']}: рабочий {$s['active'][$kind]}", [$kind => [$was, basename($name)]]);
    }

    public function delete(string $kind, string $name, ?string $by): void
    {
        $k = self::kind($kind);
        $this->disk()->delete(self::DIR . "/$kind/" . basename($name));
        $s = $this->settings();
        if (($s['active'][$kind] ?? null) === basename($name)) {
            $s['active'][$kind] = null;
            $this->save($s, $by);
        }
        $this->log('deleted', "{$k['label']}: удалён " . basename($name), [$kind => [basename($name), null]]);
    }

    public function path(string $kind, ?string $name = null): ?string
    {
        self::kind($kind);
        $name = basename($name ?? (string) ($this->settings()['active'][$kind] ?? ''));
        $p = self::DIR . "/$kind/" . $name;

        return $name !== '' && $this->disk()->exists($p) ? $p : null;
    }

    /** Для флешера: параметры (null — на сайте ещё не сохраняли) + рабочие файлы (имя, размер, sha256). */
    public function forStation(): array
    {
        $s = $this->settings();
        $files = [];
        foreach (array_keys(self::FILES) as $kind) {
            $p = $this->path($kind);
            $files[$kind] = $p ? ['name' => basename($p), 'size' => $this->disk()->size($p),
                                  'mtime' => $this->disk()->lastModified($p),
                                  'sha256' => hash_file('sha256', $this->disk()->path($p))] : null;
        }

        return ['params' => $s['saved'] ? $s['params'] : null, 'files' => $files, 'updated_at' => $s['updated_at']];
    }
}
