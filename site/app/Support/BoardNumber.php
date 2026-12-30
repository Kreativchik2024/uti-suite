<?php

namespace App\Support;

/**
 * Приведение номера борта к общему виду: МН → «S50Z100844-MH-02T», УМН → «S50Z100844-УMH-02T»:
 *  - без пробелов, заглавными;
 *  - русские буквы-двойники → латиница (М→M, Н→H, Т→T, С→C, …), кроме У в обозначении УМН;
 *  - старое латинское YMH приводится к УMH, если это УМН, или к MH, если выбран МН;
 *  - если после цифр нет букв, обозначение берётся из выбранного типа, хвост по умолчанию — «02T»;
 *  - СОН получает вид «S50Z100844-MH-02T-СОН»;
 *  - любые тире/подчёркивания → обычный дефис «-»;
 *  - дефисы перед типом и хвостом «02T» ставим сами, неполные «02», «T» и лишний ноль в «002T» исправляем;
 *  - дополнительный хвост сохраняется: «S50z-100-903-мн-02t-008-manet» → «S50Z100903-MH-02T-008-MANET».
 */
class BoardNumber
{
    /** Русские буквы, которые на вид совпадают с латинскими. */
    private const TO_LATIN = [
        'А' => 'A', 'В' => 'B', 'Е' => 'E', 'К' => 'K', 'М' => 'M', 'Н' => 'H',
        'О' => 'O', 'Р' => 'P', 'С' => 'C', 'Т' => 'T', 'Х' => 'X', 'У' => 'Y',
    ];

    /** Таблица «русская буква → латинская» (для той же нормализации в форме, на JS). */
    public static function toLatin(): array
    {
        return self::TO_LATIN;
    }

    /** Шесть цифр после Z — ключ, по которому номер борта не должен повторяться. */
    public static function duplicateKey(?string $value): ?string
    {
        if ($value === null) return null;

        $v = strtr(mb_strtoupper($value), self::TO_LATIN);
        $v = preg_replace('/[^A-Z0-9]+/u', '', $v);

        return preg_match('/Z(\d{6})/', $v, $m) ? $m[1] : null;
    }

    public static function normalize(?string $value, ?string $boardType = null): ?string
    {
        if ($value === null) return null;

        $plain = trim(preg_replace('/\s+/u', ' ', $value));

        $v = strtr(mb_strtoupper(str_replace(' ', '', $plain)), self::TO_LATIN);
        $v = preg_replace('/[‐-―−_.\/-]+/u', '', $v);   // все дефисы/тире/_ . / убираем — дефис ставим сами

        // Тип даёт обозначение, даже если в исходном номере только S50Z и цифры.
        // МН → MH-02T, УМН → УMH-02T, СОН → MH-02T-СОН. Старый YMH означает УМН.
        if (preg_match('/^(S\d+Z\d+)(.*)$/u', $v, $m)) {
            $rest = $m[2];
            $letters = '';
            foreach (['YMH', 'MH', 'COH'] as $marker) {
                if (str_starts_with($rest, $marker)) {
                    $letters = $marker;
                    $rest = substr($rest, strlen($marker));
                    break;
                }
            }
            if ($letters === '' && ! str_starts_with($rest, 'MANET') && preg_match('/^([A-Z]+)(.*)$/', $rest, $parts)) {
                $letters = $parts[1];
                $rest = $parts[2];
            }

            $suffix = '';
            if (preg_match('/^(\d{2}[A-Z])(.*)$/', $rest, $parts)) {
                $suffix = $parts[1];
                $rest = $parts[2];
            } elseif (preg_match('/^0(\d{2}T)(.*)$/', $rest, $parts)) {
                $suffix = $parts[1];
                $rest = $parts[2];
            } elseif ($rest === '02' || $rest === 'T') {
                $suffix = '02T';
                $rest = '';
            }

            preg_match_all('/\d+|\p{L}+/u', $rest, $parts);
            $tail = $parts[0];
            $type = $boardType;
            if (! $type) {
                if ($letters === 'YMH') $type = 'УМН';
                elseif ($letters === 'COH' || in_array('COH', $tail, true)) $type = 'СОН';
                elseif ($letters === 'MH') $type = 'МН';
                elseif ($letters === '' && $tail === ['MANET']) $type = 'МН';
            }
            if ($type === 'СОН') {
                $letters = 'MH';
                $suffix = '02T';
                $tail = array_values(array_diff($tail, ['COH', 'СОН']));
                $tail[] = 'СОН';
            } elseif (in_array($type, ['МН', 'УМН'], true) && preg_match('/^(?:Y?MH|COH)?$/', $letters)) {
                $letters = $type === 'УМН' ? 'УMH' : 'MH';
                $suffix = $suffix ?: '02T';
            }
            $head = $m[1] . ($letters !== '' ? '-' . $letters : '') . ($suffix !== '' ? '-' . $suffix : '');
            return implode('-', array_merge([$head], $tail));
        }

        // Другой вид — не трогаем, только убираем лишние пробелы
        return $plain;
    }
}
