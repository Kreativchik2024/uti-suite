<?php

namespace App\Http\Controllers;

use App\Models\Achievement;
use App\Models\AchievementNorm;
use App\Models\AuditLog;
use App\Services\Achievements;
use App\Services\AchievementTally;
use Illuminate\Http\Request;
use Illuminate\Support\Collection;
use Illuminate\Support\Facades\DB;

/**
 * Достижения. Свои видит только владелец — мастеру и администратору чужие тоже закрыты.
 * Напоказ (профиль и «Витрина») — только то, у чего владелец сам поставил галочку.
 */
class AchievementController extends Controller
{
    /** Сколько последних недельных и месячных показывать. */
    private const RECENT = 60;

    public function index(Request $r, Achievements $service)
    {
        $employee = $r->user()->employee;
        if (! $employee) {
            return view('achievements.index', ['employee' => null]);
        }

        if ($r->boolean('live')) {
            return response()->view('achievements.live', $service->dashboard($employee->id, cachedOnly: false))
                ->header('Cache-Control', 'private, no-store')
                ->header('X-Achievements-Live', '1');
        }

        $mine = fn () => Achievement::query()->where('employee_id', $employee->id);
        $places = $mine()->whereIn('period', ['week', 'month'])->orderByDesc('period_start')->orderBy('level')->limit(self::RECENT)->get();
        $data = [
            'employee' => $employee,
            'holding' => $mine()->where('period', 'all')->whereNull('ended_on')->orderBy('level')->get(),
            'lost' => $mine()->where('period', 'all')->whereNotNull('ended_on')->orderByDesc('ended_on')->limit(20)->get(),
            'days' => self::collapse($mine()->where('period', 'day')->orderByDesc('level')->orderByDesc('period_start')->get()),
            'good' => $places->where('negative', false),
            'bad' => $places->where('negative', true),
            'once' => $mine()->where('period', 'once')->orderByDesc('period_start')->orderByDesc('level')->get(),
            'dashboard' => $service->dashboard($employee->id, cachedOnly: ! $r->boolean('full')),
            'locked' => Achievements::locked($employee->id),
        ];
        // Новое подсвечивается один раз: строки выше уже прочитаны.
        // Пересчёт достижений может менять те же строки одновременно (Deadlock 1213) — до 3 попыток.
        $unseen = $mine()->whereNull('seen_at')->pluck('id');
        if ($unseen->isNotEmpty()) {
            DB::transaction(fn () => $mine()->whereKey($unseen)->whereNull('seen_at')->toBase()->update(['seen_at' => now()]), 3);
        }

        return view('achievements.index', $data);
    }

    /** Галочка «Показывать всем» — только у своей награды. */
    public function toggle(Request $r, Achievement $achievement)
    {
        $employee = $r->user()->employee;
        abort_unless($employee && $achievement->employee_id === $employee->id, 404);   // чужие «не существуют»
        $public = (bool) $r->validate(['public' => ['required', 'boolean']])['public'];
        abort_if($public && $achievement->ended_on, 422, 'Награда уже перешла к другому');

        // У дневных галочка одна на счётчик («Норма ×2 — 14 раз»)
        $q = $achievement->period === 'day'
            ? Achievement::query()->where('employee_id', $employee->id)->where('period', 'day')
                ->where('code', $achievement->code)->where('level', $achievement->level)
            : Achievement::query()->whereKey($achievement->id);
        $q->update(['is_public' => $public]);

        return back()->with('ok', $public ? 'Достижение видно всем' : 'Достижение видите только вы');
    }

    /** Витрина: то, что сотрудники выставили сами. */
    public function showcase()
    {
        $people = Achievement::query()->shown()
            ->whereHas('employee', fn ($q) => $q->where('is_active', true)
                ->whereHas('user', fn ($u) => $u->where('is_active', true)->where('role', '!=', 'otk')))
            ->with('employee')->orderBy('level')->orderByDesc('period_start')->get()
            ->groupBy('employee_id')
            ->map(fn ($rows) => ['employee' => $rows->first()->employee, 'badges' => self::collapse($rows)])
            ->sortBy(fn ($p) => $p['employee']->short_name)->values();

        return view('achievements.showcase', ['people' => $people]);
    }

    public function norms()
    {
        return view('achievements.norms', ['sheets' => AchievementTally::sheets(), 'norms' => AchievementNorm::map()]);
    }

    public function saveNorms(Request $r)
    {
        $data = $r->validate(
            ['norms' => ['required', 'array'], 'norms.*' => ['nullable', 'integer', 'min:0', 'max:100000']],
            ['norms.*.integer' => 'Норма — целое число.', 'norms.*.min' => 'Норма не может быть меньше нуля.', 'norms.*.max' => 'Слишком большая норма.']);

        $old = AchievementNorm::map();
        $changes = [];
        foreach (AchievementTally::sheets() as $slug => $cfg) {
            if (! array_key_exists($slug, $data['norms'])) {
                continue;
            }
            $new = (int) $data['norms'][$slug];
            if ($new === ($old[$slug] ?? 0)) {
                continue;
            }
            AchievementNorm::updateOrCreate(['sheet' => $slug], ['norm' => $new, 'updated_by' => $r->user()->id]);   // 0 — не задана
            $changes[] = $cfg['title'].': '.($old[$slug] ?? '—').' → '.($new ?: '—');
        }
        if ($changes) {
            AuditLog::write('norms', 'updated', mb_strimwidth('Нормы за смену. '.implode('; ', $changes), 0, 250, '…'), ['section_id' => null]);
            Achievements::forgetLive();
        }

        return back()->with('ok', $changes ? 'Нормы сохранены' : 'Изменений нет');
    }

    /** Одинаковые дневные — одной карточкой со счётчиком times. */
    public static function collapse(Collection $rows): Collection
    {
        return $rows->groupBy(fn ($a) => $a->period === 'day' ? "day|{$a->code}|{$a->level}" : "id|{$a->id}")
            ->map(function ($g) {
                $a = $g->first();
                $a->times = $g->count();
                $a->fresh_count = $g->whereNull('seen_at')->count();

                return $a;
            })->values();
    }
}
