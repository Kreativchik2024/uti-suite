<?php

namespace App\Services;

/**
 * Показатели «железа» сервера (Linux / Orange Pi): температура, загрузка процессора,
 * память, время работы, диск. Читаются из /sys и /proc; где их нет (Windows) — null.
 */
class ServerMetrics
{
    /** Пороги температуры процессора, °C (Orange Pi сбрасывает частоту около 85 °C). */
    public const TEMP_WARN = 70;
    public const TEMP_BAD = 80;

    /** Пороги заполнения диска, % занятого места. */
    public const DISK_WARN = 80;
    public const DISK_BAD = 90;

    /**
     * $root — корень файловой системы (в тестах — папка с подставными /proc и /sys).
     * $diskPath — папка, по разделу которой считается диск (по умолчанию — папка сайта).
     */
    public function __construct(private string $root = '', private ?string $diskPath = null) {}

    private function path(string $p): string
    {
        return $this->root . $p;
    }

    public function all(): array
    {
        return [
            'temp'   => $this->temperature(),
            'cpu'    => $this->cpu(),
            'memory' => $this->memory(),
            'uptime' => $this->uptime(),
            'disk'   => $this->disk(),
            'at'     => now()->toIso8601String(),
        ];
    }

    /** Самая горячая точка процессора, °C, и все датчики. */
    public function temperature(): ?array
    {
        $zones = @glob($this->path('/sys/class/thermal/thermal_zone*')) ?: [];
        $sensors = [];
        foreach ($zones as $z) {
            $raw = @file_get_contents("$z/temp");
            if ($raw === false || ! is_numeric(trim($raw))) continue;
            $t = (int) trim($raw);
            $t = $t > 1000 ? $t / 1000 : $t;   // обычно в тысячных градуса
            if ($t <= 0 || $t > 150) continue;
            $type = trim((string) @file_get_contents("$z/type")) ?: basename($z);
            $sensors[] = ['name' => $type, 'value' => round($t, 1)];
        }
        if (! $sensors) return null;

        return ['max' => max(array_column($sensors, 'value')), 'sensors' => $sensors];
    }

    /** Загрузка процессора, % (замер 0,3 с), ядра и средняя нагрузка за 1/5/15 минут. */
    public function cpu(): ?array
    {
        $a = $this->cpuTimes();
        if ($a === null) return null;
        usleep(300000);
        $b = $this->cpuTimes();

        $total = array_sum($b['total']) - array_sum($a['total']);
        $usage = $total > 0 ? round(100 * (1 - ($b['idle'] - $a['idle']) / $total), 1) : 0.0;

        $cores = [];
        foreach ($b['cores'] as $i => $core) {
            $t = array_sum($core) - array_sum($a['cores'][$i] ?? $core);
            $idle = ($core[3] + ($core[4] ?? 0)) - (($a['cores'][$i][3] ?? 0) + ($a['cores'][$i][4] ?? 0));
            $cores[] = $t > 0 ? round(100 * (1 - $idle / $t)) : 0;
        }

        $load = @file_get_contents($this->path('/proc/loadavg'));
        $avg = $load ? array_map('floatval', array_slice(explode(' ', $load), 0, 3)) : null;

        $freq = @file_get_contents($this->path('/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq'));

        return [
            'usage' => max(0, min(100, $usage)),
            'cores' => $cores,
            'count' => count($cores) ?: 1,
            'load'  => $avg,
            'mhz'   => $freq ? (int) round((int) trim($freq) / 1000) : null,
        ];
    }

    private function cpuTimes(): ?array
    {
        $stat = @file($this->path('/proc/stat'), FILE_IGNORE_NEW_LINES);
        if (! $stat) return null;
        $total = null;
        $cores = [];
        foreach ($stat as $line) {
            if (! str_starts_with($line, 'cpu')) break;
            $parts = preg_split('/\s+/', trim($line));
            $vals = array_map('intval', array_slice($parts, 1, 8));
            if ($parts[0] === 'cpu') $total = $vals;
            else $cores[] = $vals;
        }
        if ($total === null) return null;

        return ['total' => $total, 'idle' => $total[3] + ($total[4] ?? 0), 'cores' => $cores];
    }

    /** Оперативная память, байты. */
    public function memory(): ?array
    {
        $info = @file_get_contents($this->path('/proc/meminfo'));
        if (! $info) return null;
        $get = fn ($k) => preg_match("/^$k:\s+(\d+)/m", $info, $m) ? (int) $m[1] * 1024 : null;
        $total = $get('MemTotal');
        $avail = $get('MemAvailable');
        if (! $total || $avail === null) return null;

        return ['total' => $total, 'used' => $total - $avail, 'percent' => round(($total - $avail) / $total * 100)];
    }

    /** Сколько секунд сервер работает после включения. */
    public function uptime(): ?int
    {
        $raw = @file_get_contents($this->path('/proc/uptime'));

        return $raw ? (int) explode(' ', $raw)[0] : null;
    }

    /**
     * Раздел с сайтом: объём, занято, свободно (байты), % занятого места, носитель и его состояние.
     * Состояние — без прав root: переход в «только чтение» (так обычно отказывает SD-карта),
     * износ eMMC по встроенному счётчику, ошибки ввода-вывода, температура NVMe.
     * health.status: ok | warn | bad | unknown (носитель не определён, например на Windows).
     */
    public function disk(): ?array
    {
        $path = $this->diskPath ?? base_path();
        $total = @disk_total_space($path);
        $free = @disk_free_space($path);
        if (! $total || $free === false) return null;

        $used = $total - $free;
        $mount = $this->mountFor($path);
        $dev = $mount ? $this->blockDevice($mount['device']) : null;
        $info = $dev ? $this->deviceInfo($dev) : ['type' => null, 'model' => null, 'capacity' => null, 'wear' => null, 'eol' => null, 'io_errors' => null, 'temp' => null];

        return [
            'total'   => (int) $total,
            'used'    => (int) $used,
            'free'    => (int) $free,
            'percent' => round($used / $total * 100, 1),
            'mount'   => $mount['point'] ?? null,
            'fs'      => $mount['fs'] ?? null,
            'device'  => $dev,
        ] + $info + ['health' => $this->diskHealth($mount, $dev, $info)];
    }

    /** Точка монтирования, в которой лежит $path (самая длинная подходящая из /proc/mounts). */
    private function mountFor(string $path): ?array
    {
        $lines = @file($this->path('/proc/mounts'), FILE_IGNORE_NEW_LINES);
        if (! $lines) return null;

        // На сервере сравниваем настоящий путь; в тестах — путь внутри подставного корня
        $norm = fn (string $p) => rtrim(str_replace('\\', '/', $p), '/') ?: '/';
        if ($this->root === '') {
            $target = $norm(realpath($path) ?: $path);
        } else {
            $root = $norm($this->root);
            $p = $norm($path);
            $target = str_starts_with($p, $root) ? $norm(substr($p, strlen($root))) : $p;
        }

        $best = null;
        foreach ($lines as $line) {
            $f = preg_split('/\s+/', trim($line));
            if (count($f) < 4) continue;
            $point = $norm(str_replace('\\040', ' ', $f[1]));
            $inside = $point === '/' || $target === $point || str_starts_with($target, $point . '/');
            if ($inside && (! $best || strlen($point) > strlen($best['point']))) {
                $best = ['device' => $f[0], 'point' => $point, 'fs' => $f[2], 'ro' => in_array('ro', explode(',', $f[3]), true)];
            }
        }

        return $best;
    }

    /** /dev/mmcblk0p2 → mmcblk0, /dev/nvme0n1p1 → nvme0n1, /dev/sda1 → sda; не блочное устройство — null. */
    private function blockDevice(string $device): ?string
    {
        if ($device === '/dev/root') $device = $this->rootFromCmdline() ?? $device;
        if (! str_starts_with($device, '/dev/')) return null;   // tmpfs, overlay и т.п.

        $name = basename($device);
        if (preg_match('/^((?:mmcblk|nvme\d+n|loop)\d+)p\d+$/', $name, $m)) $name = $m[1];
        elseif (preg_match('/^((?:[shv]|xv)d[a-z]+)\d+$/', $name, $m)) $name = $m[1];

        return is_dir($this->path("/sys/block/$name")) ? $name : null;
    }

    /** Корневой раздел из параметра ядра root= (когда в /proc/mounts он виден как /dev/root). */
    private function rootFromCmdline(): ?string
    {
        $cmd = (string) @file_get_contents($this->path('/proc/cmdline'));
        if (! preg_match('/(?:^|\s)root=(\S+)/', $cmd, $m)) return null;
        if (str_starts_with($m[1], '/dev/')) return $m[1];
        if (preg_match('/^(PART)?UUID=(.+)$/i', $m[1], $u)) {
            $link = $this->path('/dev/disk/by-' . ($u[1] ? 'partuuid' : 'uuid') . '/' . $u[2]);
            $real = @realpath($link);

            return $real ? '/dev/' . basename($real) : null;
        }

        return null;
    }

    /** Тип, модель, ёмкость носителя и показатели износа из /sys/block/<dev>. */
    private function deviceInfo(string $dev): array
    {
        $base = $this->path("/sys/block/$dev");
        $read = fn (string $f) => ($v = @file_get_contents("$base/$f")) === false ? null : trim($v);

        $sectors = $read('size');
        $mmcType = $read('device/type');   // MMC = eMMC, SD = карта памяти
        $type = match (true) {
            str_starts_with($dev, 'mmcblk') => $mmcType === 'MMC' ? 'eMMC' : 'SD-карта',
            str_starts_with($dev, 'nvme')   => 'NVMe SSD',
            $read('queue/rotational') === '1' => 'HDD',
            default                           => 'SSD',
        };

        // eMMC: life_time — «0x01 0x02» (две области памяти, шаг 10%), pre_eol_info — запас резервных блоков
        $wear = null;
        if ($lt = $read('device/life_time')) {
            $vals = array_filter(array_map('hexdec', preg_split('/\s+/', $lt)));
            if ($vals) {
                $v = max($vals);
                $wear = $v >= 0x0B ? ['from' => 100, 'to' => 100, 'exceeded' => true] : ['from' => ($v - 1) * 10, 'to' => $v * 10, 'exceeded' => false];
            }
        }
        $eol = ($e = $read('device/pre_eol_info')) !== null ? (int) hexdec($e) : null;

        $io = ($c = $read('device/ioerr_cnt')) !== null ? (int) hexdec($c) : null;   // SATA/USB-диски

        $temp = null;
        foreach (array_merge(@glob("$base/device/hwmon*/temp1_input") ?: [], @glob("$base/device/device/hwmon*/temp1_input") ?: []) as $f) {
            $t = (int) trim((string) @file_get_contents($f));
            if ($t > 0) { $temp = round($t / 1000, 1); break; }
        }

        return [
            'type'      => $type,
            'model'     => $read('device/model') ?: $read('device/name') ?: null,
            'capacity'  => $sectors !== null ? (int) $sectors * 512 : null,
            'wear'      => $wear,
            'eol'       => $eol,
            'io_errors' => $io,
            'temp'      => $temp,
        ];
    }

    /** Итог по носителю: самое тяжёлое из найденных замечаний. */
    private function diskHealth(?array $mount, ?string $dev, array $info): array
    {
        if (! $mount) return ['status' => 'unknown', 'text' => 'Нет данных о носителе', 'notes' => []];

        $notes = [];
        if ($mount['ro']) $notes[] = ['bad', 'Раздел перешёл в режим «только чтение» — носитель, скорее всего, отказывает. Сделайте копию и замените его'];
        if ($w = $info['wear']) {
            if ($w['exceeded']) $notes[] = ['bad', 'Ресурс eMMC исчерпан'];
            elseif ($w['to'] >= 90) $notes[] = ['bad', "Износ eMMC {$w['from']}–{$w['to']}%"];
            elseif ($w['to'] >= 80) $notes[] = ['warn', "Износ eMMC {$w['from']}–{$w['to']}%"];
        }
        if ($info['eol'] === 3) $notes[] = ['bad', 'eMMC: резервные блоки почти исчерпаны'];
        elseif ($info['eol'] === 2) $notes[] = ['warn', 'eMMC: израсходовано больше 80% резервных блоков'];
        if ($info['io_errors']) $notes[] = ['warn', "Ошибок ввода-вывода: {$info['io_errors']}"];
        if ($info['temp'] !== null && $info['temp'] >= 70) $notes[] = [$info['temp'] >= 80 ? 'bad' : 'warn', "Перегрев накопителя: {$info['temp']} °C"];

        $status = collect($notes)->contains(fn ($n) => $n[0] === 'bad') ? 'bad' : ($notes ? 'warn' : 'ok');
        $text = $notes ? $notes[0][1] : match (true) {
            $info['wear'] !== null => "Исправен, износ {$info['wear']['from']}–{$info['wear']['to']}%",
            $info['type'] === 'SD-карта' => 'Исправна (у SD-карт нет датчика износа)',
            default => 'Ошибок не обнаружено',
        };

        return ['status' => $status, 'text' => $text, 'notes' => array_column($notes, 1)];
    }
}
