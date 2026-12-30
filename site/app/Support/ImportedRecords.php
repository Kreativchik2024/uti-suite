<?php

namespace App\Support;

use App\Services\AchievementTally;
use Carbon\Carbon;
use Illuminate\Support\Facades\DB;

/**
 * Записи, загруженные из файла (таблица imported_records). Новые отмечает сам импорт, прежние находит detect():
 * импорт ставит записи время внесения из файла, а журнал действий хранит настоящее — у внесённых вручную они совпадают.
 */
final class ImportedRecords
{
    private const TABLE = 'imported_records';
    private const TOLERANCE = 120;   // секунд между записью и отметкой в журнале

    public static function mark(string $sheet, int $id): void
    {
        DB::table(self::TABLE)->insertOrIgnore(['sheet' => $sheet, 'record_id' => $id]);
    }

    /** Убрать импортированные из запроса записей вкладки. */
    public static function exclude($query, string $sheet, string $table): void
    {
        $query->whereNotExists(fn ($q) => $q->selectRaw('1')->from(self::TABLE)
            ->where(self::TABLE . '.sheet', $sheet)->whereColumn(self::TABLE . '.record_id', "$table.id"));
    }

    /**
     * Найти импортированные записи. $save = false — только посчитать.
     *
     * @return array<string, array{total: int, imported: int}> по вкладкам
     */
    public static function detect(bool $save = true): array
    {
        $out = [];
        foreach (AchievementTally::sheets() as $slug => $cfg) {
            $known = array_flip(DB::table(self::TABLE)->where('sheet', $slug)->pluck('record_id')->all());
            $logged = DB::table('audit_logs')->where('area', 'records')->where('action', 'created')->where('subject_type', $slug)
                ->groupBy('subject_id')->selectRaw('subject_id, MIN(created_at) AS at')->pluck('at', 'subject_id')->all();

            $total = 0; $found = [];
            foreach ($cfg['model']::query()->toBase()->select(['id', 'created_at', 'updated_at'])->orderBy('id')->cursor() as $r) {
                $total++;
                if (isset($known[$r->id]) || self::looksImported($r, $logged[$r->id] ?? null)) $found[] = $r->id;
            }
            $out[$slug] = ['total' => $total, 'imported' => count($found)];
            if (! $save) continue;
            foreach (array_chunk($found, 500) as $ids) {
                DB::table(self::TABLE)->insertOrIgnore(array_map(fn ($id) => ['sheet' => $slug, 'record_id' => $id], $ids));
            }
        }

        return $out;
    }

    private static function looksImported(object $r, ?string $loggedAt): bool
    {
        if (! $r->created_at) return false;
        $created = Carbon::parse($r->created_at);
        if ($loggedAt) return abs($created->diffInSeconds(Carbon::parse($loggedAt))) > self::TOLERANCE;

        // Журнала тогда ещё не было (или он очищен): в файле время без секунд, а сохранена запись заметно позже
        return $created->second === 0 && $r->updated_at && $created->diffInSeconds(Carbon::parse($r->updated_at), false) > self::TOLERANCE;
    }
}
