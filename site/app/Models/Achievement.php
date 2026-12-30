<?php

namespace App\Models;

use App\Services\Achievements;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Model;

/** Достижение сотрудника. Чужие видны, только если владелец поставил галочку (scopeShown). */
class Achievement extends Model
{
    protected $fillable = [
        'employee_id', 'code', 'negative', 'period', 'period_start', 'level', 'value', 'ended_on', 'is_public', 'seen_at',
    ];

    protected $casts = [
        'negative'     => 'boolean',
        'period_start' => 'date:Y-m-d',
        'level'        => 'integer',
        'value'        => 'float',
        'ended_on'     => 'date:Y-m-d',
        'is_public'    => 'boolean',
        'seen_at'      => 'datetime',
    ];

    public function employee()
    {
        return $this->belongsTo(Employee::class);
    }

    /** Выставлено напоказ; ушедшая переходящая награда с витрины пропадает. */
    public function scopeShown(Builder $q): Builder
    {
        return $q->where('is_public', true)->whereNull('ended_on');
    }

    public function title(): string
    {
        return Achievements::title($this->code, $this->negative);
    }

    /** «Золото», «Ржавая гайка», «×2». */
    public function levelLabel(): string
    {
        return match (true) {
            $this->code === 'norm_day'                => '×' . $this->level,
            $this->period === 'once', Achievements::isPlain($this->code) => '',
            $this->negative                           => config('achievements.places_down')[$this->level] ?? '',
            default                                   => config('achievements.places')[$this->level] ?? '',
        };
    }

    /** Вид значка: gold | silver | bronze | nut1..3 | mult | star. */
    public function look(): string
    {
        return match (true) {
            $this->code === 'norm_day'                => 'mult',
            $this->period === 'once', Achievements::isPlain($this->code) => 'star',
            $this->negative                           => 'nut' . $this->level,
            default                                   => [1 => 'gold', 2 => 'silver', 3 => 'bronze'][$this->level] ?? 'bronze',
        };
    }

    public function art(): string
    {
        return Achievements::art($this->code, (bool) $this->negative);
    }

    /** Расшифровка во всплывающей подсказке: за что, как считается, какое место. */
    public function explain(): string
    {
        $place = match (true) {
            $this->code === 'norm_day' => "×{$this->level} — сделано норм за день: {$this->level}.",
            in_array($this->period, ['once', 'day'], true) || Achievements::isPlain($this->code) => '',
            $this->negative            => "{$this->levelLabel()} — {$this->level}-е место с конца.",
            default                    => "{$this->levelLabel()} — {$this->level}-е место.",
        };
        $kind = match (true) {
            $this->period === 'all' && $this->ended_on => 'Награда перешла к другому.',
            $this->period === 'all'    => 'Переходящая: держится, пока никто не обгонит.',
            $this->period === 'once'   => 'Остаётся навсегда.',
            default                    => '',
        };

        return implode(' ', array_filter([Achievements::explain($this->code, $this->negative), $place, $kind]));
    }

    public function periodLabel(): string
    {
        $s = $this->period_start;

        return match ($this->period) {
            'day'   => $s->format('d.m.Y'),
            'week'  => 'неделя ' . $s->format('d.m') . '–' . $s->copy()->addDays(6)->format('d.m.Y'),
            'month' => $s->translatedFormat('F Y'),
            'all'   => $this->ended_on
                ? 'держал ' . max(1, (int) $s->diffInDays($this->ended_on)) . ' дн., до ' . $this->ended_on->format('d.m.Y')
                : 'с ' . $s->format('d.m.Y'),
            default => 'получено ' . $s->format('d.m.Y'),
        };
    }

    public function valueLabel(): string
    {
        return Achievements::valueLabel($this->code, $this->negative, $this->value);
    }
}
