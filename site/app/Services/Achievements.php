<?php

namespace App\Services;

use App\Models\Achievement;
use App\Models\AchievementNorm;
use App\Models\Setting;
use App\Support\ImportedRecords;
use App\Support\Pulse;
use App\Support\StatsCache;
use Carbon\Carbon;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\DB;

/**
 * Достижения: день (множитель нормы, день без брака), неделя и месяц (места 1–3 в плюс и в минус),
 * за всё время (переходящие места 1–3) и личные — навсегда. Настройки — config/achievements.php;
 * «personal» там — личные и шуточные без мест.
 *
 * Итог периода появляется после его конца, ещё grace_days дней пересчитывается и закрепляется.
 * Команда achievements:refresh — каждый час, пока включён сервер; пропущенные периоды догоняются.
 */
class Achievements
{
    /** Достижения без мест и степеней (и все из config achievements.personal). */
    private const PLAIN = ['clean_day', 'norm_week'];

    private const EPS = 0.0001;   // доли общей работы складываются с погрешностью

    private const CATCH_UP = 62;

    private const BATCH_SECONDS = 45;

    private const CALCULATION_VERSION = 'worker-quantity-v4';

    private const PROGRESS = 'achievements.recount';

    private const PERIODS = ['day', 'week', 'month'];

    /** @var array<int, array<string, float>> сотрудник => день => новый личный рекорд */
    private array $records = [];

    public function __construct(private AchievementTally $tally) {}

    public static function isPlain(string $code): bool
    {
        return in_array($code, self::PLAIN, true) || config("achievements.personal.$code") !== null;
    }

    /**
     * Личные, которых у сотрудника ещё нет. Секретные — без названия, условия и своей картинки.
     *
     * @return list<array{title:string, hint:string, art:string}>
     */
    public static function locked(int $employeeId): array
    {
        $have = Achievement::query()->where('employee_id', $employeeId)->distinct()->pluck('code')->flip();
        $out = [];
        foreach (config('achievements.personal') as $code => $p) {
            if (isset($have[$code])) {
                continue;
            }
            $out[] = empty($p['secret'])
                ? ['title' => $p['title'], 'hint' => self::explain($code), 'art' => self::art($code)]
                : ['title' => '???', 'hint' => 'Секретное: откроется, когда получите.', 'art' => self::art('secret')];
        }

        return $out;
    }

    // ------------------------------------------------------------------ подписи

    public static function title(string $code, bool $negative = false): string
    {
        [$kind, $arg] = array_pad(explode(':', $code, 2), 2, '');
        $sheet = config("sheets.map.$arg.title", $arg);

        return match ($kind) {
            'made' => str_replace(':title', $sheet, (config("achievements.made.$arg") ?? config('achievements.made_default'))[$negative ? 1 : 0]),
            'record' => 'Рекорд дня: '.$sheet,
            'norm_day' => 'Дневная норма',
            'clean_day' => 'День без брака',
            'norm_week' => 'Неделя по норме',
            'total' => "Юбилей: $arg изделий",
            'streak' => "Серия без брака: $arg",
            'first_board' => 'Первый сданный борт',
            default => config("achievements.personal.$kind.title") ?? config("achievements.nominations.$kind.".($negative ? 'down' : 'up')) ?? $code,
        };
    }

    public static function hint(string $code, bool $negative = false): string
    {
        [$kind, $arg] = array_pad(explode(':', $code, 2), 2, '');
        $sheet = config("sheets.map.$arg.title", $arg);

        return match ($kind) {
            'made' => $negative ? "Меньше всего изделий в среднем за день: $sheet" : "Больше всего изделий: $sheet",
            'record' => "Больше всего изделий за один день: $sheet",
            'norm_day' => 'Во сколько раз выполнена норма за день',
            'clean_day' => 'За день ни одной записи с браком',
            'norm_week' => 'Норма выполнена во все рабочие дни недели',
            'total' => 'Всего изделий на всех вкладках учёта',
            'streak' => 'Изделий подряд без брака на одной вкладке',
            'first_board' => 'Первый борт, сданный на ПГП',
            default => config("achievements.personal.$kind.hint") ?? config("achievements.nominations.$kind.hint", ''),
        };
    }

    /** Расшифровка: за что и как считается. */
    public static function explain(string $code, bool $negative = false): string
    {
        $kind = explode(':', $code, 2)[0];
        $items = 'Учитываются годные и бракованные изделия. Как в статистике исполнителя, каждому засчитывается всё количество по каждой проверке. Импорт и исследования не входят в выработку.';
        $how = match ($kind) {
            'made', 'recheck' => $negative
                ? 'Считаются те, кто отработал не меньше '.config('achievements.min_days.week').' дней за неделю или '.config('achievements.min_days.month').' за месяц.'
                : ($kind === 'made' ? $items : 'Общая работа делится поровну между исполнителями.'),
            'record' => $items.' Дата «с» — начало владения местом.',
            'total' => $items,
            'norm_day', 'norm_week' => 'Нормы задаёт мастер. Работа на разных вкладках складывается.',
            'norm', 'kpd' => 'Считаются дни, где норма задана для всех вкладок, на которых вы работали.',
            'clean_day' => 'Нужно не меньше '.config('achievements.min_clean_items').' изделий за день.',
            'first_time' => 'Нужно не меньше '.config('achievements.min_first_checks').' проверок за месяц.',
            'doctor' => 'Ремонт засчитывается тому, кто указал его в исследовании.',
            'writer' => 'Примечание засчитывается всем исполнителям записи.',
            default => config("achievements.personal.$kind.how", ''),
        };
        $about = $negative ? (['quality' => 'Самая большая доля записей с браком на вкладках модулей', 'kpd' => 'Самый низкий КПД: выполнение нормы в среднем за день, брак не учитывается',
            'norm' => 'Меньше всего выполнена норма в среднем за день', 'attendance' => 'Меньше всего дней с записями на сайте',
            'recheck' => 'Меньше всего бортов после ремонта проверено в среднем за день'][$kind] ?? self::hint($code, true)) : self::hint($code);

        return rtrim($about, '.').'.'.($how ? ' '.$how : '');
    }

    /**
     * Картинка: public/img/achievements/<имя>.webp или .svg (рисует scripts/achievement_art.py).
     * Нет своей (новая вкладка или порог) — общая для этого вида.
     */
    public static function art(string $code, bool $negative = false): string
    {
        [$kind, $arg] = array_pad(explode(':', $code, 2), 2, '');
        $names = match (true) {
            $kind === 'made' => $negative ? ["down-$arg", 'down-default'] : ["made-$arg", 'made-default'],
            in_array($kind, ['record', 'total', 'streak'], true) => ["$kind-$arg", "$kind-default"],
            in_array($kind, ['norm_day', 'clean_day', 'norm_week', 'first_board', 'secret'], true),
            config("achievements.personal.$kind") !== null => [$kind],
            default => [($negative ? 'down-' : 'up-').$kind],
        };
        foreach ([...$names, 'default'] as $name) {
            foreach (['webp', 'svg'] as $ext) {
                $file = "img/achievements/$name.$ext";
                if (is_file(public_path($file))) {
                    return asset($file).'?v='.filemtime(public_path($file));
                }
            }
        }

        return asset('img/achievements/default.svg');
    }

    public static function valueLabel(string $code, bool $negative, float $value): string
    {
        $kind = explode(':', $code, 2)[0];
        $n = self::number($value, 2);

        return match ($kind) {
            'made' => $n.($negative ? ' шт. в день' : ' шт.'),
            'record', 'monday', 'friday' => $n.' шт. за день',
            'norm_day' => $n.' нормы',
            'norm_week' => $n.' дн.',
            'clean_day', 'total', 'streak', 'best_day', 'nice_number', 'friday13' => $n.' шт.',
            'first_board', 'comeback', 'all_sheets' => '',
            'norm_run' => $n.' дн. подряд',
            'same_days' => 'по '.$n.' шт.',
            'pair' => $n.' общих записей',
            'recheck' => $n.($negative ? ' в день' : ' шт.'),
            'quality' => $n.'% брака',
            'first_time' => $n.'%',
            'kpd' => $n.'%',
            'growth' => '+'.$n.'%',
            default => $n.' '.config("achievements.nominations.$kind.unit", ''),
        };
    }

    /** 1500.50 → «1 500,5», 100.00 → «100». */
    public static function number(float $value, int $decimals): string
    {
        $n = number_format($value, $decimals, ',', ' ');

        return $decimals ? rtrim(rtrim($n, '0'), ',') : $n;
    }

    // ------------------------------------------------------------------ расчёт

    public static function hasBacklog(): bool
    {
        return (bool) Setting::get(self::PROGRESS);
    }

    /** true — завершено, false — есть продолжение, null — уже запущено. */
    public function refresh(?Carbon $today = null): ?bool
    {
        $today = ($today ?? now())->copy()->startOfDay();
        $lock = Cache::lock('achievements-refresh', 3600);
        if (! $lock->get()) {
            return null;
        }
        try {
            Setting::forgetMemo();
            if (! Setting::get('achievements.imports_marked')) {   // импорт, сделанный до появления отметок, — один раз
                ImportedRecords::detect();
                Setting::set('achievements.imports_marked', 1);
            }
            $progress = self::progress();
            if ((! $progress || $progress['mode'] === 'regular') && Setting::get('achievements.calculation_version') !== self::CALCULATION_VERSION) {
                $closed = array_filter(array_map(fn ($period) => Setting::get("achievements.closed.$period"), self::PERIODS));
                if ($closed || Achievement::query()->exists()) {
                    $progress = ['mode' => 'upgrade'];
                }
            }

            return $this->run($today, $progress ?: ['mode' => 'regular']);
        } finally {
            Setting::forgetMemo();
            $lock->release();
        }
    }

    /** @return array{mode:string, version:string, started?:string, cursor?:array<string,string>}|array{} */
    private static function progress(): array
    {
        $progress = json_decode(Setting::get(self::PROGRESS) ?: '[]', true, flags: JSON_THROW_ON_ERROR);

        return ($progress['version'] ?? null) === self::CALCULATION_VERSION ? $progress : [];
    }

    private function firstWorkDay(): ?Carbon
    {
        $first = DB::table('research_repair_items')->whereNotNull('repaired_by')->min('repaired_at');
        foreach (AchievementTally::sheets() as $slug => $cfg) {
            $q = $cfg['model']::query()->toBase();
            ImportedRecords::exclude($q, $slug, (new $cfg['model'])->getTable());
            $at = $q->min('record_date');
            if ($at && (! $first || $at < $first)) {
                $first = $at;
            }
        }

        return $first ? Carbon::parse($first)->startOfDay() : null;
    }

    /** @return list<string> Дни с работой или ремонтом. Пустые годы между датами не перебираем. */
    private function workDays(array $all): array
    {
        $days = $this->records = [];
        $minimum = config('achievements.best_day_after');
        foreach ($all as $id => $person) {
            $days += $person['repair_days'];
            foreach ($person['sheets'] as $sheet) {
                $count = $best = 0;
                foreach ($sheet['days'] as $date => $day) {
                    $days[$date] = true;
                    $made = $day['items'];
                    if ($count >= $minimum && $made > $best + self::EPS) {
                        $this->records[$id][$date] = max($made, $this->records[$id][$date] ?? 0);
                    }
                    $best = max($best, $made);
                    $count++;
                }
            }
        }

        return array_keys($days);
    }

    /** @param array{mode:string, version?:string, started?:string, cursor?:array<string,string>} $progress */
    private function run(Carbon $today, array $progress): bool
    {
        $deadline = hrtime(true) + self::BATCH_SECONDS * 1_000_000_000;
        // При возобновлении после перерыва нельзя закреплять дни, которые ещё можно было править в начале расчёта.
        $progress['version'] = self::CALCULATION_VERSION;
        $progress['started'] ??= $today->toDateString();
        $cutoff = Carbon::parse($progress['started'])->subDays((int) config('achievements.grace_days'));
        $all = $this->tally->build(null, $today, useDaily: true);
        $days = $this->workDays($all);
        $processed = 0;
        $closed = [];
        foreach (self::PERIODS as $period) {
            $last = self::previous($period, self::startOf($period, $today));
            $old = Setting::get("achievements.closed.$period");
            $fixed = self::previous($period, self::startOf($period, $cutoff))->toDateString();
            $baseline = null;
            if ($progress['mode'] === 'regular') {
                $baseline = $old ?: min($fixed, self::previous($period, $last)->toDateString());
            }
            $cursor = $progress['cursor'][$period] ?? $baseline;
            $previous = [];
            foreach ($this->periods($period, $days, $cursor, $last) as $date) {
                if ($processed >= self::CATCH_UP || ($processed > 0 && (hrtime(true) >= $deadline || app()->isDownForMaintenance()))) {
                    return false;
                }
                $start = Carbon::parse($date);
                $awards = $this->awardsFor($period, $start, $all, $previous);
                $seen = $progress['mode'] === 'rebuild' || ($old && $date <= $old);
                $progress['cursor'][$period] = $date;
                DB::transaction(function () use ($period, $start, $awards, $seen, $progress) {
                    $this->syncPeriod($period, $start, $awards, $seen, $progress['mode'] === 'rebuild');
                    Setting::set(self::PROGRESS, json_encode($progress, JSON_THROW_ON_ERROR));
                });
                $processed++;
            }
            $closed[$period] = max($baseline, $fixed);
        }

        $holders = $this->placesFor('all', $all);
        DB::transaction(function () use ($today, $closed, $all, $holders, $progress) {
            $public = [];
            if ($progress['mode'] === 'rebuild') {
                $special = Achievement::query()->whereIn('period', ['all', 'once']);
                $public = (clone $special)->shown()->get();
                $special->delete();
            }
            $this->syncHolders($holders, $today);
            $this->grantMilestones($all, $today, $progress['mode'] === 'upgrade');
            foreach ($public as $a) {
                Achievement::query()->where($a->only(['employee_id', 'period', 'code', 'negative', 'level']))->update(['is_public' => true]);
            }
            foreach ($closed as $period => $date) {
                Setting::set("achievements.closed.$period", $date);
            }
            Setting::set('achievements.calculation_version', self::CALCULATION_VERSION);
            Setting::set(self::PROGRESS, null);
        });
        if ($progress['mode'] !== 'regular') {
            self::forgetLive(includingSheets: true);
        }

        return true;
    }

    /**
     * Всё заново — с дня первой записи, внесённой на сайте (achievements:rebuild; импорт уже отмечен командой).
     * Галочки «Показывать всем» у тех же наград остаются.
     *
     * @return Carbon|false|null с какого дня; null — записей нет; false — уже идёт пересчёт
     */
    public function rebuild(): Carbon|false|null
    {
        $today = now()->startOfDay();
        $lock = Cache::lock('achievements-refresh', 3600);
        if (! $lock->get()) {
            return false;
        }

        try {
            $start = $this->firstWorkDay();

            Setting::set('achievements.imports_marked', 1);
            $progress = self::progress();
            $this->run($today, ($progress['mode'] ?? null) === 'rebuild' ? $progress : ['mode' => 'rebuild']);

            return $start;
        } finally {
            Setting::forgetMemo();
            $lock->release();
        }
    }

    /** @return list<string> Включаем и прежние награды: при удалении последней записи их нужно снять. */
    private function periods(string $period, array $days, ?string $cursor, Carbon $last): array
    {
        $until = $last->toDateString();
        $dates = [];
        foreach ($days as $day) {
            if ($cursor && $day <= $cursor) {
                continue;
            }
            $date = $period === 'day' ? $day : self::startOf($period, Carbon::parse($day))->toDateString();
            if ($date <= $until && (! $cursor || $date > $cursor)) {
                $dates[$date] = true;
            }
        }
        $existing = DB::table('achievements')->where('period', $period)
            ->where('period_start', '<', self::next($period, $last)->toDateString());
        if ($cursor) {
            $existing->where('period_start', '>=', self::next($period, Carbon::parse($cursor))->toDateString());
        }
        foreach ($existing->distinct()->pluck('period_start') as $date) {
            $dates[substr($date, 0, 10)] = true;
        }
        ksort($dates);

        return array_keys($dates);
    }

    /** Дневной результат не зависит от последующих проверок в другие дни. */
    private static function production(array $all, string $date): array
    {
        $out = [];
        foreach ($all as $id => $person) {
            foreach ($person['sheets'] as $slug => $sheet) {
                $day = $sheet['days'][$date] ?? null;
                if (! $day) {
                    continue;
                }
                $out[$id] ??= ['sheets' => [], 'records' => 0, 'defects' => 0];
                $out[$id]['sheets'][$slug] = ['items' => $day['items'], 'days' => [$date => $day]];
                if ($slug !== 'pgp') {
                    $out[$id]['records'] += $day['operations'];
                    $out[$id]['defects'] += $day['defects'] ?? 0;
                }
            }
        }

        return $out;
    }

    /** @return list<array{employee_id:int, code:string, negative:bool, level:int, value:float}> */
    private function awardsFor(string $period, Carbon $start, array $all, array &$previous): array
    {
        if ($period === 'day') {
            return $this->dayAwards(self::production($all, $start->toDateString()), $start);
        }

        $tally = $this->tally->build($start, self::endOf($period, $start), useDaily: true);
        if (! $tally) {
            return [];
        }
        $before = self::previous($period, $start);
        $prev = $previous[$before->toDateString()] ?? $this->tally->build($before, $start->copy()->subDay(), useDaily: true);
        $previous = [$start->toDateString() => $tally];
        $out = $this->placesFor($period, $tally, $period === 'month' ? $prev : []);

        if ($period === 'week') {
            foreach ($this->normDays($tally) as $id => $days) {
                if (count($days) >= config('achievements.norm_week_days') && min(array_column($days, 'ratio')) >= 1 - self::EPS) {
                    $out[] = self::award($id, 'norm_week', 1, count($days));
                }
            }
            array_push($out, ...$this->weekPersonal($tally, $start, $prev));
        }

        return $out;
    }

    /** «Камбэк», «Понедельник — день лёгкий», «Пятничный рывок». */
    private function weekPersonal(array $tally, Carbon $start, array $before): array
    {
        $best = ['monday' => $start->toDateString(), 'friday' => $start->copy()->addDays(4)->toDateString()];
        $min = config('achievements.min_days.week');
        $out = [];
        foreach ($tally as $id => $p) {
            $modules = [];   // ПГП не в счёт: там брак находят, а не делают
            foreach ($p['sheets'] as $slug => $s) {
                if ($slug !== 'pgp') {
                    $modules += $s['days'];
                }
            }
            if (count($modules) >= $min && $p['records'] && ! $p['defects'] && ($before[$id]['defects'] ?? 0)) {
                $out[] = self::award($id, 'comeback', 1, count($modules));
            }

            $days = self::itemsByDay($p);
            if (count($days) < $min) {
                continue;
            }
            foreach ($best as $code => $day) {
                $others = array_diff_key($days, [$day => 0]);
                if (isset($days[$day]) && $days[$day] > max($others) + self::EPS) {
                    $out[] = self::award($id, $code, 1, $days[$day]);
                }
            }
        }

        return $out;
    }

    /** @return array<string, float> день => изделия на всех вкладках */
    private static function itemsByDay(array $p): array
    {
        $out = [];
        foreach ($p['sheets'] as $s) {
            foreach ($s['days'] as $day => $d) {
                $out[$day] = ($out[$day] ?? 0.0) + $d['items'];
            }
        }
        ksort($out);

        return $out;
    }

    private function dayAwards(array $tally, Carbon $date): array
    {
        $out = [];
        foreach ($this->normDays($tally) as $id => $days) {
            $ratio = max(array_column($days, 'ratio'));
            if ($ratio >= 1 - self::EPS) {
                $out[] = self::award($id, 'norm_day', (int) floor($ratio + self::EPS), $ratio);
            }
            if (abs($ratio - 1) < self::EPS && min(array_column($days, 'full'))) {
                $out[] = self::award($id, 'norm_exact', 1, 1);
            }
        }
        foreach ($tally as $id => $p) {
            // ПГП не в счёт: там брак находят, а не делают
            $items = array_sum(array_column(array_diff_key($p['sheets'], ['pgp' => true]), 'items'));
            if ($p['records'] && ! $p['defects'] && $items >= config('achievements.min_clean_items') - self::EPS) {
                $out[] = self::award($id, 'clean_day', 1, $items);
                if ($date->isFriday() && $date->day === 13) {
                    $out[] = self::award($id, 'friday13', 1, $items);
                }
            }

            if (count($p['sheets']) >= config('achievements.multi_sheets')) {
                $out[] = self::award($id, 'multi_day', 1, count($p['sheets']));
            }
            $total = array_sum(self::itemsByDay($p));
            foreach (config('achievements.nice_numbers') as $n) {
                if (abs($total - $n) < self::EPS) {
                    $out[] = self::award($id, 'nice_number', 1, $n);
                }
            }
            if ($made = $this->records[$id][$date->toDateString()] ?? null) {
                $out[] = self::award($id, 'best_day', 1, $made);
            }
        }

        return $out;
    }

    /**
     * Выполнение нормы по дням. Работал на нескольких вкладках — доли складываются (полнормы + полнормы = норма).
     * full — у всех вкладок дня норма задана: только такие дни годятся для «меньше нормы».
     *
     * @return array<int, array<string, array{ratio: float, full: bool}>>
     */
    private function normDays(array $tally): array
    {
        $norms = AchievementNorm::map();
        $out = [];
        if (! $norms) {
            return $out;
        }
        foreach ($tally as $id => $p) {
            foreach ($p['sheets'] as $slug => $s) {
                foreach ($s['days'] as $day => $d) {
                    $out[$id][$day] ??= ['ratio' => 0.0, 'full' => true];
                    if (isset($norms[$slug])) {
                        $out[$id][$day]['ratio'] += $d['units'] / $norms[$slug];
                    } else {
                        $out[$id][$day]['full'] = false;
                    }
                }
            }
        }

        return $out;
    }

    /** Места 1–3 в плюс и в минус по всем номинациям периода. */
    private function placesFor(string $period, array $tally, array $prev = []): array
    {
        $out = [];
        foreach ($this->scores($period, $tally, $prev) as $code => $score) {
            $winners = [];
            if (count($score['up']) >= config('achievements.min_people_up')) {
                foreach (self::rank($score['up'], $score['asc'] ?? false) as $id => $place) {
                    if ($place > 3) {
                        continue;
                    }
                    $winners[$id] = true;
                    $out[] = self::award($id, $code, $place, $score['up'][$id][0]);
                }
            }

            $down = $score['down'] ?? [];
            if (count($down) < config('achievements.min_people_down')) {
                continue;
            }
            $places = self::rank($down, ! ($score['asc'] ?? false));
            $same = array_count_values($places);
            foreach ($places as $id => $place) {
                // Одинаковый результат у многих — это не «хуже всех»
                if ($place > 3 || $same[$place] > 3 || isset($winners[$id]) || ! ($score['bad'] ?? fn () => true)($down[$id][0])) {
                    continue;
                }
                $out[] = self::award($id, $code, $place, $down[$id][0], true);
            }
        }

        return $out;
    }

    /**
     * Результаты участников: номинация => [up => [id => [значение, вторичный признак]], down => …, asc — меньше лучше].
     * В плюс — по количеству, в минус — по среднему за отработанный день, чтобы не наказывать за отпуск.
     */
    private function scores(string $period, array $tally, array $prev = [], ?array $normDays = null): array
    {
        $minDays = config("achievements.min_days.$period");
        $out = [];

        foreach ($tally as $id => $p) {
            foreach ($p['sheets'] as $slug => $s) {
                if ($s['items'] > self::EPS) {
                    $out["made:$slug"]['up'][$id] = [$s['items'], 0];
                }
                if ($period === 'all') {
                    $best = max(array_column($s['days'], 'items'));
                    if ($best > self::EPS) {
                        $out["record:$slug"]['up'][$id] = [$best, 0];
                    }
                }
                if ($minDays && count($s['days']) >= $minDays) {
                    $out["made:$slug"]['down'][$id] = [$s['items'] / count($s['days']), 0];
                }
            }

            foreach (['partners', 'notes'] as $field) {
                if ($p[$field]) {
                    $out[$field === 'notes' ? 'writer' : $field]['up'][$id] = [count($p[$field]), 0];
                }
            }
            foreach (['recheck' => 'recheck', 'eye' => 'found', 'doctor' => 'repaired'] as $code => $field) {
                if ($p[$field] > self::EPS) {
                    $out[$code]['up'][$id] = [$p[$field], 0];
                }
            }
            $pgpDays = count($p['sheets']['pgp']['days'] ?? []);
            if ($minDays && $pgpDays >= $minDays) {
                $out['recheck']['down'][$id] = [$p['recheck'] / $pgpDays, 0];
            }

            if (! $minDays) {
                continue;
            }
            $worked = $p['repair_days'];
            foreach ($p['sheets'] as $s) {
                $worked += $s['days'];
            }
            $out['attendance']['up'][$id] = $out['attendance']['down'][$id] = [count($worked), 0];

            $days = [];
            foreach ($p['sheets'] as $slug => $s) {
                if ($slug !== 'pgp') {
                    $days += $s['days'];
                }
            }
            if ($p['records'] && count($days) >= $minDays) {
                $rate = 100 * $p['defects'] / $p['records'];
                $out['quality']['up'][$id] = [$rate, -$p['records']];        // поровну — выше тот, кто сделал больше
                $out['quality']['down'][$id] = [$rate, $p['defects']];
            }
            if ($period === 'month' && $p['first'] >= config('achievements.min_first_checks') - self::EPS && $p['passed'] > 0) {
                $out['first_time']['up'][$id] = [100 * $p['passed'] / $p['first'], $p['first']];
            }
            if ($prev && ($g = $this->growth($p, $prev[$id] ?? null)) > self::EPS) {
                $out['growth']['up'][$id] = [$g, 0];
            }
        }
        if (isset($out['quality'])) {
            $out['quality']['asc'] = true;
            $out['quality']['bad'] = fn ($v) => $v > 0;
        }

        if ($minDays) {
            foreach ($normDays ?? $this->normDays($tally) as $id => $days) {
                $full = array_column(array_filter($days, fn ($d) => $d['full']), 'ratio');
                if (count($full) < $minDays) {
                    continue;
                }
                $avg = array_sum($full) / count($full);
                if ($avg >= 1 - self::EPS) {
                    $out['norm']['up'][$id] = [$avg, 0];
                }
                $out['norm']['down'][$id] = [$avg, 0];
                $out['kpd']['up'][$id] = $out['kpd']['down'][$id] = [self::kpdOf($full, $tally[$id]), 0];
            }
            if (isset($out['norm'])) {
                $out['norm']['bad'] = fn ($v) => $v < 1 - self::EPS;
            }
        }

        foreach ($out as $code => $score) {
            $periods = config("achievements.nominations.$code.periods");
            if ($periods && ! in_array($period, $periods, true)) {
                unset($out[$code]);
            } else {
                $out[$code]['up'] ??= [];
            }
        }

        return $out;
    }

    /**
     * КПД, %: среднее выполнение нормы за день. Брак не влияет: исполнители проверяют изделия
     * и выявляют брак, а не делают его (решение пользователя 2026-12-09; раньше умножалось на долю без брака).
     * Норма считается по всей работе, вместе с забракованным.
     */
    private static function kpdOf(array $ratios, array $p): float
    {
        return 100 * array_sum($ratios) / count($ratios);
    }

    /** Свой КПД за текущую неделю или месяц; null — нет норм или дней, где норма задана для всей работы. */
    public function kpd(int $employeeId, string $period): ?float
    {
        return $this->liveSnapshot($period)['kpd'][$employeeId] ?? null;
    }

    /** Рост выработки за день к прошлому месяцу, % — по вкладкам, где человек работал оба месяца. */
    private function growth(array $now, ?array $was): float
    {
        $sum = 0.0;
        $weight = 0;
        foreach ($now['sheets'] as $slug => $s) {
            $old = $was['sheets'][$slug] ?? null;
            $n = count($s['days']);
            $m = count($old['days'] ?? []);
            $min = config('achievements.min_days.month');
            if ($n < $min || $m < $min || $old['items'] <= self::EPS) {
                continue;
            }
            $sum += $s['items'] * $m / $old['items'];
            $weight += $n;
        }

        return $weight ? 100 * ($sum / $weight - 1) : 0.0;
    }

    /** Места: при равенстве — общее, следующее пропускается (1, 1, 3). @return array<int, int> id => место */
    private static function rank(array $scores, bool $asc): array
    {
        $cmp = function (array $a, array $b) use ($asc) {
            if (abs($a[0] - $b[0]) > self::EPS) {
                return $asc ? $a[0] <=> $b[0] : $b[0] <=> $a[0];
            }

            return abs($a[1] - $b[1]) <= self::EPS ? 0 : ($asc ? $a[1] <=> $b[1] : $b[1] <=> $a[1]);
        };
        uasort($scores, $cmp);

        $out = [];
        $i = 0;
        $place = 0;
        $before = null;
        foreach ($scores as $id => $s) {
            $i++;
            if ($before === null || $cmp($before, $s) !== 0) {
                $place = $i;
            }
            $out[$id] = $place;
            $before = $s;
        }

        return $out;
    }

    private static function award(int $id, string $code, int $level, float $value, bool $negative = false): array
    {
        return ['employee_id' => $id, 'code' => $code, 'negative' => $negative, 'level' => $level, 'value' => round($value, 2)];
    }

    // ------------------------------------------------------------------ запись

    private function syncPeriod(string $period, Carbon $start, array $awards, bool $seen, bool $rebuild): void
    {
        $old = Achievement::query()->where('period', $period)
            ->where('period_start', '>=', $start->toDateString())
            ->where('period_start', '<', $start->copy()->addDay()->toDateString())
            ->get(['id', 'employee_id', 'code', 'negative', 'level', 'value', 'seen_at'])
            ->keyBy(fn ($a) => self::rowKey($a->getAttributes()));
        $public = $insert = [];
        $visibilityLoaded = false;
        $now = now();
        foreach ($awards as $a) {
            $row = $old->pull(self::rowKey($a));
            if ($period === 'day' && ! $visibilityLoaded && (! $row || $row->level !== $a['level'])) {
                // Общая галочка счётчика нужна только при добавлении или смене уровня.
                foreach (DB::table('achievements')->where('period', 'day')->where('is_public', true)
                    ->distinct()->get(['employee_id', 'code', 'level']) as $counter) {
                    $public[$counter->employee_id][$counter->code][$counter->level] = true;
                }
                $visibilityLoaded = true;
            }
            $visible = isset($public[$a['employee_id']][$a['code']][$a['level']]);
            if (! $row) {
                $insert[] = $a + ['period' => $period, 'period_start' => $start->toDateString(),
                    'is_public' => $visible, 'seen_at' => $seen ? $now : null, 'created_at' => $now, 'updated_at' => $now];

                continue;
            }
            if ($row->level !== $a['level']) {
                $row->fill(['level' => $a['level'], 'seen_at' => $seen ? $now : null, 'is_public' => $visible]);
            }
            if ($rebuild && ! $row->seen_at) {
                $row->seen_at = $now;
            }
            if ($row->isDirty() || $row->value !== $a['value']) {
                $row->fill(['value' => $a['value']])->save();
            }
        }
        foreach (array_chunk($insert, 80) as $batch) {
            DB::table('achievements')->insert($batch);
        }
        if ($old->isNotEmpty()) {
            Achievement::whereKey($old->modelKeys())->delete();
        }
    }

    /** Переходящие места «за всё время»: ушло — закрываем датой, пришло — новая строка. */
    private function syncHolders(array $awards, Carbon $today): void
    {
        DB::transaction(function () use ($awards, $today) {
            $old = Achievement::query()->where('period', 'all')->whereNull('ended_on')->get()
                ->keyBy(fn ($a) => self::rowKey($a->toArray()));

            foreach ($awards as $a) {
                $row = $old->pull(self::rowKey($a));
                if ($row && $row->level === $a['level']) {
                    $row->fill(['value' => $a['value']])->save();

                    continue;
                }
                if ($row && ! $row->period_start->isSameDay($today)) {
                    $this->endHolder($row, $today);
                }
                // Сегодня уже получал эту награду (другое место или терял её) — та же строка
                Achievement::updateOrCreate(
                    ['employee_id' => $a['employee_id'], 'code' => $a['code'], 'negative' => false, 'period' => 'all', 'period_start' => $today->toDateString()],
                    ['level' => $a['level'], 'value' => $a['value'], 'ended_on' => null, 'is_public' => false, 'seen_at' => null]);
            }
            foreach ($old as $row) {
                $this->endHolder($row, $today);
            }
        });
    }

    private function endHolder(Achievement $row, Carbon $today): void
    {
        // seen_at сбрасываем: владелец увидит, что награда перешла
        $row->fill(['ended_on' => $today->toDateString(), 'is_public' => false, 'seen_at' => null])->save();
    }

    /** Личные рубежи: выдаются один раз и не отбираются. Сразу несколько — только высший. */
    private function grantMilestones(array $tally, Carbon $today, bool $recalculate): void
    {
        $have = [];
        $pending = [];
        $totals = [];
        foreach (Achievement::query()->where('period', 'once')->get(['id', 'employee_id', 'code', 'value']) as $a) {
            $have[$a->employee_id][$a->code] = $a->id;
            if (str_starts_with($a->code, 'total:')) {
                $totals[$a->id] = $a->value;
            }
            if ($recalculate && in_array(explode(':', $a->code, 2)[0], ['total', 'streak', 'same_days', 'first_board', 'all_sheets'], true)) {
                $pending[$a->id] = true;
            }
        }

        $give = function (int $id, string $code, int $level, float $value) use (&$have, &$pending, $totals, $today) {
            if (isset($have[$id][$code])) {
                $awardId = $have[$id][$code];
                if (isset($pending[$awardId]) || (isset($totals[$awardId]) && $totals[$awardId] !== round($value, 2))) {
                    Achievement::whereKey($awardId)->update(['value' => $value]);
                    unset($pending[$awardId]);
                }

                return;
            }
            $have[$id][$code] = Achievement::create(self::award($id, $code, $level, $value) + ['period' => 'once', 'period_start' => $today->toDateString()])->id;
        };
        foreach ($tally as $id => $p) {
            foreach (['total' => array_sum(array_column($p['sheets'], 'items')), 'streak' => $p['streak']] as $kind => $value) {
                $steps = array_filter(config("achievements.{$kind}_steps"), fn ($s) => $value >= $s - self::EPS);
                $step = max([0, ...$steps]);
                if ($recalculate) {
                    foreach ($steps as $previous) {
                        if ($previous < $step && isset($have[$id]["$kind:$previous"])) {
                            $give($id, "$kind:$previous", $previous, $previous);
                        }
                    }
                }
                if ($step) {
                    $give($id, "$kind:$step", $step, $value);
                }
            }
            if ($p['delivered'] > 0) {
                $give($id, 'first_board', 1, 1);
            }

            $mates = $p['partners'] ? max($p['partners']) : 0;
            if ($mates >= config('achievements.pair_records')) {
                $give($id, 'pair', 1, $mates);
            }
            foreach (self::sections() as $slugs) {
                $done = array_filter($slugs, fn ($slug) => ($p['sheets'][$slug]['items'] ?? 0) > self::EPS);
                if (count($slugs) >= config('achievements.multi_sheets') && count($done) === count($slugs)) {
                    $give($id, 'all_sheets', 1, count($slugs));
                }
            }

            // Одинаковая выработка подряд; сегодняшний день ещё не закончен
            $run = 0;
            $was = null;
            foreach (self::itemsByDay($p) as $day => $items) {
                if ($day >= $today->toDateString()) {
                    break;
                }
                $run = $items < config('achievements.min_clean_items') - self::EPS ? 0 : ($run && abs($items - $was) < self::EPS ? $run + 1 : 1);
                $was = $items;
                if ($run >= config('achievements.same_days')) {
                    $give($id, 'same_days', 1, $items);
                }
            }
        }

        if ($pending) {
            Achievement::whereKey(array_keys($pending))->delete();
        }

        foreach ($this->normDays($tally) as $id => $days) {
            ksort($days);
            $run = $longest = 0;
            foreach ($days as $d) {
                if ($d['ratio'] >= 1 - self::EPS) {
                    $longest = max($longest, ++$run);
                } elseif ($d['full']) {
                    $run = 0;
                }   // норма задана не для всей работы дня — день не в счёт
            }
            if ($longest >= config('achievements.norm_run_days')) {
                $give($id, 'norm_run', 1, $longest);
            }
        }
    }

    /** @return array<string, list<string>> участок => его вкладки */
    private static function sections(): array
    {
        $out = [];
        foreach (AchievementTally::sheets() as $slug => $cfg) {
            $out[$cfg['section']][] = $slug;
        }

        return $out;
    }

    private static function rowKey(array $a): string
    {
        return $a['employee_id'].'|'.$a['code'].'|'.(int) $a['negative'];
    }

    // ------------------------------------------------------------------ для страницы сотрудника

    /**
     * Где сотрудник сейчас — только он сам, без чужих имён: место и сколько не хватает до следующего.
     *
     * @return list<array{code:string, title:string, hint:string, art:string, place:int, value:string, gap:?string}>
     */
    public function standing(int $employeeId, string $period): array
    {
        return $this->formatStanding($employeeId, $this->liveSnapshot($period)['ranks']);
    }

    /** При открытии страницы берём только готовые результаты, без ожидания блокировок расчёта. */
    public function dashboard(int $employeeId, bool $cachedOnly): ?array
    {
        $date = today();
        if ($cachedOnly) {
            $weekKey = self::liveKey('week', $date);
            $monthKey = self::liveKey('month', $date);
            $snapshots = Cache::many([$weekKey, $monthKey]);
            if (! isset($snapshots[$weekKey], $snapshots[$monthKey])) {
                return null;
            }
            $week = $snapshots[$weekKey];
            $month = $snapshots[$monthKey];
        } else {
            $week = $this->liveSnapshot('week');
            $month = $this->liveSnapshot('month');
        }

        return [
            'week' => $this->formatStanding($employeeId, $week['ranks']),
            'month' => $this->formatStanding($employeeId, $month['ranks']),
            'normToday' => $week['today'][$employeeId] ?? null,
            'kpdWeek' => $week['kpd'][$employeeId] ?? null,
            'kpdMonth' => $month['kpd'][$employeeId] ?? null,
            'hasNorms' => AchievementNorm::map() !== [],
        ];
    }

    private function formatStanding(int $employeeId, array $ranks): array
    {
        $out = [];
        foreach ($ranks as $code => $rows) {
            if (! isset($rows[$employeeId])) {
                continue;
            }
            [$place, $value] = $rows[$employeeId];
            $above = array_filter($rows, fn ($r) => $r[0] < $place && ($place <= 3 || $r[0] <= 3));
            $target = $above ? max(array_column($above, 0)) : null;
            $gap = null;
            if ($target) {
                $diff = abs(array_values(array_filter($above, fn ($r) => $r[0] === $target))[0][1] - $value);
                $gap = 'до '.[1 => 'золота', 2 => 'серебра', 3 => 'бронзы'][$target].' '
                    .($diff > 0 ? self::gapLabel($code, $diff) : '— поровну, решит количество');
            }
            $out[] = ['code' => $code, 'title' => self::title($code), 'hint' => self::explain($code), 'art' => self::art($code), 'place' => $place,
                'value' => self::valueLabel($code, false, $value), 'gap' => $gap];
        }
        usort($out, fn ($a, $b) => $a['place'] <=> $b['place'] ?: strcmp($a['title'], $b['title']));

        return $out;
    }

    /** @return array{ranks: array, kpd: array<int, float>, today: array<int, float>} */
    private function liveSnapshot(string $period): array
    {
        $date = now()->startOfDay();
        $key = self::liveKey($period, $date);

        return StatsCache::remember($key, 300, function () use ($period, $date) {
            $start = self::startOf($period, $date);
            $tally = $this->tally->live($start, $date);
            $prev = [];
            if ($period === 'month' && $date->day >= config('achievements.min_days.month')) {
                $prev = $this->tally->live(self::previous('month', $start), $start->copy()->subDay());
            }
            $normDays = $this->normDays($tally);
            $kpd = $today = $ranks = [];
            foreach ($normDays as $id => $days) {
                $full = array_column(array_filter($days, fn ($d) => $d['full']), 'ratio');
                if ($full) {
                    $kpd[$id] = round(self::kpdOf($full, $tally[$id]), 1);
                }
                $ratio = $days[$date->toDateString()]['ratio'] ?? null;
                if ($ratio > 0) {
                    $today[$id] = $ratio;
                }
            }
            foreach ($this->scores($period, $tally, $prev, $normDays) as $code => $score) {
                foreach (self::rank($score['up'], $score['asc'] ?? false) as $id => $place) {
                    $ranks[$code][$id] = [$place, round($score['up'][$id][0], 2)];
                }
            }

            return compact('ranks', 'kpd', 'today');
        });
    }

    private static function liveKey(string $period, Carbon $date): string
    {
        return 'achievements.'.self::CALCULATION_VERSION.".$period.".$date->toDateString().'.'.Pulse::version('stats');
    }

    /** После переоценки импорта обновляем и вкладки, после изменения норм — только итоги. */
    public static function forgetLive(bool $includingSheets = false): void
    {
        if ($includingSheets) {
            foreach (AchievementTally::sheets() as $cfg) {
                AchievementTally::invalidateSheet($cfg['model']);
            }
        }
        foreach (['week', 'month'] as $period) {
            Cache::forget(self::liveKey($period, now()));
        }
    }

    private static function gapLabel(string $code, float $diff): string
    {
        return ltrim(self::valueLabel($code, false, $diff), '+');
    }

    /** Выполнение нормы сегодня: 0.8 = 80 %. null — норм нет или сегодня не работал. */
    public function normToday(int $employeeId): ?float
    {
        return $this->liveSnapshot('week')['today'][$employeeId] ?? null;
    }

    // ------------------------------------------------------------------ периоды

    private static function startOf(string $period, Carbon $d): Carbon
    {
        return match ($period) {
            'week' => $d->copy()->startOfWeek(Carbon::MONDAY),
            'month' => $d->copy()->startOfMonth(),
            default => $d->copy()->startOfDay(),
        };
    }

    private static function endOf(string $period, Carbon $start): Carbon
    {
        return self::next($period, $start)->subDay();
    }

    private static function next(string $period, Carbon $start): Carbon
    {
        return match ($period) {
            'week' => $start->copy()->addDays(7),
            'month' => $start->copy()->startOfMonth()->addMonth(),
            default => $start->copy()->addDay(),
        };
    }

    private static function previous(string $period, Carbon $start): Carbon
    {
        return match ($period) {
            'week' => $start->copy()->subDays(7),
            'month' => $start->copy()->startOfMonth()->subMonth(),
            default => $start->copy()->subDay(),
        };
    }
}
