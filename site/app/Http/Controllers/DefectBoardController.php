<?php

namespace App\Http\Controllers;

use App\Models\DefectBoard;
use App\Services\DefectBoards;
use Carbon\Carbon;
use Illuminate\Http\Request;

/** Журнал бракованных бортов и его статистика — для мастера, админа и технолога. */
class DefectBoardController extends Controller
{
    public function index(Request $r, DefectBoards $boards)
    {
        $r->validate([
            'status' => ['nullable', 'in:' . implode(',', array_keys(DefectBoard::STATUSES))],
            'from'   => ['nullable', 'date'], 'to' => ['nullable', 'date'],
            'q'      => ['nullable', 'string', 'max:100'],
        ]);
        $status = $r->input('status', 'repair');
        $since = $boards->since()->startOfDay();
        [$from, $to] = $this->period($r, $since);

        $q = trim((string) $r->input('q'));
        $rows = DefectBoard::query()->with(['research:id,repair_status', 'scrapper:id,name'])
            ->where('status', $status)
            ->when($q !== '', fn ($w) => $w->where(fn ($x) => $x->where('board_number', 'like', "%{$q}%")
                ->orWhere('fuselage_number', 'like', "%{$q}%")->orWhere('fault_code', 'like', "%{$q}%")))
            ->orderByDesc(match ($status) { 'retest' => 'retest_at', 'scrapped' => 'scrapped_at', default => 'defect_at' })
            ->orderByDesc('id')
            ->paginate(50)->withQueryString();

        return view('defect-boards.index', [
            'rows'   => $rows,
            'status' => $status,
            'stats'  => $boards->stats($from, $to),
            'from'   => $from,
            'to'     => $to,
            'since'  => $since,
            'q'      => $q,
        ]);
    }

    /** Выгрузка в Excel за период: сводка и по листу на каждую графу. */
    public function export(Request $r, DefectBoards $boards)
    {
        $r->validate(['from' => ['nullable', 'date'], 'to' => ['nullable', 'date']]);
        [$from, $to] = $this->period($r, $boards->since()->startOfDay());

        return \Maatwebsite\Excel\Facades\Excel::download(
            new \App\Exports\DefectBoardsExport($from, $to, $boards->stats($from, $to)),
            'uti-defect-boards-' . $from->format('Ymd') . '-' . $to->format('Ymd') . '.xlsx',
        );
    }

    /** Период из запроса: по умолчанию 30 дней; раньше начала учёта данных нет. @return array{0: Carbon, 1: Carbon} */
    private function period(Request $r, Carbon $since): array
    {
        $to = $r->filled('to') ? Carbon::parse($r->input('to')) : now();
        $from = $r->filled('from') ? Carbon::parse($r->input('from')) : $to->copy()->subDays(29);
        if ($from->gt($to)) [$from, $to] = [$to, $from];
        if ($from->lt($since)) $from = $since->copy();

        return [$from, $to];
    }

    public function scrap(Request $r, DefectBoard $defectBoard, DefectBoards $boards)
    {
        $data = $r->validate(['scrap_reason' => ['nullable', 'string', 'max:500']]);
        abort_if($defectBoard->status === 'scrapped', 422, 'Борт уже списан');
        $boards->scrap($defectBoard, $r->user(), trim((string) ($data['scrap_reason'] ?? '')) ?: null);

        return back()->with('ok', "Борт {$defectBoard->board_number} списан");
    }

    public function restore(DefectBoard $defectBoard, DefectBoards $boards)
    {
        abort_unless($defectBoard->status === 'scrapped', 422, 'Борт не списан');
        $boards->restore($defectBoard);

        return back()->with('ok', "Списание борта {$defectBoard->board_number} отменено");
    }
}
