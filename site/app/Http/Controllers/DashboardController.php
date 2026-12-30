<?php

namespace App\Http\Controllers;

use App\Models\News;
use App\Support\StatsCache;
use App\Services\SectionContext;
use App\Services\StatsService;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Cache;

class DashboardController extends Controller
{
    public function index(Request $request, StatsService $s, SectionContext $sections)
    {
        $section = $sections->current();

        // Новости текущего участка + общие
        $news = News::with(['author','images'])
            ->forSection($section)
            ->published()
            ->orderByDesc('is_pinned')
            ->orderByDesc('published_at')
            ->paginate(5);

        // Если это AJAX-запрос для подгрузки новостей (бесконечная лента) — отдаем только JSON
        if ($request->ajax() || $request->boolean('json')) {
            return response()->json([
                'html'     => view('news._items', compact('news'))->render(),
                'has_more' => $news->hasMorePages(),
            ]);
        }

        // Период для статистики на главной (по умолчанию 30 дней)
        $statsPeriod = (int) $request->input('stats_period', 30);
        if (! in_array($statsPeriod, [1, 7, 30])) $statsPeriod = 30;

        $from = now()->subDays($statsPeriod - 1)->startOfDay();

        // Сводка по 19 таблицам считается дорого — кешируем на минуту
        [$perSheet, $totals] = StatsCache::remember(
            'dash.stats.' . $sections->cacheKey() . '.' . \App\Support\Pulse::version('stats') . '.' . $statsPeriod . '.' . now()->toDateString(),
            60,
            function () use ($s, $from) {
                $perSheet = $s->forPeriod($from, null);
                return [$perSheet, $s->totals($perSheet)];
            }
        );

        $techQueue = $request->user()->isTechnologist() ? $this->techQueue() : null;

        return view('dashboard', compact('news', 'perSheet', 'totals', 'statsPeriod', 'section', 'techQueue'));
    }

    /**
     * Плитка «Очередь технолога» на главной: необработанные рекламации ПГП, акты на замену, приёмка ремонта.
     * Числа — из тех же источников и кешей, что счётчики в меню (PgpComplaints, App\Support\NavCounters).
     * @return list<array{label: string, count: int, url: string}>|null null — у участка нет ни ПГП, ни исследований
     */
    private function techQueue(): ?array
    {
        $rows = [];
        $complaints = app(\App\Services\PgpComplaints::class);
        if ($complaints->cfg()) {
            $rows[] = ['label' => 'Рекламации ПГП: не обработаны', 'count' => $complaints->openCount(),
                       'url' => route('records.index', ['pgp', 'tech' => 'open'])];
        }
        $defects = app(\App\Services\PgpDefectResearch::class);
        $acts = \App\Support\NavCounters::remember('acts-by-kind', fn () => $defects->actsNeeded() ? $defects->actsNeededCounts() : null);
        if (is_array($acts)) {
            $rows[] = ['label' => 'Замена: нужен акт', 'count' => (int) $acts['act'],
                       'url' => route('records.index', ['research', 'act' => 'needed', 'kind' => 'act'])];
            $rows[] = ['label' => 'Ремонт: ждёт приёмки', 'count' => (int) $acts['accept'],
                       'url' => route('records.index', ['research', 'act' => 'needed', 'kind' => 'accept'])];
        }

        return $rows ?: null;
    }
}
