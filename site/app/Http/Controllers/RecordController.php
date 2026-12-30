<?php

namespace App\Http\Controllers;

use App\Http\Middleware\LogoutWhenIdle;
use App\Models\AuditLog;
use App\Services\BoardHistory;
use App\Services\EmployeeDirectory;
use App\Services\FaultCodes;
use App\Services\ModuleHistory;
use App\Services\ModuleTrail;
use App\Services\PgpBoardLookup;
use App\Services\PgpComplaints;
use App\Services\PgpDefectResearch;
use App\Services\RecordListFilters;
use App\Services\Records\RecordForm;
use App\Services\Records\RecordList;
use App\Services\Records\RecordLookups;
use App\Services\Records\RecordWorkers;
use App\Services\RepairCatalog;
use App\Support\RecordLock;
use App\Support\RecordPeriod;
use App\Support\StatsCache;
use Closure;
use Illuminate\Contracts\Cache\LockTimeoutException;
use Illuminate\Database\QueryException;
use Illuminate\Database\UniqueConstraintViolationException;
use Illuminate\Http\RedirectResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Arr;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\Gate;

/**
 * Записи вкладок учёта: список, карточка, форма, сохранение, удаление.
 * Поля формы — App\Services\Records\RecordForm, исполнители и ПИН — RecordWorkers,
 * подсказки по номерам — RecordLookups, список и выгрузка — RecordList.
 */
class RecordController extends Controller
{
    use Concerns\RecordSheets;

    /** Больше строк в одну выгрузку не кладём (см. RecordList). */
    public const EXPORT_LIMIT = RecordList::EXPORT_LIMIT;

    public function __construct(
        private EmployeeDirectory $employees,
        private RecordWorkers $workers,
        private RecordForm $form,
        private RecordLookups $lookups,
        private RecordList $list,
    ) {}

    /** Снимки по номерам перед сохранением (оставлено для тестов, работа — в RecordLookups). */
    private function applyLookupSnapshots(array $cfg, array &$data): void
    {
        $this->lookups->applySnapshots($cfg, $data);
    }

    public function lookup(Request $r, string $sheet)
    {
        $cfg = $this->cfg($sheet);

        return response()->json($this->lookups->forField($cfg, (string) $r->query('field'), (string) $r->query('value')));
    }

    /** Номер модуля в форме: был ли он уже на проверке в этой вкладке. */
    public function seen(Request $r, string $sheet)
    {
        $cfg = $this->cfg($sheet);

        return response()->json($this->lookups->seen($sheet, $cfg, (string) $r->query('field'), (string) $r->query('value'),
            $r->integer('except') ?: null))->header('Cache-Control', 'no-store');
    }

    public function boardNumberDuplicate(Request $r, string $sheet)
    {
        abort_unless($sheet === 'pgp', 404);
        $this->cfg($sheet);

        $found = $r->user()->canCreateDuplicateRecords() ? null : app(PgpBoardLookup::class)->findBoardNumberDuplicate(
            (string) $r->query('value'), $r->integer('except') ?: null
        );

        return response()->json([
            'duplicate' => $found !== null,
            'message' => $found ? PgpBoardLookup::boardNumberDuplicateMessage($found) : null,
            'url' => $found ? route('records.show', [$sheet, $found->id]) : null,
        ])->header('Cache-Control', 'no-store');
    }

    public function index(Request $request, string $sheet)
    {
        $cfg = $this->cfg($sheet);
        ['query' => $query, 'q' => $q, 'listFilter' => $listFilter, 'special' => $special,
            'groupedHidden' => $groupedHidden, 'period' => $period] = $this->list->query($request, $sheet, $cfg);

        $total = null;
        if ($sheet === 'pgp' && $special['techOpen']) {
            $unfiltered = $q === '' && ! $period && empty($listFilter['current'])
                && ! $special['returnedOpen'] && ! $special['repairedOpen'];
            $total = $unfiltered
                ? app(PgpComplaints::class)->openCount()
                : StatsCache::pgpTotal($query);
        }
        $records = $query->paginate(50, total: $total)->withQueryString();

        $listColumns = RecordList::columns($cfg);
        RecordList::decorate($records, $cfg);

        // Пометки бортов ПГП о ремонте (вернулся / сдан после ремонта / в ремонте)
        $repairMarks = app(RecordListFilters::class)->repairMarks($sheet, $records->getCollection());

        // Модули (Кросс 3, модуль связи, кронштейн): предыдущая проверка того же S/N
        $prevChecks = [];
        if (in_array($sheet, ModuleTrail::LIST_SHEETS, true)) {
            $prevChecks = app(ModuleTrail::class)->previousChecks($sheet, $records->getCollection());
            $listColumns[] = 'prev_check';
        }

        $periods = RecordPeriod::OPTIONS;
        $shiftLabel = RecordPeriod::shiftLabel();
        // Выгрузка выборки в Excel — тем же, кому доступна выгрузка списков статистики (мастер, технолог, админ)
        $canExport = (bool) $request->user()?->can('records.export');

        return view('records.index', compact('sheet', 'cfg', 'records', 'q', 'listColumns', 'listFilter', 'repairMarks', 'prevChecks', 'groupedHidden',
            'period', 'periods', 'shiftLabel', 'canExport') + $special);
    }

    /** Выгрузка текущей выборки списка в Excel (как на странице: поиск, вкладка, период, особые списки). */
    public function export(Request $request, string $sheet)
    {
        abort_unless((bool) $request->user()?->can('records.export'), 403);

        return $this->list->export($request, $sheet, $this->cfg($sheet));
    }

    public function show(string $sheet, int $id)
    {
        $cfg = $this->cfg($sheet);
        $record = $cfg['model']::with('creator')->findOrFail($id);

        if (Gate::denies('view', $record)) {
            return redirect()->route('records.index', $sheet)
                ->withErrors(['general' => 'Просмотр этой записи недоступен.']);
        }

        $lookups = $this->lookups->fromRecord($cfg, $record);
        $isTimeLocked = RecordLock::isLocked($record);

        // История изменений записи (журнал действий) — мастеру и админу
        $history = auth()->user()->canManageContent()
            ? AuditLog::where('area', 'records')->where('subject_type', $sheet)->where('subject_id', $record->id)
                ->orderByDesc('id')->limit(30)->get()
            : collect();
        $historyLabels = AuditController::fieldLabels();

        // ПГП: брак уже отремонтирован (исследование с «Отремонтировано: Да») — показываем зелёным
        $isRepaired = $sheet === 'pgp'
            && isset(app(PgpDefectResearch::class)->repairedPgpIds([$record->id])[$record->id]);
        // Исследование: все исследования той же детали с их комментариями (деталь может возвращаться)
        $partHistory = $sheet === 'research' ? $record->samePartHistory() : collect();
        // Исследование: дерево блоков и свои варианты для панели «Ремонт»
        $repairPicker = $sheet === 'research' ? app(RepairCatalog::class)->pickerData($record) : null;
        // ПГП: история борта по этапам (проверки, исследования, статусы, комментарии, пометки ОТК)
        $boardHistory = $sheet === 'pgp' ? app(BoardHistory::class)->for($record) : null;
        // Кросс 3, кронштейн, прошивка камеры: журнал модуля по этапам (как у борта) — проверки, сборка, борта на ПГП, ремонт
        $moduleHistory = app(ModuleHistory::class)->forModule($sheet, $record);
        // Модуль по S/N в обе стороны: исследование → где делали (кто шил); запись вкладки → исследования модуля
        $trail = app(ModuleTrail::class);
        $moduleMade = $sheet === 'research' ? $trail->madeFor($record) : collect();
        $moduleResearch = $trail->researchFor($sheet, $record);
        // Кросс 3: другие проверки того же S/N (предыдущая и повторная) — связь без исследования
        // Кронштейн ('group_by'): все заведения этого S/N — одна история (брак → ремонт → повторное заведение)
        $moduleChecks = ($sheet === 'cross3' || ! empty($cfg['group_by'])) ? $trail->sameModuleChecks($sheet, $record) : collect();

        return view('records.show', compact('sheet', 'cfg', 'record', 'lookups', 'isTimeLocked', 'history', 'historyLabels', 'isRepaired', 'partHistory', 'boardHistory', 'moduleHistory', 'repairPicker', 'moduleMade', 'moduleResearch', 'moduleChecks'));
    }

    public function create(Request $r, string $sheet)
    {
        $cfg = $this->cfg($sheet);
        Gate::authorize('create', $cfg['model']);

        $defaults = $this->workers->defaults($cfg);
        // ПГП: «Повторная проверка» с карточки вернувшегося борта (?from=ID) — данные борта из прошлой записи
        if ($sheet === 'pgp' && ($fromId = (int) $r->query('from'))) {
            $from = $cfg['model']::find($fromId);
            if ($from && $from->returnedFromRepair()) {
                $defaults += app(PgpBoardLookup::class)->prefill($from);
            }
        }
        // «Сохранить и добавить ещё» (?keep=1): исполнители, пост и дата — как в только что сохранённой записи
        $keptFields = $r->boolean('keep') ? $this->form->kept($sheet, $cfg) : [];
        $defaults = array_merge($defaults, $keptFields);

        return view('records.create', $this->workers->formContext() + [
            'sheet' => $sheet,
            'cfg' => $cfg,
            'defaults' => $defaults,
            'lookups' => [],
            'originalWorkers' => RecordWorkers::filled($defaults),
            'isTimeLocked' => false,
            'serverNow' => now()->timestamp,
            'comboOptions' => $this->form->comboOptions($cfg, $sheet),
            'keptFields' => $keptFields,
        ]);
    }

    /** Две формы с одним фюзеляжем должны проверять и сохранять его по очереди. */
    private function withFuselageLock(Request $r, string $sheet, Closure $save): RedirectResponse
    {
        $number = $r->input('fuselage_number');
        if ($sheet !== 'pgp' || ! is_string($number) || blank($number)) {
            return $save();
        }

        try {
            return Cache::lock('pgp:fuselage:'.sha1(PgpBoardLookup::key($number)), 60)->block(5, $save);
        } catch (LockTimeoutException) {
            return back()->withInput()->withErrors(['fuselage_number' => 'Заявка с этим фюзеляжем уже сохраняется. Повторите попытку.']);
        }
    }

    public function store(Request $r, string $sheet): RedirectResponse
    {
        return $this->withFuselageLock($r, $sheet, fn () => $this->storeRecord($r, $sheet));
    }

    private function storeRecord(Request $r, string $sheet): RedirectResponse
    {
        $cfg = $this->cfg($sheet);
        Gate::authorize('create', $cfg['model']);

        $this->form->normalizeBooleans($cfg, $r);

        $defaults = $this->workers->defaults($cfg);
        foreach ($defaults as $field => $value) {
            if (! $r->exists($field) && $value !== '' && $value !== null) {
                $r->merge([$field => $value]);
            }
        }

        $this->form->prepare($cfg, $r);
        $data = $this->form->validate($cfg, $r);

        // ПГП: борт с таким фюзеляжем уже есть — старую запись не переписываем (App\Services\PgpBoardLookup):
        // вернулся после ремонта — новая запись станет повторной проверкой (связь с ремонтом ниже);
        // уже сдан — повторно внести может только администратор с разрешением на дубли.
        $allowDuplicates = $r->user()->canCreateDuplicateRecords();
        $boardFound = $sheet === 'pgp' ? app(PgpBoardLookup::class)->check($data['fuselage_number'] ?? null) : null;
        if ($boardFound && $boardFound['blocked']) {
            if (! $allowDuplicates) {
                return back()->withInput()->withErrors(['fuselage_number' => $boardFound['text']]);
            }
            $boardFound = null;
        }

        if ($sheet === 'pgp' && ! $allowDuplicates) {
            $duplicate = app(PgpBoardLookup::class)->findBoardNumberDuplicate($data['board_number'] ?? null);
            if ($duplicate) {
                return back()->withInput()->withErrors([
                    'board_number' => PgpBoardLookup::boardNumberDuplicateMessage($duplicate),
                ]);
            }
        }

        $this->workers->validate($data, RecordWorkers::filled($defaults));

        $data['created_by'] = auth()->id();
        // Повторная проверка после ремонта — новый документ цепочки, связанный с исследованием
        if ($boardFound && $boardFound['research']) {
            $data['after_research_id'] = $boardFound['research']->id;
        }
        $this->form->finalize($sheet, $cfg, $data);

        // --- Защита от дублей ---
        // 1) Та же форма отправлена второй раз (двойной клик, «Назад» + отправить): номер формы уже использован
        $token = preg_replace('/[^a-f0-9-]/i', '', (string) $r->input('_submit_token'));
        $tokenKey = $token !== '' ? "record-submit:{$sheet}:{$token}" : null;
        if ($tokenKey && ! Cache::add($tokenKey, 0, now()->addHours(12))) {
            $existingId = (int) Cache::get($tokenKey);

            return $existingId
                ? redirect()->route('records.show', [$sheet, $existingId])->with('ok', 'Эта запись уже сохранена — повторная отправка не создала дубль.')
                : redirect()->route('records.index', $sheet)->with('ok', 'Запись уже сохраняется — повторная отправка не создала дубль.');
        }
        // 2) Точно такая же запись от того же человека меньше минуты назад
        $hashKey = 'record-hash:'.auth()->id().":{$sheet}:".md5(json_encode(Arr::except($data, ['work_end', 'work_start'])));
        if (! $allowDuplicates && ! Cache::add($hashKey, 1, now()->addMinute())) {
            if ($tokenKey) {
                Cache::forget($tokenKey);
            }

            return back()->withInput()->withErrors(['general' => 'Точно такая же запись сохранена меньше минуты назад — это похоже на повторную отправку. Если нужна ещё одна такая же запись, подождите минуту и сохраните снова.']);
        }

        try {
            $record = $cfg['model']::create($data);
        } catch (QueryException $e) {
            if ($tokenKey) {
                Cache::forget($tokenKey);
            }
            if (! $allowDuplicates) {
                Cache::forget($hashKey);
            }
            if ($e instanceof UniqueConstraintViolationException) {
                return back()->withInput()->withErrors(['general' => 'База данных не разрешает повтор этого значения.']);
            }
            throw $e;
        }
        if ($allowDuplicates) {
            Cache::put($hashKey, 1, now()->addMinute());
        }
        if ($tokenKey) {
            Cache::put($tokenKey, $record->id, now()->addHours(12));
        }

        // «Сохранить и добавить ещё»: запомнить исполнителей, пост и дату и открыть новую форму
        $addMore = $r->input('_after') === 'new';
        if ($addMore) {
            $this->form->keep($sheet, $cfg, $data);
        }

        $repeat = $allowDuplicates && $r->input('_after') === 'repeat';
        $redirect = redirect()->route($addMore || $repeat ? 'records.create' : 'records.index', $addMore ? [$sheet, 'keep' => 1] : $sheet);
        if ($repeat) {
            $redirect->withInput(Arr::only($data, array_keys($cfg['fields'])));
        }

        return $redirect
            // ссылка на добавленную запись в сообщении «Запись добавлена» (components/flash)
            ->with('ok_link', ['url' => route('records.show', [$sheet, $record->id]), 'label' => "Открыть запись №{$record->id}"])
            ->with('ok', match (true) {
                $boardFound && $boardFound['research'] => "Повторная проверка после ремонта (исследование №{$boardFound['research']->id}) записана"
                    .($boardFound['state'] === 'repair' ? '. Борт числился в ремонте — проверьте статус исследования' : ''),
                $boardFound !== null => "Запись добавлена. Борт числился в ремонте по записи №{$boardFound['record']->id} без исследования",
                default => 'Запись добавлена',
            });
    }

    public function edit(Request $r, string $sheet, int $id)
    {
        $cfg = $this->cfg($sheet);
        $record = $cfg['model']::findOrFail($id);

        if (Gate::denies('update', $record)) {
            return redirect()->route('records.index', $sheet)
                ->withErrors(['general' => 'У вас нет прав на редактирование этой записи.']);
        }

        return view('records.edit', $this->workers->formContext() + [
            'sheet' => $sheet,
            'cfg' => $cfg,
            'record' => $record,
            'lookups' => $this->lookups->fromRecord($cfg, $record),
            'originalWorkers' => array_filter(RecordWorkers::recordValues($record, $cfg), fn ($v) => $v !== '' && $v !== null),
            'isTimeLocked' => RecordLock::isLocked($record),
            'serverNow' => now()->timestamp,
            'comboOptions' => $this->form->comboOptions($cfg, $sheet),
        ]);
    }

    public function update(Request $r, string $sheet, int $id): RedirectResponse
    {
        return $this->withFuselageLock($r, $sheet, fn () => $this->updateRecord($r, $sheet, $id));
    }

    private function updateRecord(Request $r, string $sheet, int $id): RedirectResponse
    {
        $cfg = $this->cfg($sheet);
        $record = $cfg['model']::findOrFail($id);

        if (Gate::denies('update', $record)) {
            return redirect()->route('records.index', $sheet)
                ->withErrors(['general' => 'У вас нет прав на редактирование этой записи.']);
        }

        if (RecordLock::isLocked($record)) {
            return back()->withErrors(['general' => 'Редактирование запрещено: прошло более 24 часов с момента создания записи.']);
        }

        $this->form->normalizeBooleans($cfg, $r);
        $this->form->prepare($cfg, $r);
        $data = $this->form->validate($cfg, $r);

        if ($sheet === 'pgp' && ! $r->user()->canCreateDuplicateRecords()) {
            $number = $data['fuselage_number'] ?? null;
            $changed = PgpBoardLookup::key($number) !== PgpBoardLookup::key($record->fuselage_number);
            $delivering = ($data['status'] ?? null) === 'Сдан' && $record->status !== 'Сдан';
            if ($changed || $delivering) {
                $found = app(PgpBoardLookup::class)->check($number, $record->id);
                if ($found && $found['blocked']) {
                    return back()->withInput()->withErrors(['fuselage_number' => $found['text']]);
                }
            }

            $duplicate = app(PgpBoardLookup::class)->findBoardNumberDuplicate($data['board_number'] ?? null, $record->id);
            if ($duplicate) {
                return back()->withInput()->withErrors([
                    'board_number' => PgpBoardLookup::boardNumberDuplicateMessage($duplicate),
                ]);
            }
        }

        $this->workers->validate($data, RecordWorkers::recordValues($record, $cfg));

        $data['updated_by'] = auth()->id();
        $this->form->finalize($sheet, $cfg, $data);

        try {
            $record->update($data);
        } catch (UniqueConstraintViolationException) {
            return back()->withInput()->withErrors(['general' => 'База данных не разрешает повтор этого значения.']);
        }

        return redirect()->route('records.index', $sheet)->with('ok', 'Запись обновлена');
    }

    public function destroy(string $sheet, int $id)
    {
        $cfg = $this->cfg($sheet);
        $record = $cfg['model']::findOrFail($id);

        if (Gate::denies('delete', $record)) {
            return redirect()->route('records.index', $sheet)
                ->withErrors(['general' => 'У вас нет прав на удаление этой записи.']);
        }

        if (RecordLock::isLocked($record)) {
            return redirect()->route('records.index', $sheet)
                ->withErrors(['general' => 'Удаление запрещено: прошло более 24 часов с момента создания записи.']);
        }

        $record->delete();

        return redirect()->route('records.index', $sheet)->with('ok', 'Запись удалена');
    }

    /** Подсказки для поля «Код неисправности»: по коду и по описанию, только коды этой вкладки. */
    public function faultCodes(Request $r, string $sheet)
    {
        $this->cfg($sheet);   // доступ к вкладке
        $q = mb_substr(trim((string) $r->query('q', '')), 0, 200);

        return response()->json(app(FaultCodes::class)->suggest($sheet, $q))->header('Cache-Control', 'no-store');
    }

    public function checkEmployeePin(Request $r)
    {
        [$employee, $error, $status] = $this->employees->verifyPin(
            (string) $r->input('short_name', ''), (string) $r->input('pin', '')
        );
        if (! $employee) {
            return response()->json(['ok' => false, 'error' => $error], $status);
        }

        // ПИН действует 12 часов, но не дольше сеанса (автовыход через auth.max_session_hours после входа);
        // при выходе — ручном или принудительном — сессия сбрасывается вместе с подтверждениями
        $expiresAt = now()->addHours(12)->timestamp;
        $sessionHours = (int) config('auth.max_session_hours');
        $started = (int) $r->session()->get(LogoutWhenIdle::STARTED, 0);
        if ($sessionHours > 0 && $started) {
            $expiresAt = min($expiresAt, $started + $sessionHours * 3600);
        }

        $verified = $r->session()->get('verified_workers', []);
        $verified[$employee->id] = $expiresAt;
        $r->session()->put('verified_workers', $verified);

        return response()->json([
            'ok' => true,
            'employee_id' => $employee->id,
            'employee_name' => $employee->short_name,
            'expires_at' => $expiresAt,
            'server_now' => now()->timestamp,
        ]);
    }
}
