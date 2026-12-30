<?php

namespace App\Services\Records;

use App\Support\RecordHealth;
use App\Support\SqlColumn;

/**
 * Поля со ссылкой 'lookup' (config/sheets.php): по номеру из формы находим запись другой вкладки
 * (модуль, кронштейн, камеру), показываем подсказку «кто, когда, исправно ли» и сохраняем снимок
 * в поля <prefix>_worker / _record_date / _health / _status_text. Вынесено из RecordController.
 */
class RecordLookups
{
    /** Сколько последних символов номера достаточно для поиска по окончанию. */
    private const SUFFIX_MIN = 4;

    /** Префикс полей снимка: 'prefix' в lookup или имя поля без _number/_serial/_code/_id. */
    public static function prefix(string $fieldName, array $lookup): ?string
    {
        if (!empty($lookup['prefix'])) return $lookup['prefix'];
        if (preg_match('/^(.+?)_(number|serial|code|id)$/', $fieldName, $m)) return $m[1];
        return null;
    }

    /** Правила проверки полей снимка — к правилам вкладки. */
    public static function withSnapshotRules(array $cfg, array $rules): array
    {
        foreach ($cfg['fields'] as $name => $f) {
            if (empty($f['lookup'])) continue;
            $prefix = self::prefix($name, $f['lookup']);
            if (!$prefix) continue;
            $rules[$prefix.'_worker']      = 'nullable|string|max:500';
            $rules[$prefix.'_record_date'] = 'nullable|date';
            $rules[$prefix.'_health']      = 'nullable|string|max:20';
            $rules[$prefix.'_status_text'] = 'nullable|string|max:500';
        }
        return $rules;
    }

    /**
     * Запись вкладки-источника по номеру из поля со ссылкой 'lookup' (последняя по дате проверки).
     * Номер сравнивается без учёта регистра и пробелов по краям. Нет точного совпадения, а введено
     * от 4 символов — ищем по окончанию номера («2628» → «DEMO-CAMERA-001»).
     *
     * @return array{found: ?\Illuminate\Database\Eloquent\Model, serial: ?string, by_suffix: bool, candidates: list<string>}
     */
    public function match(array $targetCfg, string $matchBy, string $value): array
    {
        $none = ['found' => null, 'serial' => null, 'by_suffix' => false, 'candidates' => []];
        $value = trim($value);
        if ($value === '' || empty($targetCfg['model'])) return $none;
        $needle = mb_strtolower($value);
        $col = 'LOWER(TRIM(`' . SqlColumn::of($targetCfg['model'], $matchBy) . '`))';

        $exact = $targetCfg['model']::query()->whereRaw("$col = ?", [$needle])
            ->orderByDesc('record_date')->orderByDesc('id')->first();
        if ($exact) return ['found' => $exact, 'serial' => trim((string) $exact->{$matchBy}), 'by_suffix' => false, 'candidates' => []];
        if (mb_strlen($needle) < self::SUFFIX_MIN) return $none;

        $like = '%' . str_replace(['!', '%', '_'], ['!!', '!%', '!_'], $needle);
        $rows = $targetCfg['model']::query()->whereRaw("$col LIKE ? ESCAPE '!'", [$like])
            ->orderByDesc('record_date')->orderByDesc('id')->limit(50)->get();
        if ($rows->isEmpty()) return $none;

        // Разные модули с тем же окончанием — не угадываем, показываем варианты
        $serials = $rows->map(fn ($r) => trim((string) $r->{$matchBy}))->unique(fn ($v) => mb_strtolower($v))->values();
        if ($serials->count() > 1) return ['candidates' => $serials->take(6)->all()] + $none;

        return ['found' => $rows->first(), 'serial' => $serials->first(), 'by_suffix' => true, 'candidates' => []];
    }

    public function find(array $targetCfg, string $matchBy, string $value)
    {
        return $this->match($targetCfg, $matchBy, $value)['found'];
    }

    /**
     * Доп. строки подсказки ('details' в lookup): поле найденной записи ('field') или исполнители
     * записи другой вкладки, найденной по полю найденной ('via' — например, кто прошил камеру кронштейна).
     *
     * @return array<int, array{label: string, value: string}>
     */
    private function details(array $lookup, $found): array
    {
        $out = [];
        foreach ($lookup['details'] ?? [] as $d) {
            $value = null;
            if (!empty($d['field'])) {
                $value = trim((string) ($found->{$d['field']} ?? ''));
            } elseif (!empty($d['via'])) {
                $key = trim((string) ($found->{$d['via']['field']} ?? ''));
                $viaCfg = $key !== '' ? config("sheets.map.{$d['via']['sheet']}") : null;
                $rec = $viaCfg ? $this->find($viaCfg, $d['via']['match_by'], $key) : null;
                if ($rec) {
                    $value = RecordWorkers::listOf($rec) . ($rec->record_date ? ' · ' . $rec->record_date->format('d.m.Y') : '');
                } elseif ($key !== '') {
                    $value = "нет записи ({$key})";
                }
            }
            if ($value !== null && $value !== '') $out[] = ['label' => $d['label'], 'value' => $value];
        }
        return $out;
    }

    /** Подсказка по найденной записи: исполнители, дата, исправность, ссылка на документ. */
    public function result(array $targetCfg, $found, array $lookup = []): array
    {
        $healthFields = $targetCfg['health_fields'] ?? [];
        $goodValues   = $targetCfg['health_good_values'] ?? ['Работает'];
        $health = 'green'; $statusText = 'Всё в порядке';

        if (!empty($healthFields)) {
            $bad = [];
            foreach ($healthFields as $f) {
                $val = $found->{$f} ?? null;
                if ($val === null || $val === '' || !in_array($val, $goodValues, true)) {
                    $label = $targetCfg['fields'][$f]['label'] ?? $f;
                    $bad[] = $label . ': ' . ($val ?: '—');
                }
            }
            if (RecordHealth::faulty($targetCfg, $found)) $bad[] = 'Неисправность: ' . $found->fault_code;
            if (!empty($bad)) { $health = 'red'; $statusText = implode(', ', array_unique($bad)); }
        } else {
            $fc = $found->fault_code ?? null;
            if (!empty($fc)) { $health = 'red'; $statusText = 'Неисправность: ' . $fc; }
        }

        $workersAll = RecordWorkers::namesOf($found);

        $recordDateDisplay = null; $recordDateIso = null;
        if (!empty($found->record_date)) {
            try {
                $dt = $found->record_date instanceof \DateTimeInterface
                    ? \Carbon\Carbon::instance($found->record_date)
                    : \Carbon\Carbon::parse($found->record_date);
                $recordDateDisplay = $dt->format('d.m.Y');
                $recordDateIso     = $dt->toDateString();
            } catch (\Throwable $e) {}
        }

        return [
            'worker1'         => $workersAll[0] ?? null,
            'workers'         => implode(', ', $workersAll),
            'record_date'     => $recordDateDisplay,
            'record_date_iso' => $recordDateIso,
            'health'          => $health,
            'status_text'     => $statusText,
            'caption'         => $lookup['caption'] ?? null,
            'details'         => $this->details($lookup, $found),
            // Документ найденной записи (номер в карточке — ссылка: кронштейн → прошивка камеры и т.п.)
            'url'             => !empty($lookup['sheet']) ? route('records.show', [$lookup['sheet'], $found->id]) : null,
        ];
    }

    /** Перед сохранением: снимок найденной записи в поля <prefix>_*; по окончанию номера — полный номер. */
    public function applySnapshots(array $cfg, array &$data): void
    {
        foreach ($cfg['fields'] as $name => $f) {
            if (empty($f['lookup'])) continue;
            $prefix = self::prefix($name, $f['lookup']);
            if (!$prefix) continue;

            $value = trim((string) ($data[$name] ?? ''));

            if ($value === '') {
                $data[$prefix.'_worker']      = null;
                $data[$prefix.'_record_date'] = null;
                $data[$prefix.'_health']      = null;
                $data[$prefix.'_status_text'] = null;
                continue;
            }

            $incomingWorker = $data[$prefix.'_worker']      ?? null;
            $incomingHealth = $data[$prefix.'_health']      ?? null;
            $incomingDate   = $data[$prefix.'_record_date'] ?? null;

            if (!empty($incomingWorker) && in_array($incomingHealth, ['green','red'], true)) {
                if (!empty($incomingDate)) {
                    try { $data[$prefix.'_record_date'] = \Carbon\Carbon::parse($incomingDate)->toDateString(); }
                    catch (\Throwable $e) { $data[$prefix.'_record_date'] = null; }
                }
                continue;
            }

            $targetCfg = config("sheets.map.{$f['lookup']['sheet']}");
            if (!$targetCfg) continue;

            $match = $this->match($targetCfg, $f['lookup']['match_by'], $value);
            $found = $match['found'];
            if (!$found) continue;
            // Ввели последние символы — сохраняем полный номер модуля (по нему связь в журнале борта)
            if ($match['by_suffix']) $data[$name] = $match['serial'];

            $res = $this->result($targetCfg, $found, $f['lookup']);
            $data[$prefix.'_worker']      = $res['workers'] ?: null;
            $data[$prefix.'_record_date'] = $res['record_date_iso'] ?? null;
            $data[$prefix.'_health']      = $res['health'];
            $data[$prefix.'_status_text'] = $res['status_text'];
        }
    }

    /** Подсказки для карточки и формы правки: из снимка записи, а если его нет — по текущим данным. */
    public function fromRecord(array $cfg, $record): array
    {
        $result = [];
        foreach ($cfg['fields'] as $name => $f) {
            if (empty($f['lookup'])) continue;
            $prefix = self::prefix($name, $f['lookup']);
            if (!$prefix) continue;

            $value = trim((string) ($record->{$name} ?? ''));
            $targetCfg = config("sheets.map.{$f['lookup']['sheet']}");
            $found = $value !== '' && $targetCfg ? $this->find($targetCfg, $f['lookup']['match_by'], $value) : null;

            $worker = $record->{$prefix . '_worker'} ?? null;
            $date   = $record->{$prefix . '_record_date'} ?? null;
            $health = $record->{$prefix . '_health'} ?? null;
            $text   = $record->{$prefix . '_status_text'} ?? null;

            // Снимка нет (модуль внесли позже записи) — показываем то, что есть в таблице сейчас
            if ($worker === null && $date === null && $health === null) {
                if ($found) $result[$name] = $this->result($targetCfg, $found, $f['lookup']);
                continue;
            }

            $result[$name] = [
                'worker1'     => $worker,
                'workers'     => $worker,
                'record_date' => $date ? \Carbon\Carbon::parse($date)->format('d.m.Y') : null,
                'health'      => $health ?: 'green',
                'status_text' => $text ?: 'Всё в порядке',
                'caption'     => $f['lookup']['caption'] ?? null,
                // Доп. строки (кто собрал кронштейн, кто прошил камеру) — по текущим данным, не из снимка
                'details'     => $found ? $this->details($f['lookup'], $found) : [],
                'url'         => $found ? route('records.show', [$f['lookup']['sheet'], $found->id]) : null,
            ];
        }
        return $result;
    }

    /**
     * «Уже был на проверке»: прошлые записи этой же вкладки с тем же номером (GET records/{sheet}/seen).
     * Только полное совпадение (без регистра и пробелов по краям): похожий номер — другой модуль.
     */
    public function seen(string $sheet, array $cfg, string $field, string $value, ?int $exceptId = null): array
    {
        $value = trim($value);
        if ($value === '' || empty($cfg['fields'][$field]['seen'])) return ['count' => 0];

        $query = $cfg['model']::query()
            ->whereRaw('LOWER(TRIM(`' . SqlColumn::of($cfg['model'], $field) . '`)) = ?', [mb_strtolower($value)])
            ->when($exceptId, fn ($q) => $q->whereKeyNot($exceptId));
        $count = (clone $query)->count();
        if (!$count) return ['count' => 0];

        $last = $query->orderByDesc('record_date')->orderByDesc('id')->first();
        if (!$last) return ['count' => 0];

        return ['count' => $count] + $this->result($cfg, $last, ['sheet' => $sheet]);
    }

    /** Ответ JSON для поля формы (GET records/{sheet}/lookup). */
    public function forField(array $cfg, string $field, string $value): array
    {
        $value = trim($value);
        if ($value === '' || empty($cfg['fields'][$field]['lookup'])) return ['found' => false];

        $lookup = $cfg['fields'][$field]['lookup'];
        $targetCfg = config("sheets.map.{$lookup['sheet']}");
        if (!$targetCfg) return ['found' => false];

        $match = $this->match($targetCfg, $lookup['match_by'], $value);
        if (!$match['found']) return ['found' => false, 'candidates' => $match['candidates']];

        return array_merge(
            ['found' => true, 'serial' => $match['serial'], 'by_suffix' => $match['by_suffix']],
            $this->result($targetCfg, $match['found'], $lookup)
        );
    }
}
