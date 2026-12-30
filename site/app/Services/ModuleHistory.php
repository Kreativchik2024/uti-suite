<?php

namespace App\Services;

use App\Models\PgpRecord;
use App\Models\ResearchRecord;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Support\Collection;

/**
 * Журнал модуля по этапам — как журнал борта на ПГП, только с точки зрения одного модуля (по S/N):
 *   1. Прошивка и настройка — все проверки этого S/N во вкладке (Кросс 3), прошивка камеры
 *   2. Сборка — кронштейн с камерой (все заведения S/N кронштейна; для камеры — кронштейны с этим № камеры)
 *   3. ПГП — борта, на которые модуль ставили (S/N Кросс 3 / S/N камеры в записи ПГП), сдан или брак
 *   4. Ремонт — исследования по S/N модуля и исследования бортов, где он стоял: статусы, ремонт/замена, комментарии
 *   5. Технолог — акты, приёмка, пометки
 * Цепочка камеры: прошивка (№ камеры) ⇄ кронштейн (№ камеры → S/N кронштейна) → ПГП (S/N кронштейна).
 */
class ModuleHistory extends BoardHistory
{
    /** Вкладки, у которых есть журнал модуля. */
    public const SHEETS = ['cross3', 'camera_bracket', 'night_camera_assembly'];

    /** @return array|null данные для records._board_journal; null — нет номера, показывать нечего */
    public function forModule(string $sheet, Model $record): ?array
    {
        if (! in_array($sheet, self::SHEETS, true)) return null;

        $cross3 = $brackets = $cameras = [];
        match ($sheet) {
            'cross3'                => $cross3 = self::clean([$record->serial_number]),
            'camera_bracket'        => [$brackets, $cameras] = [self::clean([$record->serial_number]), self::clean([$record->camera_serial])],
            'night_camera_assembly' => $cameras = self::clean([$record->camera_serial]),
        };
        if (! $cross3 && ! $brackets && ! $cameras) return null;

        // Кронштейны: по S/N кронштейна и по № камеры; из них — остальные номера цепочки
        $bracketRecs = collect();
        if ($sheet === 'camera_bracket') {
            // все заведения этого кронштейна; камеру в нём могли поменять — берём все его камеры
            $bracketRecs = $this->match('camera_bracket', ['serial_number' => $brackets, 'camera_serial' => $brackets ? [] : $cameras]);
            $cameras = self::clean(array_merge($cameras, $bracketRecs->pluck('camera_serial')->all()));
        } elseif ($sheet === 'night_camera_assembly') {
            // кронштейны, в которые ставили эту камеру
            $bracketRecs = $this->match('camera_bracket', ['camera_serial' => $cameras]);
            $brackets = self::clean($bracketRecs->pluck('serial_number')->all());
        }

        $peripherals = [];
        foreach ($this->match('cross3', ['serial_number' => $cross3]) as $r) $peripherals[] = ['cross3', config('sheets.map.cross3'), $r];
        foreach ($this->match('night_camera_assembly', ['camera_serial' => $cameras]) as $r) $peripherals[] = ['night_camera_assembly', config('sheets.map.night_camera_assembly'), $r];
        foreach ($bracketRecs as $r) $peripherals[] = ['camera_bracket', config('sheets.map.camera_bracket'), $r];

        // Борта: S/N Кросс 3 или S/N камеры/кронштейна в записи ПГП
        $pgps = $this->match('pgp', ['cross3_number' => $cross3, 'bracket_serial' => array_merge($brackets, $cameras)]);

        // Исследования: по S/N модуля и по бортам, где модуль стоял
        $numbers = array_values(array_unique(array_merge($cross3, $brackets, $cameras)));
        $researches = ResearchRecord::query()
            ->where(function ($q) use ($numbers, $pgps) {
                $this->whereIn($q, ['module_serial' => $numbers, 'bracket_serial' => $numbers]);
                if ($pgps->isNotEmpty()) $q->orWhereIn('pgp_record_id', $pgps->pluck('id'));
            })
            ->with(['comments.user', 'creator'])->orderBy('id')->get();

        $events = [];
        foreach ($peripherals as [$slug, $cfg, $rec]) {
            $ev = $this->peripheralEvent($slug, $cfg, $rec);
            if ($slug === $sheet && $rec->is($record)) $ev['title'] .= ' — эта запись';
            $events[] = $ev;
        }
        foreach ($pgps as $p) {
            foreach ($this->pgpEvents($p) as $ev) {
                $ev['title'] = 'Борт ' . ($p->board_number ?: '№' . $p->id) . ': ' . $ev['title'];
                $events[] = $ev;
            }
        }
        foreach ($researches as $r) {
            foreach ($this->researchEvents($r) as $ev) {
                if (($ev['rank'] ?? 0) === 0 && ! $this->isModuleResearch($r, $numbers)) {
                    $p = $pgps->firstWhere('id', $r->pgp_record_id);
                    $ev['title'] .= ' по борту ' . ($p?->board_number ?: '№' . $r->pgp_record_id);
                }
                $events[] = $ev;
            }
        }
        array_push($events, ...$this->logEvents($pgps, $researches));

        $order = array_flip(array_keys(self::STAGES));
        usort($events, fn ($a, $b) => [$a['at']?->getTimestamp() ?? 0, $order[$a['stage']], $a['rank'] ?? 0]
            <=> [$b['at']?->getTimestamp() ?? 0, $order[$b['stage']], $b['rank'] ?? 0]);

        $stages = [];
        foreach (self::STAGES as $k => $label) {
            $stages[$k] = ['label' => $label, 'count' => count(array_filter($events, fn ($e) => $e['stage'] === $k))];
        }

        // «Собрано по номерам»: подпись => номера
        $keys = array_filter([
            'S/N Кросс 3'      => implode(', ', $cross3),
            'S/N кронштейна'   => implode(', ', $brackets),
            '№ камеры'         => implode(', ', $cameras),
        ]);

        return [
            'board'   => null,
            'keys'    => $keys,
            'stage'   => $this->moduleNow($peripherals, $pgps, $researches),
            'stages'  => $stages,
            'events'  => $events,
            'changes' => $this->changes($pgps, $researches, $peripherals),
        ];
    }

    /** Где модуль сейчас — по самому свежему: проверка модуля, проверка борта на ПГП, исследование. */
    private function moduleNow(array $peripherals, Collection $pgps, Collection $researches): array
    {
        $cands = [];
        foreach ($peripherals as [$slug, $cfg, $rec]) {
            $ok = $this->isGood($cfg, $rec);
            $cands[] = [$rec->created_at, ['label' => ($cfg['title'] ?? $slug) . ': ' . ($ok ? 'исправен' : 'брак'), 'tone' => $ok ? 'good' : 'bad']];
        }
        foreach ($pgps as $p) {
            $passed = $p->status === 'Сдан';
            $cands[] = [$p->updated_at ?? $p->created_at, ['label' => 'Борт ' . ($p->board_number ?: '№' . $p->id) . ': ' . ($passed ? 'сдан на ПГП' : 'брак на ПГП'), 'tone' => $passed ? 'good' : 'bad']];
        }
        foreach ($researches as $r) {
            $s = ResearchRecord::STATUSES[$r->repair_status ?: 'new'] ?? ResearchRecord::STATUSES['new'];
            $cands[] = [$r->updated_at ?? $r->created_at, ['label' => "Исследование №{$r->id}: {$s['label']}", 'tone' => $s['tone']]];
        }
        if (! $cands) return ['label' => 'Нет данных', 'tone' => 'neutral'];
        usort($cands, fn ($a, $b) => ($a[0]?->getTimestamp() ?? 0) <=> ($b[0]?->getTimestamp() ?? 0));

        return end($cands)[1];
    }

    private function isModuleResearch(ResearchRecord $r, array $numbers): bool
    {
        $lower = array_map('mb_strtolower', $numbers);
        foreach (['module_serial', 'bracket_serial'] as $f) {
            if (in_array(mb_strtolower(trim((string) $r->{$f})), $lower, true)) return true;
        }

        return false;
    }

    /** Записи вкладки, где одно из полей равно одному из номеров (без регистра и пробелов по краям). */
    private function match(string $sheet, array $byField): Collection
    {
        $byField = array_filter($byField);
        $model = config("sheets.map.$sheet.model");
        if (! $byField || ! $model) return collect();

        return $model::query()->with('creator')
            ->where(fn ($q) => $this->whereIn($q, $byField))
            ->orderBy('created_at')->orderBy('id')->get();
    }

    private function whereIn($q, array $byField): void
    {
        foreach (array_filter($byField) as $field => $numbers) {
            $lower = array_map('mb_strtolower', $numbers);
            $q->orWhereRaw("LOWER(TRIM(`$field`)) IN (" . implode(',', array_fill(0, count($lower), '?')) . ')', $lower);
        }
    }

    /** Непустые номера без пробелов по краям, без повторов (без учёта регистра). */
    private static function clean(array $values): array
    {
        $out = [];
        foreach ($values as $v) {
            $v = trim((string) $v);
            if ($v !== '' && mb_strlen($v) >= 3) $out[mb_strtolower($v)] ??= $v;
        }

        return array_values($out);
    }
}
