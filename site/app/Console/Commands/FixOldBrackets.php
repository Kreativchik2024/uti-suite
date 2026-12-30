<?php

namespace App\Console\Commands;

use App\Models\AuditLog;
use App\Models\CameraBracketRecord;
use Illuminate\Console\Command;
use Illuminate\Support\Facades\DB;

/**
 * Исправляет кронштейны, которые прежняя версия при повторном заведении того же S/N «объединяла»:
 * старая запись перезаписывалась данными нового заведения, и прошлое заведение (брак, ремонт) нельзя было открыть.
 *
 * По журналу действий (события «объединено» и «изменено» с полями «было → стало») команда восстанавливает:
 *  - старая запись возвращается к тому, какой была до первого объединения;
 *  - каждое повторное заведение снова становится отдельной записью (с датой и автором заведения).
 * Дальше записи связаны по S/N: в карточке — «История заведений», в списке — по одной строке на S/N.
 */
class FixOldBrackets extends Command
{
    protected $signature = 'brackets:fix-old
        {--dry-run : Только показать, что будет восстановлено, ничего не меняя}
        {--force : Не спрашивать подтверждение}';

    protected $description = 'Вернуть отдельными записями повторные заведения кронштейнов, которые были перезаписаны';

    private const SHEET = 'camera_bracket';

    public function handle(): int
    {
        $ids = AuditLog::where('area', 'records')->where('subject_type', self::SHEET)->where('action', 'merged')
            ->distinct()->pluck('subject_id');

        $plans = [];
        foreach ($ids as $id) {
            $rec = CameraBracketRecord::find($id);
            if (! $rec) continue;
            // уже исправлена: после последнего «объединено» есть «восстановлено» — повторно не трогаем
            $lastMerge = AuditLog::where('subject_type', self::SHEET)->where('subject_id', $id)->where('action', 'merged')->max('id');
            if (AuditLog::where('subject_type', self::SHEET)->where('subject_id', $id)->where('action', 'unmerged')
                ->where('id', '>', $lastMerge)->exists()) continue;
            $plan = $this->plan($rec);
            if ($plan['entries']) $plans[] = $plan;
        }

        if (! $plans) {
            $this->info('Перезаписанных кронштейнов нет — исправлять нечего.');
            return self::SUCCESS;
        }

        $this->info('Кронштейнов к исправлению: ' . count($plans) . ', заведений вернётся отдельными записями: '
            . array_sum(array_map(fn ($p) => count($p['entries']), $plans)));
        $this->table(['ID', 'S/N', 'Было до объединения', 'Повторные заведения'], array_map(fn ($p) => [
            $p['record']->id,
            $p['record']->serial_number,
            $this->describe($p['original']),
            implode('; ', array_map(fn ($e) => $e['at']?->format('d.m.Y H:i') . ' — ' . $this->describe($e['state']), $p['entries'])),
        ], $plans));

        if ($this->option('dry-run')) return self::SUCCESS;
        if (! $this->option('force') && ! $this->confirm('Восстановить?', false)) {
            $this->warn('Отменено.');
            return self::SUCCESS;
        }

        $created = 0;
        foreach ($plans as $p) {
            DB::transaction(function () use ($p, &$created) {
                $rec = $p['record'];
                $rec->timestamps = false;
                $rec->forceFill($p['original'])->save();   // в журнале — «изменено» с возвратом полей
                AuditLog::write('records', 'unmerged',
                    "Кронштейн {$rec->serial_number}: запись №{$rec->id} возвращена к первому заведению, повторные заведения — отдельными записями",
                    ['subject_type' => self::SHEET, 'subject_id' => $rec->id]);

                foreach (array_reverse($p['entries']) as $e) {   // от раннего к позднему
                    $new = new CameraBracketRecord();
                    $new->forceFill($e['state'] + ['created_by' => $e['user_id'], 'updated_by' => $e['user_id']]);
                    $new->created_at = $e['at'];
                    $new->updated_at = $e['at'];
                    $new->save();
                    $created++;
                    AuditLog::write('records', 'unmerged',
                        "Кронштейн {$rec->serial_number}: заведение от " . $e['at']?->format('d.m.Y H:i')
                        . " восстановлено отдельной записью №{$new->id} (было записано поверх №{$rec->id})",
                        ['subject_type' => self::SHEET, 'subject_id' => $new->id]);
                }
            });
        }

        $this->info("Готово: восстановлено заведений {$created}.");
        return self::SUCCESS;
    }

    /**
     * Разбор журнала записи от новых событий к старым: откатываем «изменено» и на каждом «объединено»
     * запоминаем состояние — это данные того повторного заведения.
     * @return array{record: CameraBracketRecord, original: array, entries: list<array{state: array, at: mixed, user_id: ?int}>}
     */
    private function plan(CameraBracketRecord $rec): array
    {
        $fields = array_values(array_diff($rec->getFillable(), ['created_by', 'updated_by']));
        $state = [];
        foreach ($fields as $f) $state[$f] = $rec->getRawOriginal($f);

        $events = AuditLog::where('area', 'records')->where('subject_type', self::SHEET)->where('subject_id', $rec->id)
            ->whereIn('action', ['updated', 'merged'])->orderByDesc('id')->get();

        $entries = [];
        $pending = null;   // «объединено», для которого ещё не встретили его «изменено»
        $push = function ($merge) use (&$entries, &$state) {
            $entries[] = ['state' => $state, 'at' => $merge->created_at, 'user_id' => $merge->user_id];
        };

        foreach ($events as $e) {
            if ($e->action === 'merged') {
                if ($pending) $push($pending);   // повторное заведение без изменений полей
                $pending = $e;
                continue;
            }
            if ($pending && $e->id < $pending->id) {   // «изменено» этого объединения: до отката — данные заведения
                $push($pending);
                $pending = null;
            }
            foreach ((array) $e->changes as $f => $pair) {
                if (in_array($f, $fields, true)) $state[$f] = is_array($pair) ? ($pair[0] ?? null) : null;
            }
        }
        if ($pending) $push($pending);

        return ['record' => $rec, 'original' => $state, 'entries' => $entries];
    }

    private function describe(array $s): string
    {
        $parts = array_filter([
            $s['record_date'] ?? null ? \Carbon\Carbon::parse($s['record_date'])->format('d.m.Y') : null,
            $s['camera_status'] ?? null ? 'камера: ' . $s['camera_status'] : null,
            $s['worker1'] ?? null,
        ]);

        return $parts ? implode(', ', $parts) : '—';
    }
}
