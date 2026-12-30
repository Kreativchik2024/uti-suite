<?php

namespace App\Services\Records;

use App\Models\FaultCode;
use App\Models\MiniPcRecord;
use App\Services\EmployeeDirectory;
use App\Services\FaultCodes;
use App\Services\FieldPrefills;
use Illuminate\Http\Request;
use Illuminate\Validation\ValidationException;

/**
 * Поля формы записи по описанию вкладки (config/sheets.php): подготовка ввода, проверка,
 * варианты выпадающих списков, «Сохранить и добавить ещё». Вынесено из RecordController.
 */
class RecordForm
{
    /** «Сохранить и добавить ещё»: какие поля переходят в следующую форму. */
    private const KEEP_FIELDS = ['worker1', 'worker2', 'worker3', 'worker4', 'worker5', 'post_number', 'peripheral_number', 'record_date'];

    public function __construct(private EmployeeDirectory $employees, private RecordLookups $lookups) {}

    /** Ввод формы до проверки: IP по маске, пустые заготовки, автоопределение (тип борта по номеру…). */
    public function prepare(array $cfg, Request $r): void
    {
        $this->applyIpSuffix($cfg, $r);
        FieldPrefills::clean($cfg, $r);   // осталась только заготовка — поле пустое
        $this->applyAutodetect($cfg, $r);
    }

    /** Поля «Да/Нет» (is_repaired, 'bool'=>true, checkbox): «Да»/«Нет» из списка → 1/0 */
    public function normalizeBooleans(array $cfg, Request $r): void
    {
        foreach ($cfg['fields'] as $name => $f) {
            $isBool = $name === 'is_repaired' || ! empty($f['bool']) || ($f['type'] ?? '') === 'checkbox';
            if (! $isBool || ! $r->has($name)) {
                continue;
            }
            $val = $r->input($name);
            if (in_array($val, ['Да', '1', 1, true, 'true', 'on'], true)) {
                $r->merge([$name => 1]);
            }
            if (in_array($val, ['Нет', '0', 0, false, 'false'], true)) {
                $r->merge([$name => 0]);
            }
        }
    }

    /**
     * Поля type=ip_suffix: в форме вводится только последний октет,
     * здесь он склеивается с префиксом из конфига ('prefix' => '192.0.2.').
     */
    private function applyIpSuffix(array $cfg, Request $r): void
    {
        foreach ($cfg['fields'] as $name => $f) {
            if (($f['type'] ?? '') !== 'ip_suffix' || ! $r->exists($name)) {
                continue;
            }

            $raw = trim((string) $r->input($name));
            if ($raw !== '' && ctype_digit($raw)) {
                $r->merge([$name => ($f['prefix'] ?? '').ltrim($raw, '0')]);
            }
        }
    }

    /**
     * Пустое поле с 'autodetect' (тип борта) заполняем по другому полю (номеру борта).
     * Выбранное вручную значение не трогаем.
     */
    private function applyAutodetect(array $cfg, Request $r): void
    {
        foreach ($cfg['fields'] as $name => $f) {
            $ad = $f['autodetect'] ?? null;
            if (! $ad || filled($r->input($name)) || empty($ad['using'])) {
                continue;
            }
            $found = $ad['using']::detect((string) $r->input($ad['from'], ''));
            if ($found !== null) {
                $r->merge([$name => $found]);
            }
        }
    }

    /** Проверка полей вкладки (правила из config/sheets.php + снимки по номеру). */
    public function validate(array $cfg, Request $r): array
    {
        $rules = collect($cfg['fields'])->mapWithKeys(fn ($f, $k) => [$k => $f['rules']])->all();

        $data = $r->validate(RecordLookups::withSnapshotRules($cfg, $rules), $this->fieldMessages($cfg), $this->attributeNames($cfg));
        if (($cfg['model'] ?? null) === MiniPcRecord::class && filled($data['serial_number'] ?? null)) {
            $data['serial_number'] = strtoupper($data['serial_number']);
            $existing = MiniPcRecord::where('serial_number', $data['serial_number'])
                ->whereDate('record_date', $data['record_date']);
            if ($r->route('id')) {
                $existing->whereKeyNot((int) $r->route('id'));
            }
            if ($existing->exists()) {
                throw ValidationException::withMessages(['serial_number' => 'Этот мини-ПК уже записан за выбранную дату.']);
            }
        }

        return $data;
    }

    /** Свои тексты ошибок из конфига: 'messages' => ['regex' => '...'] у поля. */
    private function fieldMessages(array $cfg): array
    {
        $out = [];
        foreach ($cfg['fields'] as $name => $f) {
            foreach ($f['messages'] ?? [] as $rule => $text) {
                $out["$name.$rule"] = $text;
            }
        }

        return $out;
    }

    /** Человеческие названия полей для сообщений валидации. */
    private function attributeNames(array $cfg): array
    {
        return collect($cfg['fields'])->map(fn ($f, $k) => mb_strtolower($f['label'] ?? $k))->all();
    }

    /** Перед записью: снимки по номерам и код неисправности (словами — код похожей или новый). */
    public function finalize(string $sheet, array $cfg, array &$data): void
    {
        $this->lookups->applySnapshots($cfg, $data);
        if (array_key_exists('fault_code', $data)) {
            $data['fault_code'] = app(FaultCodes::class)->resolveMany($sheet, $data['fault_code'], auth()->id());
        }
    }

    /**
     * Варианты для полей type=combo: ранее введённые значения (частые — выше)
     * плюс заданные в конфиге. В форме — выпадающий список с возможностью ввести своё.
     */
    public function comboOptions(array $cfg, string $sheet): array
    {
        $result = [];
        foreach ($cfg['fields'] as $name => $f) {
            if (($f['type'] ?? '') !== 'combo') {
                continue;
            }

            // Справочник кодов неисправностей: только коды категорий этой вкладки и общие, «код — описание»
            $known = [];
            $allDirectory = [];
            if ($name === 'fault_code') {
                foreach (app(FaultCodes::class)->mapForSheet($sheet) as $code => $desc) {
                    $known[(string) $code] = $desc;
                }
                $allDirectory = array_flip(FaultCode::pluck('code')->map(fn ($c) => (string) $c)->all());
            }

            $used = $cfg['model']::query()
                ->whereNotNull($name)->where($name, '!=', '')
                ->groupBy($name)
                ->orderByRaw('COUNT(*) DESC')
                ->limit(200)
                ->pluck($name)
                ->map(fn ($v) => trim((string) $v))
                ->all();

            // 'options_from' => 'employees' — сотрудники из справочника первыми
            $fromDirectory = ($f['options_from'] ?? null) === 'employees' ? $this->employees->namesForSelect() : [];

            foreach (array_merge($fromDirectory, $f['options'] ?? [], $used) as $v) {
                $v = trim((string) $v);
                // Коды из справочника другой категории не подмешиваем
                if ($v !== '' && ! array_key_exists($v, $known) && ! isset($allDirectory[$v])) {
                    $known[$v] = '';
                }
            }
            // [значение => подпись]; подпись — описание из справочника.
            // Для кодов неисправностей — список с разъяснением и подгруппой.
            if ($name === 'fault_code') {
                $items = app(FaultCodes::class)->optionsForSheet($sheet);
                $inDir = array_flip(array_column($items, 'code'));
                foreach ($known as $v => $_) {
                    if (! isset($inDir[(string) $v])) {
                        $items[] = ['code' => (string) $v, 'description' => '', 'hint' => '', 'group' => null, 'path' => [], 'used' => true, 'score' => 1];
                    }
                }
                $known = $items;
            }
            $result[$name] = $known;
        }

        return $result;
    }

    /** Ключ сессии для полей «Сохранить и добавить ещё» (своя вкладка — свои значения). */
    private static function keepKey(string $sheet): string
    {
        return "record_keep.{$sheet}";
    }

    /** «Сохранить и добавить ещё»: запомнить исполнителей, пост и дату сохранённой записи. */
    public function keep(string $sheet, array $cfg, array $data): void
    {
        $keep = [];
        foreach (self::KEEP_FIELDS as $f) {
            if (! array_key_exists($f, $cfg['fields'])) {
                continue;
            }
            $v = $data[$f] ?? null;
            $keep[$f] = $v instanceof \DateTimeInterface ? $v->format('Y-m-d') : (string) ($v ?? '');
        }
        session()->put(self::keepKey($sheet), ['at' => time(), 'values' => $keep]);
    }

    /**
     * Поля прошлой записи для «Сохранить и добавить ещё» — только для формы (не для проверки ПИН:
     * исполнитель без подтверждённого ПИН при сохранении всё равно не пройдёт проверку исполнителей).
     * Исполнитель, которого уже нет в списке активных, не подставляется.
     */
    public function kept(string $sheet, array $cfg): array
    {
        $kept = session(self::keepKey($sheet));
        if (! is_array($kept) || (time() - (int) ($kept['at'] ?? 0)) > 12 * 3600) {
            return [];
        }

        $allowed = $this->employees->namesForSelect();
        $out = [];
        foreach (self::KEEP_FIELDS as $f) {
            if (! array_key_exists($f, $cfg['fields']) || ! array_key_exists($f, $kept['values'] ?? [])) {
                continue;
            }
            $v = $kept['values'][$f];
            if (in_array($f, RecordWorkers::FIELDS, true) && $v !== '' && ! in_array($v, $allowed, true)) {
                $v = '';
            }
            $out[$f] = $v;
        }

        return $out;
    }
}
