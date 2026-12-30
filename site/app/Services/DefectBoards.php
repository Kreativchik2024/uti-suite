<?php

namespace App\Services;

use App\Models\AuditLog;
use App\Models\DefectBoard;
use App\Models\PgpRecord;
use App\Models\ResearchRecord;
use App\Models\Setting;
use App\Models\User;
use Carbon\Carbon;

/**
 * Журнал бракованных бортов (таблица defect_boards), три графы:
 *  - «В ремонте» — запись ПГП с браком (то же правило, что в статистике);
 *  - «Поступил повторно на испытание» — исследование отправлено на испытания или заведена повторная проверка ПГП;
 *  - «Списан» — вручную (мастер, админ, технолог), с причиной; можно вернуть.
 * Учёт — с даты defect_boards.since: записи ПГП, заведённые раньше (или с более ранней датой проверки), не берутся.
 */
class DefectBoards
{
    public function __construct(private PgpDefectResearch $defects) {}

    public function since(): Carbon
    {
        return Carbon::parse(Setting::get('defect_boards.since', now()->startOfDay()->format('Y-m-d H:i:s')));
    }

    /** Запись ПГП заведена после начала учёта (импорт старых данных — по дате проверки — тоже не берётся). */
    public function tracks(PgpRecord $pgp): bool
    {
        $since = $this->since();
        // атрибуты могут прийти строкой (forceFill/запрос без каста) — разбираем сами
        $created = $pgp->getRawOriginal('created_at') ?? $pgp->getAttributes()['created_at'] ?? null;
        if ($created && Carbon::parse($created)->lt($since)) return false;

        $date = $pgp->getAttributes()['record_date'] ?? null;

        return ! $date || ! Carbon::parse($date)->lt($since->copy()->startOfDay());
    }

    /** Вызывается после сохранения записи ПГП. */
    public function syncPgp(PgpRecord $pgp): void
    {
        // Повторная проверка после ремонта: прошлый брак борта поступил повторно на испытание
        if ($pgp->after_research_id) {
            $this->toRetest(DefectBoard::query()->where('research_record_id', $pgp->after_research_id)->first()
                ?? $this->forResearch(ResearchRecord::find($pgp->after_research_id)));
        }

        // Борт сдан на ПГП более поздней записью (тот же № фюзеляжа) — прошлый брак: «Поступил повторно на испытание»
        if ($pgp->status === 'Сдан') $this->retestPassed($pgp);

        $row = DefectBoard::query()->where('pgp_record_id', $pgp->id)->first();

        if (! $this->tracks($pgp) || ! $this->defects->isDefect($pgp)) {
            // Брак сняли (исправили статус ошибочной записи) — из журнала убираем, списанные не трогаем
            if ($row && $row->status !== 'scrapped') $row->delete();
            return;
        }

        $snapshot = [
            'board_number'    => $pgp->board_number,
            'board_type'      => $pgp->board_type,
            'fuselage_number' => $pgp->fuselage_number,
            'defect_reason'   => $pgp->defect_reason,
            'fault_code'      => $pgp->fault_code,
        ];

        if ($row) {
            $row->fill($snapshot)->save();
            return;
        }

        $research = $pgp->researches()->orderByDesc('id')->first();
        $row = DefectBoard::create($snapshot + [
            'pgp_record_id'      => $pgp->id,
            'research_record_id' => $research?->id,
            'status'             => 'repair',
            'defect_at'          => now(),
        ]);
        if ($research?->repair_status === 'conveyor') $this->toRetest($row);
    }

    /** Вызывается после сохранения исследования. */
    public function syncResearch(ResearchRecord $research): void
    {
        $row = $this->forResearch($research);
        if (! $row) return;

        if ($row->research_record_id === null) $row->forceFill(['research_record_id' => $research->id])->save();

        if ($research->repair_status === 'conveyor') {
            $this->toRetest($row);
        } elseif ($row->status === 'retest' && $research->wasChanged('repair_status')
            && $research->getOriginal('repair_status') === 'conveyor' && ! $research->recheck()->exists()) {
            // Отправку на испытания отменили, а повторной проверки ещё не было — борт снова в ремонте
            $row->forceFill(['status' => 'repair', 'retest_at' => null])->save();
        }
    }

    public function scrap(DefectBoard $row, User $user, ?string $reason): void
    {
        $row->forceFill(['status' => 'scrapped', 'scrapped_at' => now(), 'scrapped_by' => $user->id, 'scrap_reason' => $reason])->save();
        AuditLog::write('defect_boards', 'status', "Борт {$row->board_number} списан (брак ПГП #{$row->pgp_record_id})" . ($reason ? ": {$reason}" : ''),
            ['subject_type' => 'defect_board', 'subject_id' => $row->id]);
    }

    public function restore(DefectBoard $row): void
    {
        $row->forceFill(['status' => $row->retest_at ? 'retest' : 'repair', 'scrapped_at' => null, 'scrapped_by' => null, 'scrap_reason' => null])->save();
        AuditLog::write('defect_boards', 'status', "Борт {$row->board_number}: списание отменено (брак ПГП #{$row->pgp_record_id})",
            ['subject_type' => 'defect_board', 'subject_id' => $row->id]);
    }

    /**
     * Статистика за период: сколько бортов поступило в ремонт, повторно на испытание и списано
     * (по дате события), и сколько их в каждой графе сейчас.
     * @return array{period: array<string,int>, now: array<string,int>}
     */
    public function stats(Carbon $from, Carbon $to): array
    {
        $range = [$from->copy()->startOfDay(), $to->copy()->endOfDay()];
        $now = DefectBoard::query()->selectRaw('status, COUNT(*) AS c')->groupBy('status')->pluck('c', 'status');

        return [
            'period' => [
                'repair'   => DefectBoard::query()->whereBetween('defect_at', $range)->count(),
                'retest'   => DefectBoard::query()->whereBetween('retest_at', $range)->count(),
                'scrapped' => DefectBoard::query()->where('status', 'scrapped')->whereBetween('scrapped_at', $range)->count(),
            ],
            'now' => array_map(fn ($k) => (int) ($now[$k] ?? 0), array_combine(array_keys(DefectBoard::STATUSES), array_keys(DefectBoard::STATUSES))),
        ];
    }

    /**
     * Запись ПГП «Сдан»: строки журнала «В ремонте» с тем же № фюзеляжа от более ранних записей ПГП
     * переходят в «Поступил повторно на испытание». Ничего не удаляется; списанные не трогаем.
     * @return int сколько перенесено
     */
    public function retestPassed(PgpRecord $pgp): int
    {
        $fuselage = trim((string) $pgp->fuselage_number);
        if ($fuselage === '' || ! $pgp->id) return 0;

        $rows = DefectBoard::query()
            ->where('status', 'repair')
            ->where('pgp_record_id', '<', $pgp->id)
            ->whereRaw('TRIM(fuselage_number) = ?', [$fuselage])   // регистр — по сравнению БД (MySQL ci)
            ->get();

        foreach ($rows as $row) {
            $this->toRetest($row);
            AuditLog::write('defect_boards', 'status', "Борт {$row->board_number} (фюзеляж {$row->fuselage_number}): поступил повторно на испытание — сдан на ПГП #{$pgp->id} (брак ПГП #{$row->pgp_record_id})",
                ['subject_type' => 'defect_board', 'subject_id' => $row->id]);
        }

        return $rows->count();
    }

    private function forResearch(?ResearchRecord $research): ?DefectBoard
    {
        if (! $research?->pgp_record_id) return null;

        return DefectBoard::query()->where('pgp_record_id', $research->pgp_record_id)->first();
    }

    private function toRetest(?DefectBoard $row): void
    {
        if (! $row || $row->status !== 'repair') return;

        $row->forceFill(['status' => 'retest', 'retest_at' => now()])->save();
    }
}
