<?php

namespace App\Exports;

use App\Exports\Support\TableSheet;
use App\Exports\Support\Workbook;
use App\Models\DefectBoard;
use App\Services\FaultCodeDescriptions;
use App\Services\FaultCodes;
use Carbon\Carbon;

/**
 * Журнал брака за период: «Сводка» (те же цифры, что на странице) и по листу на каждую графу —
 * борта, попавшие в неё за период (в ремонт — по дате брака, на испытание — по дате поступления, списанные — по дате списания).
 */
class DefectBoardsExport extends Workbook
{
    public function __construct(Carbon $from, Carbon $to, array $stats)
    {
        $range = [$from->copy()->startOfDay(), $to->copy()->endOfDay()];
        $period = $from->format('d.m.Y') . ' — ' . $to->format('d.m.Y');
        $info = [['Период', $period], Workbook::stamp()];
        $int = ['type' => 'int'];

        $summary = [];
        foreach (DefectBoard::STATUSES as $key => $s) {
            $summary[] = [$s['label'], $stats['period'][$key], $stats['now'][$key]];
        }

        $sheets = [TableSheet::make('Сводка', 'Журнал брака', $info, [[
            'columns' => [['title' => 'Графа', 'width' => 34], ['title' => 'За период'] + $int, ['title' => 'Сейчас в графе'] + $int],
            'rows'    => $summary,
        ]])];

        $lists = [
            'repair'   => ['Поступили в ремонт', fn ($q) => $q->whereBetween('defect_at', $range)->orderBy('defect_at')],
            'retest'   => ['Повторно на испытание', fn ($q) => $q->whereBetween('retest_at', $range)->orderBy('retest_at')],
            'scrapped' => ['Списаны', fn ($q) => $q->where('status', 'scrapped')->whereBetween('scrapped_at', $range)->orderBy('scrapped_at')],
        ];
        $descs = app(FaultCodeDescriptions::class);

        foreach ($lists as [$title, $scope]) {
            $rows = $scope(DefectBoard::query()->with('scrapper:id,name'))->orderBy('id')->get()->map(function (DefectBoard $b) use ($descs) {
                $codes = FaultCodes::split($b->fault_code);
                $decoded = implode("\n", array_filter(array_map(fn ($c) => ($d = $descs->describe($c)) ? "{$c} — {$d}" : null, $codes)));

                return [
                    $b->board_number, $b->board_type, $b->fuselage_number, $b->fault_code, $decoded ?: null, $b->defect_reason,
                    $b->statusLabel(), $b->defect_at, $b->retest_at, $b->scrapped_at, $b->scrapper?->name, $b->scrap_reason,
                ];
            })->all();

            $sheets[] = TableSheet::make($title, $title, $info, [[
                'columns' => [
                    ['title' => 'Борт'], ['title' => 'Тип'], ['title' => 'Фюзеляж'],
                    ['title' => 'Код неисправности'], ['title' => 'Расшифровка кода', 'width' => 50, 'wrap' => true],
                    ['title' => 'Причина брака', 'width' => 40, 'wrap' => true], ['title' => 'Сейчас'],
                    ['title' => 'Брак', 'type' => 'datetime'], ['title' => 'На испытании', 'type' => 'datetime'],
                    ['title' => 'Списан', 'type' => 'datetime'], ['title' => 'Кто списал'], ['title' => 'Причина списания', 'width' => 30, 'wrap' => true],
                ],
                'rows'  => $rows,
                'empty' => 'За период бортов нет',
            ]]);
        }

        parent::__construct($sheets);
    }
}
