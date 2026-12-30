<?php

namespace App\Services;

use App\Models\AuditLog;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Storage;

/**
 * Профиль прошивки модулей связи (MANET Flasher) — общий для всех рабочих мест:
 *  - значения из инструкции (частота, аттенюации, калибровка, DHCP, Data Cache, UART, мощность…);
 *  - файлы бэкапа .msconf («Update All Nodes → Import»), один из них — рабочий.
 * Хранение — storage (диск local): comm_profile/settings.json и comm_profile/msconf/*.msconf.
 */
class CommProfile
{
    public const DIR = 'comm_profile';

    /** Параметры: ключ = поле Target во флешере. type: int | num | bool | str. */
    public const PARAMS = [
        'RF Measurement' => [
            'rf_freq_mhz' => ['label' => 'RF Frequency, МГц', 'type' => 'num'],
            'rf_atten' => ['label' => 'TX1 / TX2 RF Attenuation, dB', 'type' => 'int'],
            'min_atten' => ['label' => 'Minimum Attenuation Value, dB', 'type' => 'int'],
            'tfci' => ['label' => 'TCFI Value', 'type' => 'int'],
        ],
        'RF Power Calibration' => [
            'power_max_mw' => ['label' => 'Maximum RF Tx Power, мВт', 'type' => 'int'],
            'freq_min_mhz' => ['label' => 'Start Frequency, МГц', 'type' => 'num'],
            'freq_max_mhz' => ['label' => 'End Frequency, МГц', 'type' => 'num'],
            'cal_atten' => ['label' => 'RF Attenuation TX1 / TX2, dB', 'type' => 'int'],
        ],
        'Сеть и порты' => [
            'factory_ip' => ['label' => 'Заводской IP модуля', 'type' => 'str'],
            'net_prefix' => ['label' => 'Сеть модулей (без последнего числа)', 'type' => 'str'],
            'nw_mask' => ['label' => 'Маска', 'type' => 'str'],
            'blocked' => ['label' => 'Запрещённые номера IP', 'type' => 'str'],
            'dhcp_server' => ['label' => 'DHCP-сервер включён', 'type' => 'bool'],
            'data_cache' => ['label' => 'Data Cache, мс', 'type' => 'int'],
            'uart0_port' => ['label' => 'UART0 — Tcp Server, порт', 'type' => 'int'],
            'uart1_port' => ['label' => 'UART1 — Tcp Server, порт', 'type' => 'int'],
        ],
        'Мощность и проверки' => [
            'final_power_mw' => ['label' => 'Итоговая мощность антенн, мВт', 'type' => 'num'],
            'test_power_mw' => ['label' => 'Проверка мощностью, мВт', 'type' => 'num'],
            'test_power_hold' => ['label' => 'Проверка мощностью — держать, c', 'type' => 'int'],
            'stock_max_nodes' => ['label' => 'Стоковая лицензия — узлов не больше', 'type' => 'int'],
            'topology_first_wait' => ['label' => 'Топология: ждать до перезагрузки, c', 'type' => 'int'],
            'topology_wait' => ['label' => 'Топология: ждать после перезагрузки, c', 'type' => 'int'],
            'topology_reboots' => ['label' => 'Топология: перезагрузок', 'type' => 'int'],
        ],
        'Наклейка' => [
            'label_freq' => ['label' => 'Диапазон частот на наклейке', 'type' => 'str'],
        ],
    ];

    /** Журнал действий: «было → стало» по параметрам, загрузка / выбор / удаление бэкапов. */
    private function log(string $action, string $summary, array $changes = []): void
    {
        AuditLog::write('comm_profile', $action, $summary,
            ['subject_type' => 'comm_profile', 'changes' => $changes ?: null, 'section_id' => null]);
    }

    /** Подписи полей для истории изменений. */
    public static function labels(): array
    {
        return array_map(fn ($p) => $p['label'], self::flatParams()) + ['active' => 'Рабочий бэкап', 'msconf' => 'Файл .msconf'];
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

    public function settings(): array
    {
        $raw = $this->disk()->exists(self::DIR.'/settings.json')
            ? json_decode($this->disk()->get(self::DIR.'/settings.json'), true) ?: [] : [];
        $params = [];
        foreach (array_keys(self::flatParams()) as $k) {
            // значений по умолчанию нет: всё вводится на сайте вручную, незаданное — null
            $params[$k] = $raw['params'][$k] ?? null;
        }

        return ['params' => $params, 'active' => $raw['active'] ?? null,
            'updated_at' => $raw['updated_at'] ?? null, 'updated_by' => $raw['updated_by'] ?? null];
    }

    private function save(array $s, ?string $by): void
    {
        $s['updated_at'] = now()->toIso8601String();
        $s['updated_by'] = $by;
        $this->disk()->put(self::DIR.'/settings.json', json_encode($s, JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT));
    }

    /** Значения из формы → типы параметров. */
    public function saveParams(array $input, ?string $by): void
    {
        $s = $this->settings();
        $before = $s['params'];
        foreach (self::flatParams() as $k => $p) {
            $v = $input[$k] ?? null;
            $s['params'][$k] = match ($p['type']) {
                'bool' => (bool) $v,
                'int' => (int) $v,
                'num' => is_numeric($v) && (float) $v == (int) $v ? (int) $v : (float) $v,
                default => trim((string) $v),
            };
        }
        $this->save($s, $by);

        $changes = [];
        foreach ($s['params'] as $k => $v) {
            if (self::show($before[$k] ?? null) !== self::show($v)) {
                $changes[$k] = [self::show($before[$k] ?? null), self::show($v)];
            }
        }
        if ($changes) {
            $this->log('updated', 'Значения прошивки модулей связи: изменено '.count($changes), $changes);
        }
    }

    /** @return array<int, array{name: string, size: int, mtime: int, version: string, mesh: string, active: bool}> */
    public function msconfs(): array
    {
        $active = $this->settings()['active'];
        $out = [];
        foreach ($this->disk()->files(self::DIR.'/msconf') as $f) {
            if (! str_ends_with(strtolower($f), '.msconf')) {
                continue;
            }
            $js = json_decode($this->disk()->get($f), true) ?: [];
            $out[] = ['name' => basename($f), 'size' => $this->disk()->size($f), 'mtime' => $this->disk()->lastModified($f),
                'version' => trim($js['version'] ?? ''), 'mesh' => $js['uniformityParam']['meshName'] ?? '',
                'active' => basename($f) === $active];
        }
        usort($out, fn ($a, $b) => $b['mtime'] <=> $a['mtime']);

        return $out;
    }

    /** Проверить .msconf (JSON {version, uniformityParam}) и сохранить; первый — сразу рабочий. */
    public function storeMsconf(UploadedFile $file, bool $makeActive, ?string $by): string
    {
        $js = json_decode((string) file_get_contents($file->getRealPath()), true);
        if (! is_array($js) || ! is_array($js['uniformityParam'] ?? null) || ! filled($js['version'] ?? null)) {
            throw new \InvalidArgumentException('Это не бэкап настроек модуля: нет version / uniformityParam');
        }
        $name = app(CommLicenses::class)->batchName(pathinfo($file->getClientOriginalName(), PATHINFO_FILENAME)).'.msconf';
        $file->storeAs(self::DIR.'/msconf', $name, 'local');
        $s = $this->settings();
        $was = $s['active'];
        if ($makeActive || ! $s['active']) {
            $s['active'] = $name;
            $this->save($s, $by);
        }
        $this->log('created', "Загружен бэкап {$name}".($s['active'] === $name && $was !== $name ? ' — рабочий' : ''), ['msconf' => [null, $name]]);

        return $name;
    }

    public function activate(string $name, ?string $by): void
    {
        abort_unless($this->disk()->exists(self::DIR.'/msconf/'.basename($name)), 404);
        $s = $this->settings();
        $was = $s['active'];
        $s['active'] = basename($name);
        $this->save($s, $by);
        if ($was !== $s['active']) {
            $this->log('updated', "Рабочий бэкап: {$s['active']}", ['active' => [$was, $s['active']]]);
        }
    }

    public function deleteMsconf(string $name, ?string $by): void
    {
        $this->disk()->delete(self::DIR.'/msconf/'.basename($name));
        $s = $this->settings();
        if ($s['active'] === basename($name)) {
            $s['active'] = null;
            $this->save($s, $by);
        }
        $this->log('deleted', 'Удалён бэкап '.basename($name), ['msconf' => [basename($name), null]]);
    }

    public function msconfPath(?string $name = null): ?string
    {
        $name = basename($name ?? (string) $this->settings()['active']);
        $p = self::DIR.'/msconf/'.$name;

        return $name !== '' && $this->disk()->exists($p) ? $p : null;
    }

    /** Для программ: параметры + рабочий .msconf (имя, sha256, время). */
    public function forStation(): array
    {
        $s = $this->settings();
        $path = $this->msconfPath();
        $ms = $path ? ['name' => basename($path), 'size' => $this->disk()->size($path),
            'mtime' => $this->disk()->lastModified($path),
            'sha256' => hash_file('sha256', $this->disk()->path($path))] : null;

        // Незаданные (null) значения не отдаём — флешер оставит свои локальные
        $params = array_filter($s['params'], fn ($v) => $v !== null);
        // Рассылка настроек на все узлы выключена всегда: прошивается только модуль на стенде.
        // Ключ отдаётся, потому что флешеры до 1.3.3 считают его обязательным (без него не прошивают).
        $params['msconf_global'] = false;

        return ['params' => $params, 'msconf' => $ms, 'updated_at' => $s['updated_at']];
    }
}
