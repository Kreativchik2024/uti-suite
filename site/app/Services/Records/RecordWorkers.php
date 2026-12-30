<?php

namespace App\Services\Records;

use App\Services\EmployeeDirectory;
use Illuminate\Validation\ValidationException;

/**
 * Исполнители записи (worker1–worker5): значения по умолчанию с рабочего места,
 * проверка ПИН при сохранении, данные для формы. Вынесено из RecordController,
 * правила ПИН не менялись.
 */
class RecordWorkers
{
    public const FIELDS = ['worker1', 'worker2', 'worker3', 'worker4', 'worker5'];

    public function __construct(private EmployeeDirectory $employees) {}

    /** Непустые исполнители записи по порядку. */
    public static function namesOf($record): array
    {
        $names = [];
        foreach (self::FIELDS as $field) {
            $val = $record->{$field} ?? null;
            if (!empty($val)) $names[] = $val;
        }
        return $names;
    }

    /** Исполнители записи через запятую. */
    public static function listOf($record): string
    {
        return implode(', ', self::namesOf($record));
    }

    /** Исполнители записи по полям, которые есть у вкладки. */
    public static function recordValues($record, array $cfg): array
    {
        $result = [];
        foreach (self::FIELDS as $wf) {
            if (array_key_exists($wf, $cfg['fields'])) {
                $result[$wf] = $record->{$wf} ?? '';
            }
        }
        return $result;
    }

    /** Непустые исполнители из набора значений (для исключения из проверки ПИН). */
    public static function filled(array $values): array
    {
        return array_filter(
            array_intersect_key($values, array_flip(self::FIELDS)),
            fn ($v) => $v !== '' && $v !== null
        );
    }

    public function canManageWithoutPin(): bool
    {
        return auth()->check() && auth()->user()->canManageContent();
    }

    /** Исполнители рабочего места (или сам вошедший), только активные из справочника. */
    private function workerDefaults(): array
    {
        $workers = session('workstation_workers', []);
        if (empty($workers)) {
            $currentName = $this->employees->currentEmployeeName();
            if ($currentName) {
                $workers = [$currentName];
            }
        }
        $allowed = $this->employees->namesForSelect();
        $defaults = [
            'worker1' => trim($workers[0] ?? ''),
            'worker2' => trim($workers[1] ?? ''),
            'worker3' => trim($workers[2] ?? ''),
            'worker4' => trim($workers[3] ?? ''),
            'worker5' => trim($workers[4] ?? ''),
        ];
        return array_map(fn ($v) => in_array($v, $allowed, true) ? $v : '', $defaults);
    }

    /** Значения новой записи с рабочего места: исполнители, пост, периферия. */
    public function defaults(array $cfg): array
    {
        $defaults = $this->workerDefaults();
        if (array_key_exists('post_number', $cfg['fields'])) {
            $post = session('workstation_post');
            if ($post) $defaults['post_number'] = (int) $post;
        }
        if (array_key_exists('peripheral_number', $cfg['fields'])) {
            $peripheral = session('workstation_peripheral');
            if ($peripheral) $defaults['peripheral_number'] = (int) $peripheral;
        }
        return $defaults;
    }

    /** Данные для формы записи (создание и правка): списки сотрудников, ПИН, подтверждённые. */
    public function formContext(): array
    {
        [$employeesRequiringPin, $employeesWithoutPin] = $this->employees->splitByPin();

        return [
            'employeesList'         => $this->employees->namesForSelect(),
            'canManageWorkers'      => $this->canManageWithoutPin(),
            'verifiedWorkersMap'    => $this->employees->verifiedMap(),
            'currentEmployeeName'   => $this->employees->currentEmployeeName(),
            'employeesRequiringPin' => $employeesRequiringPin,
            'employeesWithoutPin'   => $employeesWithoutPin,
        ];
    }

    /**
     * Исполнители при сохранении: без повторов, активные, с подтверждённым ПИН
     * (кроме мастера/админа, самого себя и уже стоявших в записи / по умолчанию — $exemptValues).
     */
    public function validate(array $data, array $exemptValues = []): void
    {
        $allActive = $this->employees->namesForSelect();
        $errors    = [];
        $seen      = [];

        $verified  = session('verified_workers', []);
        $now       = now()->timestamp;
        $canManage = $this->canManageWithoutPin();
        $currentName = $this->employees->currentEmployeeName();

        foreach (self::FIELDS as $field) {
            if (!array_key_exists($field, $data)) continue;
            $value = trim($data[$field]);
            if ($value === '') continue;

            if (isset($seen[$value])) {
                $errors[$field] = "Этот исполнитель уже указан в поле «{$seen[$value]}».";
                continue;
            }
            $seen[$value] = $field;

            if (!in_array($value, $allActive, true)) {
                $errors[$field] = 'Сотрудник неактивен или не привязан к учётной записи (email).';
                continue;
            }

            if ($canManage) continue;
            if ($currentName && $value === $currentName) continue;
            if (isset($exemptValues[$field]) && trim($exemptValues[$field]) === $value) continue;

            $employee = $this->employees->findActiveByName($value);
            if (!$employee) continue;

            if (!$employee->user || !$employee->user->hasPin()) {
                $errors[$field] = "У сотрудника «{$value}» не установлен ПИН-код. Выберите другого.";
                continue;
            }

            if (!isset($verified[$employee->id]) || (int) $verified[$employee->id] < $now) {
                $errors[$field] = "Подтвердите ПИН сотрудника «{$value}».";
            }
        }

        if ($errors) throw ValidationException::withMessages($errors);
    }
}
