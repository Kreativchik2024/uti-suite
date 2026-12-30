<?php

declare(strict_types=1);

namespace App\Http\Controllers;

use App\Services\RepairOutcomes;
use App\Services\SectionContext;
use Illuminate\Contracts\View\View;
use Illuminate\Http\Request;
use Illuminate\Validation\Rule;

class RepairOutcomeController extends Controller
{
    public function __invoke(Request $request, SectionContext $sections, RepairOutcomes $outcomes): View
    {
        $sheets = $sections->sheets();
        abort_unless(isset($sheets['research'], $sheets['pgp']), 403);
        $data = $request->validate([
            'q' => ['nullable', 'string', 'max:120'],
            'status' => ['nullable', 'string', Rule::in(array_keys(RepairOutcomes::STATUSES))],
            'page' => ['nullable', 'integer', 'between:1,1000000'],
            'id' => ['nullable', 'integer', 'min:1'],
        ]);
        $q = trim($data['q'] ?? '');
        $status = $data['status'] ?? 'all';
        $journal = $outcomes->journal($q, $status, (int) ($data['page'] ?? 1), isset($data['id']) ? (int) $data['id'] : null);

        return view('records.repair-outcomes', $journal + compact('q', 'status') + ['statuses' => RepairOutcomes::STATUSES]);
    }
}
