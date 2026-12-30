<?php

namespace App\Http\Controllers;

use App\Exports\FaultCodesExport;
use App\Exports\Support\TableSheet;
use App\Exports\Support\Workbook;
use App\Models\AuditLog;
use App\Models\FaultCode;
use App\Models\FaultCodeGroup;
use App\Models\Section;
use App\Services\FaultCodeImport;
use App\Services\FaultCodes;
use App\Support\TableReader;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\RedirectResponse;
use Illuminate\Http\Request;
use Illuminate\Pagination\LengthAwarePaginator;
use Illuminate\Validation\Rule;
use Illuminate\Validation\ValidationException;
use Maatwebsite\Excel\Facades\Excel;

/**
 * Справочник кодов неисправностей (админ): список, добавление, правка, загрузка из Excel/CSV.
 * Коды выпадают в поле «Код неисправности» во всех вкладках учёта.
 */
class FaultCodeController extends Controller
{
    public function index(Request $r)
    {
        $q = trim((string) $r->query('q', ''));
        $group = $r->query('group');
        $tree = FaultCodeGroup::tree(true);
        $sel = ctype_digit((string) $group) ? $tree->get((int) $group) : null;
        $branch = $sel?->selfAndDescendantIds($tree) ?? [0];
        $codes = FaultCode::query()->with(['section:id,name', 'creator:id,name'])
            ->when($q !== '', fn ($w) => $w->where(fn ($x) => $x
                ->where('code', 'like', '%'.addcslashes($q, '%_\\').'%')
                ->orWhere('description', 'like', '%'.addcslashes($q, '%_\\').'%')))
            ->when($group === 'none', fn ($w) => $w->whereNull('group_id'))
            ->when(ctype_digit((string) $group), fn ($w) => $w->whereIn('group_id', $branch))
            ->when($r->boolean('review'), fn ($w) => $w->where('needs_review', true))
            ->get();
        FaultCodeGroup::attachTo($codes, $tree);
        // Сначала новые на проверке, дальше по дереву уровней, внутри — по номеру (C(3).3.2 раньше C(3).3.10)
        $codes = $codes->sort(fn ($a, $b) => [$b->needs_review, $a->group?->sortKey() ?? '~'] <=> [$a->needs_review, $b->group?->sortKey() ?? '~']
            ?: strnatcasecmp($a->code, $b->code))->values();
        $page = LengthAwarePaginator::resolveCurrentPage();
        $codes = (new LengthAwarePaginator($codes->forPage($page, 100)->values(), $codes->count(), 100, $page, ['path' => $r->url()]))
            ->withQueryString();

        return view('fault-codes.index', [
            'codes' => $codes,
            'q' => $q,
            'group' => $group,
            'review' => $r->boolean('review'),
            'groups' => $tree->sortBy(fn ($g) => $g->sortKey())->values(),
            'tree' => $tree,
            // Выбран уровень — в дереве только его ветка, раскрытая до него и внутри него
            'focus' => $sel
                ? ['root' => $sel->path()[0]->id, 'open' => array_merge(array_map(fn ($g) => $g->id, $sel->path()), $branch)]
                : null,
            // Дерево-лесенка: все коды по уровням, внутри уровня — по номеру
            'treeCodes' => FaultCode::query()->with('creator:id,name')
                ->when($group === 'none', fn ($w) => $w->whereNull('group_id'))
                ->when(ctype_digit((string) $group), fn ($w) => $w->whereIn('group_id', $branch))
                ->get(['id', 'code', 'description', 'hint', 'group_id', 'section_id', 'created_by', 'is_active', 'needs_review'])
                ->sort(fn ($a, $b) => strnatcasecmp($a->code, $b->code))->groupBy(fn ($c) => $c->group_id ?? 0),
            'sheets' => collect(config('sheets.map'))->map(fn ($c) => $c['title'])->all(),
            'sections' => Section::ordered()->get(['id', 'name']),
            'total' => FaultCode::count(),
            'toReview' => FaultCode::where('needs_review', true)->count(),
        ]);
    }

    public function store(Request $r)
    {
        if (trim((string) $r->input('code')) === '' && $r->filled('group_id')) {
            $grp = FaultCodeGroup::findOrFail((int) $r->input('group_id'));
            $r->merge(['code' => app(FaultCodes::class)->nextCode($grp)]);   // код подставляется сам
        }
        $data = $this->validated($r);
        $code = app(FaultCodeImport::class)->upsert($data['code'], $data['description'] ?? null, $data['section_id'] ?? null, $data['group_id'] ?? null, $data['hint']);
        AuditLog::write('fault_codes', 'created', "Код неисправности {$code->code}", ['subject_type' => 'fault_code', 'subject_id' => $code->id, 'section_id' => null]);

        return back()->with('ok', "Код {$code->code} сохранён");
    }

    public function update(Request $r, FaultCode $faultCode)
    {
        $data = $this->validated($r, $faultCode);
        $before = $faultCode->only(['code', 'description', 'is_active']);
        $faultCode->update($data + ['is_active' => $r->boolean('is_active'), 'needs_review' => false]);
        AuditLog::write('fault_codes', 'updated', "Код неисправности {$faultCode->code}", ['subject_type' => 'fault_code', 'subject_id' => $faultCode->id, 'section_id' => null,
            'changes' => collect($faultCode->only(['code', 'description', 'is_active']))->map(fn ($v, $k) => [$before[$k], $v])->filter(fn ($p) => $p[0] != $p[1])->all()]);

        return back()->with('ok', "Код {$faultCode->code} изменён");
    }

    public function destroy(FaultCode $faultCode)
    {
        AuditLog::write('fault_codes', 'deleted', "Код неисправности {$faultCode->code} — {$faultCode->description}", ['subject_type' => 'fault_code', 'subject_id' => $faultCode->id, 'section_id' => null]);
        $faultCode->delete();

        return back()->with('ok', 'Код удалён. В уже сохранённых записях он останется.');
    }

    public function next(FaultCodeGroup $group, FaultCodes $codes): JsonResponse
    {
        return response()->json(['code' => $codes->nextCode($group)])->header('Cache-Control', 'no-store');
    }

    public function move(Request $request, FaultCodes $codes): RedirectResponse
    {
        $data = $request->validate([
            'group_id' => ['present', 'nullable', 'integer', 'min:1'],
            'items' => ['required', 'array', 'min:1', 'max:100'],
            'items.*.id' => ['required', 'integer', 'distinct'],
            'items.*.from' => ['required', 'integer', 'min:0'],
            'items.*.code' => ['required', 'string', 'max:100'],
        ]);
        $count = $codes->moveCodes($data['items'], $data['group_id']);

        return redirect()->route('fault-codes.index')
            ->with('fault_highlight', array_column($data['items'], 'id'))
            ->with('ok', "Перенесено кодов: {$count}. Номера сохранены.");
    }

    /** Автоматически добавленный код проверен. */
    public function approve(FaultCode $faultCode)
    {
        $faultCode->update(['needs_review' => false]);

        return back()->with('ok', "Код {$faultCode->code} проверен");
    }

    /**
     * Объединить дубль с существующим кодом: во всех записях учёта код заменяется,
     * дубль удаляется (например, автоматически добавили неисправность, которая уже была).
     */
    public function merge(Request $r, FaultCode $faultCode, FaultCodes $codes): RedirectResponse
    {
        $data = $r->validate([
            'target' => ['required', 'string', 'max:100'],
            'target_id' => ['sometimes', 'integer'],
            'next_code' => ['sometimes', 'required', 'string', 'max:100'],
            'next_group' => ['required_with:next_code', 'integer', 'min:1'],
            'extra' => ['sometimes', 'array', 'max:49'],
            'extra.*' => ['integer', 'distinct'],
            'expected' => ['sometimes', 'array', 'max:50'],
            'expected.*' => ['string', 'max:100'],
        ]);
        $ids = [$faultCode->id, ...array_map('intval', array_values($data['extra'] ?? []))];
        $changed = $codes->mergeCodes($ids, $data['target'], $data['target_id'] ?? null, $data['expected'] ?? null,
            $data['next_code'] ?? null, $data['next_group'] ?? null);
        $result = $data['next_code'] ?? $data['target'];

        return redirect()->route('fault-codes.index')
            ->with('fault_highlight', isset($data['target_id']) ? [$data['target_id']] : [])
            ->with('ok', "Основной код: {$result}. Объединено дублей: ".count($ids).". Обновлено записей: {$changed}.");
    }

    /** Стереть весь справочник. Коды в записях учёта остаются и привяжутся к новым при загрузке. */
    public function wipe(Request $r)
    {
        $r->validate(['confirm' => ['required', 'in:СТЕРЕТЬ']], ['confirm.*' => 'Для подтверждения введите слово СТЕРЕТЬ.']);
        $n = app(FaultCodes::class)->wipe();
        AuditLog::write('fault_codes', 'deleted', "Справочник кодов неисправностей стёрт: {$n} кодов (в архив для привязки)", ['section_id' => null]);

        return back()->with('ok', "Справочник стёрт: {$n} кодов. В записях учёта коды остались — после загрузки новых кодов они привяжутся к тем же или похожим.");
    }

    // ---------------------------------------------------------------- категории

    public function storeGroup(Request $r)
    {
        $data = $this->groupData($r);
        $group = FaultCodeGroup::create($data);
        AuditLog::write('fault_codes', 'created', "Категория кодов «{$group->name}» ({$group->prefix})", ['section_id' => null]);

        return back()->with('ok', "«{$group->name}» создан, коды: {$group->prefix}.1, {$group->prefix}.2…");
    }

    public function updateGroup(Request $r, FaultCodeGroup $group)
    {
        $group->update($this->groupData($r, $group));

        return back()->with('ok', "«{$group->name}» сохранён");
    }

    public function destroyGroup(FaultCodeGroup $group)
    {
        AuditLog::write('fault_codes', 'deleted', "Категория кодов «{$group->name}»", ['section_id' => null]);
        $group->delete();   // коды остаются, становятся общими

        return back()->with('ok', 'Удалено, коды стали общими');
    }

    private function groupData(Request $r, ?FaultCodeGroup $group = null): array
    {
        $data = $r->validate([
            'name' => ['required', 'string', 'max:120'],
            'parent_id' => ['nullable', 'integer', Rule::exists('fault_code_groups', 'id')],
            'prefix' => ['nullable', 'string', 'max:80', 'regex:/^[\p{L}\p{N}().\-_]+$/u', Rule::unique('fault_code_groups', 'prefix')->ignore($group)],
            'sheets' => ['nullable', 'array'],
            'sheets.*' => ['string', Rule::in(array_keys(config('sheets.map')))],
        ], ['prefix.regex' => 'Основа кода — буквы, цифры, точки и скобки, например C(3).3', 'prefix.unique' => 'Такая основа кода уже есть']);
        $data['prefix'] = trim((string) ($data['prefix'] ?? '')) ?: app(FaultCodeImport::class)->freePrefix(FaultCodes::derivePrefix($data['name']));
        if ($group && ! empty($data['parent_id'])) {
            $tree = FaultCodeGroup::tree();
            abort_if(in_array((int) $data['parent_id'], $tree[$group->id]->selfAndDescendantIds($tree), true), 422, 'Уровень нельзя вложить сам в себя');
        }
        $data['sheets'] = array_values($data['sheets'] ?? []);

        return $data;
    }

    /** Загрузка из Excel (.xlsx, .xls) или CSV: колонки «Код» и «Описание» (разбор — App\Services\FaultCodeImport). */
    public function import(Request $r, FaultCodeImport $import)
    {
        $r->validate([
            'file' => ['required', 'file', 'max:10240', 'mimes:xlsx,xls,csv,txt'],
            'section_id' => ['nullable', 'integer', Rule::exists('sections', 'id')],
        ], ['file.mimes' => 'Нужен файл Excel (.xlsx, .xls) или CSV.']);

        $res = $import->run(TableReader::sheets($r->file('file')), $r->input('section_id') ?: null);

        $back = back();
        if (isset($res['ok'])) {
            $back = $back->with('ok', $res['ok']);
        }

        return isset($res['error']) ? $back->withErrors(['file' => $res['error']]) : $back;
    }

    /** Справочник в Excel — в том же виде, что загружается обратно. */
    public function export()
    {
        return Excel::download(new FaultCodesExport, 'Коды неисправностей '.now()->format('Y-m-d').'.xlsx');
    }

    /** Шаблон для заполнения — в том же виде, что выгрузка. */
    public function template()
    {
        $cols = [['title' => 'НПП', 'type' => 'int', 'width' => 7], ['title' => 'Р1', 'width' => 24], ['title' => 'Р2', 'width' => 24], ['title' => 'Р3', 'width' => 24],
            ['title' => 'Описание', 'width' => 50, 'wrap' => true], ['title' => 'общий вид', 'width' => 13], ['title' => 'Разъяснение', 'width' => 50, 'wrap' => true]];
        $rows = [
            [1, '01_МОТОРАМА', '01_Кросс 3 (Cross 3)', '03_МИНИ ПК', 'Неисправен мини ПК', 'C(3).3.1', ''],
            [2, '01_МОТОРАМА', '01_Кросс 3 (Cross 3)', '02_КОМПАС', 'Отсутствует', 'C(3).2.2', 'При частом моргании синего светодиода компас неисправен'],
            [3, '01_МОТОРАМА', '02_КРОСС_1', 'СМ ОПИСАНИЕ', 'Неисправен Cross 1', 'C(1).1.1', ''],
            [4, '04_ВМР', 'СМ Р3', 'СМ ОПИСАНИЕ', 'Отсутствует ПО', 'C.1.2', ''],
        ];
        $help = [
            ['НПП', 'Не обязателен, при загрузке не учитывается.'],
            ['Р1, Р2, Р3', 'Уровни: Р1 — узел борта («01_МОТОРАМА»), Р2 — изделие («01_Кросс 3 (Cross 3)»), Р3 — часть изделия («03_МИНИ ПК»). '
                .'Число в начале задаёт порядок в списке. Нет уровня — «СМ Р3», «СМ ОПИСАНИЕ» или «Нет». Уровней может быть и больше: Р4, Р5…'],
            ['Описание', 'Текст неисправности — его видят в выпадающем списке.'],
            ['общий вид', 'Сам код: C(3).3.1. Коды не должны повторяться. Новые коды раздела продолжают его нумерацию.'],
            ['Разъяснение', 'Как распознать неисправность. Не обязательно.'],
            ['Объединённые ячейки', 'Можно: пустая ячейка уровня берётся из строки выше.'],
        ];

        return Excel::download(new Workbook([
            TableSheet::make('Коды', null, [], [['columns' => $cols, 'rows' => $rows]]),
            TableSheet::make('Как заполнять', 'Загрузка кодов неисправностей', [], [[
                'columns' => [['title' => 'Колонка'], ['title' => 'Что писать', 'width' => 80, 'wrap' => true]], 'rows' => $help]]),
        ]), 'Коды неисправностей — шаблон.xlsx');
    }

    // ================================================================ служебное

    private function validated(Request $r, ?FaultCode $existing = null): array
    {
        $data = $r->validate([
            'code' => ['required', 'string', 'max:100'],
            'description' => ['nullable', 'string', 'max:255'],
            'hint' => ['nullable', 'string', 'max:1000'],
            'section_id' => ['nullable', 'integer', Rule::exists('sections', 'id')],
            'group_id' => ['nullable', 'integer', Rule::exists('fault_code_groups', 'id')],
        ]);
        $data['hint'] = isset($data['hint']) && trim($data['hint']) !== '' ? trim($data['hint']) : null;
        $data['group_id'] = $data['group_id'] ?? null;
        $data['code'] = trim($data['code']);
        $data['section_id'] = $data['section_id'] ?? null;

        $dup = app(FaultCodeImport::class)->find($data['code'], $data['section_id']);
        if ($dup && $dup->id !== $existing?->id) {
            throw ValidationException::withMessages(['code' => 'Такой код уже есть. Выберите его в дереве для изменения или объединения.']);
        }

        return $data;
    }

    /**
     * Русские буквы, похожие на латинские, в коде — латиницей: «С(1).1.1» → «C(1).1.1».
     * Работа — App\Services\FaultCodeImport::latinCode.
     */
    public static function latinCode(string $code): string
    {
        return FaultCodeImport::latinCode($code);
    }
}
