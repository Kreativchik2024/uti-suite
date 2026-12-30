<?php

namespace App\Services;

use App\Models\AuditLog;
use App\Models\FaultCode;
use App\Models\FaultCodeGroup;
use Illuminate\Support\Facades\DB;

/**
 * Загрузка справочника кодов неисправностей из Excel/CSV (вынесено из FaultCodeController):
 * таблица кодов («общий вид», «Описание», уровни Р1…) или журнал анализа отказов.
 * run() возвращает ['ok' => текст?, 'error' => текст?] — ответ страницы собирает контроллер.
 */
class FaultCodeImport
{
    /** @param array<string, array> $sheets листы файла (TableReader::sheets) */
    public function run(array $sheets, $sectionId): array
    {
        // Таблица кодов приоритетнее журнала, даже если журнал идёт первым.
        $firstJournal = null;
        $multipleSheets = count($sheets) > 1;
        foreach ($sheets as $name => $sheetRows) {
            $journal = $this->detectJournal($sheetRows);
            if ($journal) {
                $firstJournal ??= [$sheetRows, $journal];

                continue;
            }
            $col = $this->detectColumns($sheetRows);
            if (! isset($col['codeHeader'])) {
                continue;
            }
            [$repeats, $values] = $this->codeRepeats($sheetRows, $col);
            if ($repeats <= $this->repeatLimit(count($values))) {
                return $this->importCodes($sheetRows, $col, $sectionId, $multipleSheets ? (string) $name : null);
            }
        }
        if ($firstJournal !== null) {
            [$rows, $columns] = $firstJournal;

            return $this->importJournal($rows, $columns, $sectionId);
        }

        // Без распознаваемых заголовков используем первый лист, проверив повторы до записи.
        $sheetName = array_key_first($sheets);
        $rows = $sheets[$sheetName] ?? [];
        $col = $this->detectColumns($rows);
        [$repeats, $values] = $this->codeRepeats($rows, $col);
        if ($repeats > $this->repeatLimit(count($values))) {
            $top = collect(array_count_values($values))->sortDesc()->take(4)->map(fn ($n, $v) => mb_strtoupper($v)." — {$n} раз")->implode(', ');

            return ['error' => "Ничего не загружено: в колонке «{$col['codeHeader']}» значения повторяются ({$repeats} повторов на ".count($values)." строк: {$top}). "
                .'Это не коды неисправностей, а, похоже, код системы или группы. У каждой неисправности должен быть свой код — '
                .'в колонке «общий вид» (или «Код неисправности»), как C(3).3.1. '
                .(! empty($col['headers']) ? 'Колонки в файле: «'.implode('», «', $col['headers']).'».' : 'Проверьте шапку файла.')];
        }

        return $this->importCodes($rows, $col, $sectionId, $multipleSheets ? (string) $sheetName : null);
    }

    private function importCodes(array $rows, array $col, mixed $sectionId, ?string $sheetName): array
    {
        $added = $updated = $skipped = 0;
        $seen = $duplicates = $touched = [];
        $prev = [];
        foreach (array_slice($rows, $col['start'], null, true) as $i => $row) {
            $cell = fn ($k) => $col[$k] !== null ? trim(preg_replace('/\s+/u', ' ', (string) ($row[$col[$k]] ?? ''))) : '';
            $code = mb_substr(self::latinCode($cell('code')), 0, 100);
            if ($code === '') {
                $skipped++;

                continue;
            }

            // Уровни Р1, Р2, Р3… Объединённые ячейки Excel: значение есть только в первой строке —
            // пустая ячейка значит «как в строке выше», если уровни над ней те же
            $levels = [];
            $same = true;
            foreach ($col['levels'] as $k => $c) {
                $v = trim(preg_replace('/\s+/u', ' ', (string) ($row[$c] ?? '')));
                if ($v === '' && $same) {
                    $v = $prev[$k] ?? '';
                }
                $same = $same && $v === ($prev[$k] ?? '');
                $levels[$k] = $v;
            }
            $prev = $levels;

            if (isset($seen[mb_strtolower($code)])) {   // один код у двух неисправностей — ошибка в файле
                $duplicates[] = "{$code} (строки {$seen[mb_strtolower($code)]} и ".($i + 1).')';
                $skipped++;

                continue;
            }
            $seen[mb_strtolower($code)] = $i + 1;

            // «Нет», «СМ Р3», «СМ ОПИСАНИЕ» — уровня нет, путь заканчивается
            $group = null;
            foreach ($levels as $name) {
                if (self::isPlaceholder($name)) {
                    break;
                }
                $group = $this->groupByName($name, $group);
            }
            $groupId = $group?->id;
            if ($groupId) {
                $touched[$groupId] = true;
            }

            $existed = $this->find($code, $sectionId);
            $desc = mb_substr($cell('desc'), 0, 255);
            // Есть колонка подгруппы — файл главный: код переезжает туда, где он в файле (в т.ч. в общие)
            $this->upsert($code, $desc !== '' ? $desc : null, $sectionId, $groupId, $cell('hint') !== '' ? $cell('hint') : null, (bool) $col['levels']);
            $existed ? $updated++ : $added++;
        }

        // Основа кода группы — по её кодам (C(3).3.1…C(3).3.10 → C(3).3): по ней нумеруются новые
        foreach (FaultCodeGroup::whereIn('id', array_keys($touched))->get() as $g) {
            $base = FaultCodes::baseOf($g->codes()->pluck('code')->all());
            if ($base && $base !== $g->prefix && ! FaultCodeGroup::where('prefix', $base)->whereKeyNot($g->id)->exists()) {
                $g->update(['prefix' => $base]);
            }
        }

        // Подгруппы и разделы, оставшиеся без кодов после перераспределения, убираем
        $removed = 0;
        if ($col['levels']) {
            do {   // снизу вверх: опустел нижний уровень — может опустеть и верхний
                $empty = FaultCodeGroup::doesntHave('codes')->doesntHave('children')->get();
                foreach ($empty as $g) {
                    $g->delete();
                    $removed++;
                }
            } while ($empty->isNotEmpty());
        }

        AuditLog::write('fault_codes', 'imported', "Загрузка кодов неисправностей: добавлено {$added}, обновлено {$updated}", ['section_id' => null]);

        if ($added + $updated === 0) {
            return ['error' => 'В файле не найдено ни одного кода. Нужны колонки «общий вид» (или «Код») и «Описание».'];
        }

        $msg = ($sheetName !== null ? "Лист «{$sheetName}». " : '')."Загружено: добавлено {$added}, обновлено {$updated}".($removed ? ", убрано пустых подгрупп и разделов: {$removed}" : '');
        $link = app(FaultCodes::class)->relinkArchive();
        if ($link['linked'] || $link['left']) {
            $msg .= ". Старые коды: привязано {$link['linked']}".($link['records'] ? " (в записях исправлено {$link['records']})" : '');
            if ($link['left']) {
                $msg .= ', без пары '.count($link['left']).': '.implode(', ', array_slice($link['left'], 0, 15)).(count($link['left']) > 15 ? '…' : '')
                    .' — в записях остались как были, их можно объединить с новыми кнопкой «Объединить»';
            }
        }
        if ($duplicates) {
            $list = implode('; ', array_slice($duplicates, 0, 10)).(count($duplicates) > 10 ? ' и ещё '.(count($duplicates) - 10) : '');

            return ['ok' => $msg, 'error' => 'В файле один и тот же код у разных неисправностей — загружена только первая: '.$list.'. Исправьте код у второй и загрузите файл ещё раз.'];
        }

        return ['ok' => $msg];
    }

    /**
     * Подгруппа («09_Кросс 3 (Cross 3)» → «Кросс 3 (Cross 3)», порядок 9) или раздел внутри неё.
     * Номер в начале отбрасывается: «10_Кросс 1» и «11_Кросс 1» — одна подгруппа.
     */
    private function groupByName(string $raw, ?FaultCodeGroup $parent, ?string $prefix = null): FaultCodeGroup
    {
        $sort = preg_match('/^(\d+)[_\s.]+/u', $raw, $m) ? (int) $m[1] : 0;
        $name = trim(preg_replace('/^\d+[_\s.]+/u', '', $raw)) ?: $raw;
        // «КРОСС_1» → «КРОСС 1»; коды вида SYS_CAM_N, HW-CONN-PIN оставляем как есть
        if ($prefix === null) {
            $name = trim(preg_replace('/\s+/u', ' ', str_replace('_', ' ', $name)));
        }

        $existing = FaultCodeGroup::where('parent_id', $parent?->id)->get()
            ->first(fn ($g) => mb_strtolower($g->name) === mb_strtolower($name));
        if ($existing) {
            return $existing;
        }

        return FaultCodeGroup::create([
            'parent_id' => $parent?->id,
            'name' => mb_substr($name, 0, 120),
            'sort' => $sort,
            'prefix' => $this->freePrefix($prefix ?? mb_substr(FaultCodes::derivePrefix(($parent ? $parent->name.' ' : '').$name), 0, 26)),
            'sheets' => $this->guessSheets($name, $parent === null),
        ]);
    }

    /**
     * Вкладки для новой подгруппы: где название вкладки содержит все слова подгруппы
     * («Кросс 3» → «Кросс 3», «Роутер» → «Прошивка роутеров»), плюс ПГП — борт целиком.
     */
    private function guessSheets(string $name, bool $top = true): array
    {
        $main = trim(preg_split('/[,(]/u', $name)[0]);   // «Регулятор мотора , Электромотор» → «Регулятор мотора»
        $words = self::wordRoots($main);
        $sheets = [];
        foreach (config('sheets.map') as $slug => $cfg) {
            if (! isset($cfg['fields']['fault_code'])) {
                continue;
            }
            // Все слова уровня есть в названии вкладки (с точностью до окончания):
            // «Роутер» → «Прошивка роутеров», «Кронштейн камеры» → «Кронштейн с камерой», но «Моторама» ≠ «мотора»
            $title = self::wordRoots($cfg['title']);
            if (($words && ! array_diff($words, $title)) || ($top && $slug === 'pgp')) {
                $sheets[] = $slug;
            }
        }

        return $sheets;
    }

    /** Слова без окончаний: «камерой» → «камер», «роутеров» → «роутер», «КРОСС_1» → «кросс», «1». */
    private static function wordRoots(string $text): array
    {
        $words = preg_split('/[^\p{L}\p{N}]+/u', str_replace('ё', 'е', mb_strtolower($text)), -1, PREG_SPLIT_NO_EMPTY) ?: [];
        $stop = ['и', 'в', 'на', 'с', 'со', 'по', 'к', 'о', 'об', 'от', 'для', 'из', 'у', 'при', 'не', 'в сборе'];
        $endings = ['ами', 'ями', 'ого', 'его', 'ому', 'ему', 'ыми', 'ими', 'ой', 'ей', 'ий', 'ый', 'ая', 'яя', 'ое', 'ее', 'ые', 'ие',
            'ов', 'ев', 'ам', 'ям', 'ах', 'ях', 'ом', 'ем', 'а', 'я', 'ы', 'и', 'у', 'ю', 'е', 'о', 'ь'];
        $out = [];
        foreach ($words as $w) {
            if (in_array($w, $stop, true)) {
                continue;
            }
            foreach ($endings as $e) {
                if (mb_strlen($w) - mb_strlen($e) >= 3 && str_ends_with($w, $e)) {
                    $w = mb_substr($w, 0, -mb_strlen($e));
                    break;
                }
            }
            $out[] = $w;
        }

        return array_values(array_unique($out));
    }

    public function find(string $code, $sectionId): ?FaultCode
    {
        return FaultCode::where('code', $code)
            ->when($sectionId, fn ($q) => $q->where('section_id', $sectionId), fn ($q) => $q->whereNull('section_id'))
            ->first();
    }

    public function upsert(string $code, ?string $description, $sectionId, $groupId = null, ?string $hint = null, bool $setGroup = false): FaultCode
    {
        $row = $this->find($code, $sectionId) ?? new FaultCode(['code' => $code, 'section_id' => $sectionId ?: null]);
        if ($description !== null) {
            $row->description = $description;
        }
        if ($groupId || $setGroup) {
            $row->group_id = $groupId;
        }
        if ($hint !== null) {
            $row->hint = mb_substr($hint, 0, 1000);
        }
        $row->is_active = true;
        $row->save();

        return $row;
    }

    /**
     * Колонки по заголовку. Таблица предприятия: «код подгруппы», «Раздел», «Описание»,
     * «общий вид» (это код), «Разъяснение»; «порядковый номер» не нужен.
     * Без заголовка: код, описание, категория — 1-я, 2-я, 3-я колонки.
     */
    private function detectColumns(array $rows): array
    {
        foreach (array_slice($rows, 0, 5, true) as $i => $row) {
            $col = ['code' => null, 'desc' => null, 'group' => null, 'sub' => null, 'hint' => null];
            $numbered = $codeCols = [];
            foreach ($row as $c => $cell) {
                $h = mb_strtolower(trim((string) $cell));
                if ($h === '' || preg_match('/(порядков|^№|^n$|^#|^нпп$|^п\/п$)/u', $h)) {
                    continue;
                }
                // Р1, Р2, Р3 (или «уровень 1») — уровни по порядку номеров
                if (preg_match('/^(?:р|p|ур(?:овень)?)\s*\.?\s*(\d+)$/u', $h, $m)) {
                    $numbered[(int) $m[1]] = $c;

                    continue;
                }
                if ($col['hint'] === null && preg_match('/(разъясн|пояснен|примечан|комментар|подсказ|hint)/u', $h)) {
                    $col['hint'] = $c;
                } elseif ($col['sub'] === null && preg_match('/^(под)?раздел/u', $h)) {
                    $col['sub'] = $c;
                } elseif ($col['group'] === null && preg_match('/(подгрупп|категор|групп|издели|узел|вкладк|category|group)/u', $h)) {
                    $col['group'] = $c;
                } elseif (preg_match('/^(код|code|шифр|общий вид|обозначен)/u', $h)) {
                    $codeCols[] = $c;
                } elseif ($col['desc'] === null && preg_match('/(описан|расшифр|наимен|неисправ|причин|description|name)/u', $h)) {
                    $col['desc'] = $c;
                }
            }
            if ($codeCols) {
                // Колонок «код…» несколько (код системы, код неисправности) — берём ту, где значения
                // почти не повторяются: у кода неисправности каждое значение своё
                $data = array_slice($rows, $i + 1);
                $col['code'] = collect($codeCols)->sortByDesc(function ($c) use ($data, $row) {
                    $vals = array_values(array_filter(array_map(fn ($r) => mb_strtolower(trim((string) ($r[$c] ?? ''))), $data), fn ($v) => $v !== ''));
                    $unique = $vals ? count(array_unique($vals)) / count($vals) : 0;
                    $preferred = preg_match('/общий вид|неисправ/u', mb_strtolower((string) $row[$c])) ? 0.001 : 0;

                    return $unique + $preferred;
                })->first();
                $col['codeHeader'] = trim((string) $row[$col['code']]);
                $col['headers'] = array_values(array_filter(array_map(fn ($h) => trim((string) $h), $row), fn ($h) => $h !== ''));
                ksort($numbered);
                $col['levels'] = $numbered ? array_values($numbered) : array_values(array_filter([$col['group'], $col['sub']], fn ($x) => $x !== null));

                return $col + ['start' => $i + 1];
            }
        }
        $width = max(array_map('count', array_slice($rows, 0, 5)) ?: [0]);

        return ['code' => 0, 'desc' => 1, 'group' => $width >= 3 ? 2 : null, 'sub' => null, 'hint' => null, 'start' => 0, 'levels' => $width >= 3 ? [2] : [], 'codeHeader' => 'первая колонка'];
    }

    // ================================================================ журнал анализа отказов

    /**
     * Журнал анализа отказов: шапка с «Формализованный дефект» и «Код первопричины».
     *
     * @return array{sys: int, cause: int, desc: int, alt: ?int, hint: ?int, start: int}|null
     */
    private function detectJournal(array $rows): ?array
    {
        foreach (array_slice($rows, 0, 5, true) as $i => $row) {
            $col = ['sys' => null, 'cause' => null, 'desc' => null, 'alt' => null, 'hint' => null];
            foreach ($row as $c => $cell) {
                $h = mb_strtolower(trim(preg_replace('/\s+/u', ' ', (string) $cell)));
                if ($h === '') {
                    continue;
                }
                if (str_contains($h, 'формализ')) {
                    $col['desc'] ??= $c;
                } elseif (str_contains($h, 'первопричин')) {
                    $col['cause'] ??= $c;
                } elseif (preg_match('/^код( систем.*)?$/u', $h)) {
                    $col['sys'] ??= $c;
                } elseif (str_starts_with($h, 'действи')) {
                    $col['hint'] ??= $c;
                } elseif (str_contains($h, 'дефект при анализ')) {
                    $col['alt'] ??= $c;
                }
            }
            if ($col['desc'] !== null && $col['cause'] !== null && $col['sys'] !== null) {
                return $col + ['start' => $i + 1];
            }
        }

        return null;
    }

    /**
     * Строка журнала → код справочника. Уровни: система (Р1) → первопричина (Р2).
     * Код собирается сам: SYS_CAM_N.HW-CONN-PIN.1, .2… Одинаковые формализованные дефекты
     * внутри системы и первопричины — один код. Разъяснение — «Действия предпринятые для анализа».
     */
    private function importJournal(array $rows, array $col, $sectionId): array
    {
        $fc = app(FaultCodes::class);
        $added = $updated = $skipped = 0;
        $prevSys = $prevCause = '';

        DB::transaction(function () use ($rows, $col, $sectionId, $fc, &$added, &$updated, &$skipped, &$prevSys, &$prevCause) {
            $cache = [];   // [group_id => [нормализованное описание => FaultCode]]
            foreach (array_slice($rows, $col['start']) as $row) {
                $cell = fn ($k) => $col[$k] !== null ? trim(preg_replace('/\s+/u', ' ', (string) ($row[$col[$k]] ?? ''))) : '';
                $sys = mb_strtoupper($cell('sys'));
                $cause = mb_strtoupper($cell('cause'));
                // Объединённые ячейки: пусто — как в строке выше
                if ($sys === '') {
                    $sys = $prevSys;
                    if ($cause === '') {
                        $cause = $prevCause;
                    }
                }
                $prevSys = $sys;
                $prevCause = $cause;

                $desc = mb_substr($cell('desc') !== '' ? $cell('desc') : $cell('alt'), 0, 255);
                if ($sys === '' || $desc === '') {
                    $skipped++;

                    continue;
                }

                $group = $this->groupByName($sys, null, $sys);
                if ($cause !== '' && ! self::isPlaceholder($cause)) {
                    $group = $this->groupByName($cause, $group, "{$sys}.{$cause}");
                }

                $key = self::descKey($desc);
                $cache[$group->id] ??= FaultCode::where('group_id', $group->id)->get()
                    ->keyBy(fn ($c) => self::descKey((string) $c->description))->all();

                $hint = $cell('hint');
                if ($code = $cache[$group->id][$key] ?? null) {
                    if (! $code->hint && $hint !== '') {
                        $code->update(['hint' => mb_substr($hint, 0, 1000)]);
                    }
                    $updated++;

                    continue;
                }
                $cache[$group->id][$key] = FaultCode::create([
                    'code' => $fc->nextCode($group), 'description' => $desc, 'hint' => $hint !== '' ? mb_substr($hint, 0, 1000) : null,
                    'group_id' => $group->id, 'section_id' => $sectionId, 'is_active' => true,
                ]);
                $added++;
            }
        });

        AuditLog::write('fault_codes', 'imported', "Загрузка журнала анализа отказов: новых кодов {$added}", ['section_id' => null]);
        if ($added + $updated === 0) {
            return ['error' => 'В журнале не нашлось строк с «Код» и «Формализованный дефект».'];
        }

        $msg = "Журнал анализа отказов загружен: новых кодов {$added}, повторов склеено {$updated}".($skipped ? ", пропущено пустых строк {$skipped}" : '');
        $link = $fc->relinkArchive();
        if ($link['linked'] || $link['left']) {
            $msg .= ". Старые коды: привязано {$link['linked']}".($link['records'] ? " (в записях исправлено {$link['records']})" : '')
                .($link['left'] ? ', без пары '.count($link['left']).' — в записях остались как были' : '');
        }

        return ['ok' => $msg];
    }

    /** [сколько повторов в колонке кода, значения]. */
    private function codeRepeats(array $rows, array $col): array
    {
        $values = [];
        foreach (array_slice($rows, $col['start']) as $row) {
            $v = mb_strtolower(self::latinCode(trim((string) ($row[$col['code']] ?? ''))));
            if ($v !== '') {
                $values[] = $v;
            }
        }

        return [count($values) - count(array_unique($values)), $values];
    }

    /** Сколько повторов кода терпим (единичные опечатки) — больше значит колонка не та. */
    private function repeatLimit(int $codeCount): float
    {
        return max(3, $codeCount * 0.2);
    }

    /**
     * Русские буквы, похожие на латинские, в коде — латиницей: «С(1).1.1» → «C(1).1.1».
     * Только если в коде нет других русских букв (код «К3-001» не трогаем).
     */
    public static function latinCode(string $code): string
    {
        $map = ['А' => 'A', 'В' => 'B', 'С' => 'C', 'Е' => 'E', 'Н' => 'H', 'К' => 'K', 'М' => 'M', 'О' => 'O', 'Р' => 'P', 'Т' => 'T', 'Х' => 'X',
            'а' => 'a', 'с' => 'c', 'е' => 'e', 'о' => 'o', 'р' => 'p', 'х' => 'x'];
        if (preg_match('/\p{Cyrillic}{3,}/u', $code)) {
            return $code;
        }   // русское слово («Кросс-1») — не код с опечаткой
        $converted = strtr($code, $map);

        return preg_match('/\p{Cyrillic}/u', $converted) ? $code : $converted;
    }

    /** Описание для сравнения: регистр, ё, знаки и пробелы не важны. */
    private static function descKey(string $d): string
    {
        return trim(preg_replace('/[^\p{L}\p{N}]+/u', ' ', str_replace('ё', 'е', mb_strtolower($d))));
    }

    /** «Нет», «-», «СМ Р3», «см. описание» — уровня нет. */
    private static function isPlaceholder(string $v): bool
    {
        return $v === '' || (bool) preg_match('/^(нет|-|—|no|none|см\.?(\s.*)?)$/iu', $v);
    }

    /** Свободная основа кода группы: занята — добавляется 2, 3… */
    public function freePrefix(string $prefix): string
    {
        $p = $prefix;
        for ($i = 2; FaultCodeGroup::where('prefix', $p)->exists(); $i++) {
            $p = $prefix.$i;
        }

        return $p;
    }
}
