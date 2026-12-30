<?php

use App\Models\BchRecord;
use App\Models\CameraBracketRecord;
use App\Models\CommModuleRecord;
use App\Models\Cross1Record;
use App\Models\Cross3Record;
use App\Models\Cross5Record;
use App\Models\Data15Record;
use App\Models\Data17Record;
use App\Models\MiniPcRecord;
use App\Models\MotorRegulatorRecord;
use App\Models\NightCameraAssemblyRecord;
use App\Models\PcCheckRecord;
use App\Models\PgpRecord;
use App\Models\PowerWiresRecord;
use App\Models\ResearchRecord;
use App\Models\RouterFirmwareRecord;
use App\Models\ScrewCheckRecord;
use App\Models\SoftwareInstallRecord;
use App\Models\SophonCheckRecord;
use App\Models\SpeedSensorRecord;
use App\Policies\RecordPolicy;
use App\Support\BoardTypes;

$workers = [
    'worker1' => ['label' => 'Исполнитель 1', 'type' => 'text', 'rules' => 'required|string|max:120', 'required_mark' => true],
    'worker2' => ['label' => 'Исполнитель 2', 'type' => 'text', 'rules' => 'nullable|string|max:120'],
    'worker3' => ['label' => 'Исполнитель 3', 'type' => 'text', 'rules' => 'nullable|string|max:120'],
    'worker4' => ['label' => 'Исполнитель 4', 'type' => 'text', 'rules' => 'nullable|string|max:120'],
    'worker5' => ['label' => 'Исполнитель 5', 'type' => 'text', 'rules' => 'nullable|string|max:120'],
];

$faultCode = [
    // Выпадающий список из справочника (Админ → Коды неисправностей) + можно вписать свой
    'fault_code' => ['label' => 'Код неисправности', 'type' => 'combo', 'rules' => 'nullable|string|max:255',
        'placeholder' => 'Выберите из списка или введите свой'],
];

// Типы бортов ПГП — из config/board_types.php (новый тип добавляется там одной строкой)
$boardTypes = array_keys((require __DIR__.'/board_types.php')['types']);

$map = [

    // =====================================================
    // ПГП (борта)
    // =====================================================
    'pgp' => [
        'title' => 'ПГП (борта)',
        'model' => PgpRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'post_number' => ['label' => 'Пост', 'type' => 'number', 'rules' => 'required|integer|min:1|max:30'],
        ], $workers, [
            // Борт «Не сдан» — номер борта и IP не обязательны: наклейки уходят на другой борт
            'board_number' => ['label' => 'Номер борта', 'type' => 'text', 'rules' => 'nullable|required_unless:status,Не сдан|string|max:80',
                'required_unless' => ['status' => 'Не сдан'],
                'hint' => 'Дубликат определяется по первым 6 цифрам после Z — такой борт сохранить нельзя'],
            // Тип борта: выпадающее меню; если в номере борта есть «УМН»/«МН»/«СОН» — подставится сам
            'board_type' => ['label' => 'Тип борта', 'type' => 'select', 'rules' => 'required|in:'.implode(',', $boardTypes),
                'options' => $boardTypes,
                'autodetect' => ['from' => 'board_number', 'using' => BoardTypes::class],
                'hint' => 'Если в номере борта есть '.implode(' / ', $boardTypes).' — тип определится сам',
                'messages' => ['required' => 'Выберите тип борта.', 'in' => 'Неизвестный тип борта.']],
            'work_start' => ['label' => 'Начало', 'type' => 'time', 'rules' => 'nullable'],
            // При открытии формы подставляется текущее время сервера, можно изменить
            'work_end' => ['label' => 'Окончание', 'type' => 'time', 'rules' => 'nullable|date_format:H:i,H:i:s',
                'default_now' => true,
                'hint' => 'Подставлено время открытия формы — можно изменить'],

            // Маска: префикс 192.0.2. фиксирован, вводится только последний октет (1–254).
            // В БД хранится полный адрес (RecordController::applyIpSuffix склеивает).
            'ip_address' => ['label' => 'IP модуля связи', 'type' => 'ip_suffix', 'prefix' => '192.0.2.',
                'rules' => ['nullable', 'required_unless:status,Не сдан', 'regex:/^192\.0\.1\.(25[0-4]|2[0-4]\d|1\d\d|[1-9]\d?)$/'],
                'required_unless' => ['status' => 'Не сдан'],
                'hint' => 'Введите последнее число адреса: от 1 до 254',
                'messages' => ['regex' => 'IP модуля связи: последнее число должно быть от 1 до 254.']],
            'manet_number' => [
                'label' => 'S/N модуля связи',
                'type' => 'text',
                'rules' => 'nullable|string|max:120',
                'lookup' => ['sheet' => 'comm_module', 'match_by' => 'serial_number', 'prefix' => 'manet'],
            ],

            'status' => ['label' => 'Статус', 'type' => 'select', 'rules' => 'required|in:Сдан,Не сдан',
                'options' => ['Сдан', 'Не сдан']],

            // Приёмка представителем ОТК: список — активные сотрудники с ролью «Представитель ОТК» (подставляет RecordController::cfg)
            // Обязателен, только если борт сдан: при «Не сдан» ОТК борт не принимал
            'technologist' => ['label' => 'Представитель ОТК', 'type' => 'select', 'rules' => 'nullable|required_unless:status,Не сдан|string|max:120',
                'required_unless' => ['status' => 'Не сдан'],
                'options' => [], 'options_from' => 'technologists',
                'messages' => ['required_unless' => 'Выберите представителя ОТК, который принял борт.', 'in' => 'Выберите представителя ОТК из списка.']],
            // «Время ожидания технолога» (колонка wait_minutes) пока не используется: поле убрано из формы, данные в БД сохранены

            // --- Появляются после выбора статуса; кроме № фюзеляжа — необязательные (заполняются по возможности) ---
            // № фюзеляжа обязателен всегда (и при «Сдан», и при «Не сдан»)
            'fuselage_number' => ['label' => '№ фюзеляжа', 'type' => 'text',
                'rules' => 'required|string|max:64',
                'messages' => ['required' => 'Укажите № фюзеляжа.']],
            'frame_serial' => ['label' => '№ моторамы', 'type' => 'text',
                'rules' => 'nullable|string|max:120'],
            'cross3_number' => [
                'label' => 'S/N Кросс 3',
                'type' => 'text',
                'rules' => 'nullable|string|max:120',
                'lookup' => ['sheet' => 'cross3', 'match_by' => 'serial_number', 'prefix' => 'cross3'],
            ],
            'bracket_serial' => [
                'label' => 'S/N камеры',
                'type' => 'text',
                'rules' => 'nullable|string|max:120',
                // Кроме проверки кронштейна — кто его собрал и кто прошил камеру (по № камеры в кронштейне)
                'lookup' => ['sheet' => 'camera_bracket', 'match_by' => 'serial_number', 'prefix' => 'bracket',
                    'details' => [
                        ['label' => 'Собрал', 'field' => 'assembled_by'],
                        ['label' => 'Прошил камеру', 'via' => ['field' => 'camera_serial',
                            'sheet' => 'night_camera_assembly', 'match_by' => 'camera_serial']],
                    ]],
            ],
            'defect_reason' => ['label' => 'Причина неисправности', 'type' => 'textarea',
                'rules' => 'nullable|string'],
            // Выпадающий список ранее введённых кодов + можно вписать свой
            'fault_code' => ['label' => 'Код неисправности', 'type' => 'combo',
                'rules' => 'nullable|string|max:255',
                'placeholder' => 'Выберите из списка или введите свой'],
            'actions_taken' => ['label' => 'Действия', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ]),

        // Своя раскладка формы (вместо общей группировки в records/_form)
        'layout' => [
            ['title' => 'Основное', 'subtitle' => 'Дата, пост, борт и рабочее время', 'icon' => 'calendar',
                'fields' => ['record_date', 'post_number', 'board_number', 'board_type', 'work_start', 'work_end']],
            ['title' => 'Модуль связи', 'subtitle' => null, 'icon' => 'chip',
                'fields' => ['ip_address', 'manet_number']],
            ['title' => 'Статус', 'subtitle' => 'После выбора статуса откроются поля проверки', 'icon' => 'shield',
                'fields' => ['status']],
            ['title' => 'Приёмка ОТК', 'subtitle' => 'Кто из представителей ОТК принял борт', 'icon' => 'shield',
                'fields' => ['technologist']],
            ['title' => 'Проверка и неисправности',
                'subtitle' => 'При «Не сдан» — все поля, кроме «Действия», обязательны; при «Сдан» — по желанию',
                'icon' => 'note',
                'show_when_filled' => 'status',
                'fields' => ['fuselage_number', 'frame_serial', 'cross3_number', 'bracket_serial', 'defect_reason', 'fault_code', 'actions_taken']],
        ],

        'health_fields' => ['status'],
        'health_good_values' => ['Сдан'],
        // Вкладки-фильтры над списком: «Все / УМН / МН / СОН / Без типа»
        'list_filter' => ['field' => 'board_type', 'label' => 'Тип борта', 'options' => $boardTypes, 'empty_label' => 'Без типа'],
        'list_columns' => [
            'record_date',
            'post_number',
            'board_number',
            'board_type',
            'status',
        ],
    ],

    // =====================================================
    // Модуль связи
    // =====================================================
    'comm_module' => [
        'title' => 'Модуль связи',
        'model' => CommModuleRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            // 'seen' — при вводе номера подсказка «уже был на проверке» (RecordLookups::seen)
            'serial_number' => ['label' => 'S/N', 'type' => 'text', 'rules' => 'required|string|max:120', 'seen' => true],
            // Маска как на ПГП: вводится только последнее число адреса
            'ip_address' => ['label' => 'IP', 'type' => 'ip_suffix', 'prefix' => '192.0.2.',
                'rules' => ['nullable', 'regex:/^192\.0\.1\.(25[0-4]|2[0-4]\d|1\d\d|[1-9]\d?)$/'],
                'hint' => 'Введите последнее число адреса: от 1 до 254',
                'messages' => ['regex' => 'IP: последнее число должно быть от 1 до 254.']],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'serial_number', 'ip_address', 'fault_code'],
    ],

    // =====================================================
    // Кросс 1
    // =====================================================
    'cross1' => [
        'title' => 'Кросс 1',
        'model' => Cross1Record::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1'],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'qty', 'fault_code'],
    ],

    // =====================================================
    // Кросс 3
    // =====================================================
    'cross3' => [
        'title' => 'Кросс 3',
        'model' => Cross3Record::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'serial_number' => ['label' => 'Заводской №', 'type' => 'text', 'rules' => 'nullable|string|max:120', 'seen' => true],
            'pc_version' => ['label' => 'ПК версия', 'type' => 'text', 'rules' => 'nullable|string|max:80'],
            'ahrs' => ['label' => 'AHRS', 'type' => 'text', 'rules' => 'nullable|string|max:20'],
            'compass_version' => ['label' => 'Компас, версия', 'type' => 'text', 'rules' => 'nullable|string|max:80'],
            // Узлы: работает / не работает (на брак не влияют — брак по «Статус проверки»)
            'flight_controller_status' => ['label' => 'Полётный контроллер', 'type' => 'select', 'rules' => 'nullable',
                'options' => ['Работает', 'Не работает'], 'import_aliases' => ['полетныйконтроллер', 'fc']],
            'pcb_status' => ['label' => 'Печатная плата', 'type' => 'select', 'rules' => 'nullable',
                'options' => ['Работает', 'Не работает'], 'import_aliases' => ['плата']],
            'mini_pc_status' => ['label' => 'Mini PC', 'type' => 'select', 'rules' => 'nullable',
                'options' => ['Работает', 'Не работает'], 'import_aliases' => ['минипк', 'минипс', 'minipc']],
            'compass_status' => ['label' => 'Компас', 'type' => 'select', 'rules' => 'nullable',
                'options' => ['Работает', 'Не работает']],
            'radio_status' => ['label' => 'Бортовая часть', 'type' => 'select', 'rules' => 'nullable',
                'options' => ['Работает', 'Не работает'], 'import_aliases' => ['радиомодуль', 'бч']],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
            'status' => ['label' => 'Статус проверки', 'type' => 'select', 'rules' => 'required',
                'options' => ['Исправен', 'Неисправен'],
                'import_aliases' => ['исправен', 'исправность', 'статус']],   // старые таблицы: колонка «Исправен»
        ], $faultCode),
        'health_fields' => ['status'],
        'health_good_values' => ['Исправен'],
        // Указан код неисправности — статус сам становится «Неисправен» (RecordModel и форма)
        'fault_sets' => ['status' => 'Неисправен'],
        // Брак — только по статусу проверки (код неисправности ставит статус «Неисправен»)
        'defect_fields' => ['status'],
        // Узлы в форме — по статусу: «Исправен» → все «Работает»; «Неисправен» → галочками, что не работает
        'status_parts' => [
            'field' => 'status', 'good' => 'Исправен', 'bad' => 'Неисправен', 'ok' => 'Работает', 'fail' => 'Не работает',
            'parts' => ['flight_controller_status', 'pcb_status', 'mini_pc_status', 'compass_status', 'radio_status'],
        ],
        'list_columns' => ['record_date', 'serial_number', 'pc_version', 'status', 'fault_code'],
    ],

    // =====================================================
    // Кросс 5
    // =====================================================
    'cross5' => [
        'title' => 'Кросс 5',
        'model' => Cross5Record::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1'],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'qty', 'fault_code'],
    ],

    // =====================================================
    // Мини ПК
    // =====================================================
    'mini_pc' => [
        'title' => 'Мини ПК',
        'model' => MiniPcRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'serial_number' => ['label' => 'Номер мини-ПК', 'type' => 'text', 'seen' => true,
                'rules' => ['nullable', 'string', 'max:120', 'regex:/^[A-Za-z0-9._-]+$/']],
            'serial_source' => ['label' => 'Источник номера', 'type' => 'text', 'rules' => 'nullable|string|in:S/N,CID eMMC'],
            'qty' => ['label' => 'Количество', 'type' => 'number', 'rules' => 'required|integer|min:1', 'default' => 1],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'serial_number', 'serial_source', 'qty', 'fault_code'],
    ],

    // =====================================================
    // Исследования
    // =====================================================
    'research' => [
        'title' => 'Исследования',
        'model' => ResearchRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'seq' => ['label' => '№', 'type' => 'number', 'rules' => 'nullable|integer'],
            // Исследоваться может любой узел: список — все вкладки участка (заполняется ниже), можно вписать свой
            'category' => ['label' => 'Категория (узел)', 'type' => 'combo', 'rules' => 'nullable|string|max:120',
                'placeholder' => 'Выберите узел или впишите свой', 'options' => []],
        ], $workers, [
            // Подкатегория «Борта» (категория — вкладка ПГП): номера борта; любой другой модуль — его серийный номер.
            // 'for' => 'board' | 'module' — поле показывается в форме только для этой подкатегории (records/_form)
            'fuselage_no' => ['label' => '№ фюзеляжа', 'type' => 'text', 'rules' => 'nullable|string|max:64', 'for' => 'board'],
            'module_serial' => ['label' => 'Серийный номер модуля', 'type' => 'text', 'rules' => 'nullable|string|max:120', 'for' => 'module'],
            'fuselage_serial' => ['label' => 'Фюзеляж с аппаратурой', 'type' => 'text', 'rules' => 'nullable|string|max:120', 'for' => 'board'],
            'frame_serial' => ['label' => 'Моторама с аппаратурой', 'type' => 'text', 'rules' => 'nullable|string|max:120', 'for' => 'board'],
            'bracket_serial' => ['label' => 'Кронштейн с камерами', 'type' => 'text', 'rules' => 'nullable|string|max:120', 'for' => 'board'],
            'reported_defect' => ['label' => 'Отказ заявленный', 'type' => 'textarea', 'rules' => 'nullable|string'],
            'rejected_by' => ['label' => 'Кто забраковал', 'type' => 'text', 'rules' => 'nullable|string|max:120'],
            'analysis_actions' => ['label' => 'Действия для анализа', 'type' => 'textarea', 'rules' => 'nullable|string'],
            'found_defect' => ['label' => 'Дефект при анализе', 'type' => 'textarea', 'rules' => 'nullable|string'],
            'result' => ['label' => 'Результат', 'type' => 'textarea', 'rules' => 'nullable|string'],
            // Ремонт / замена и узел — не в общей форме, а в панели «Ремонт» карточки исследования
            // (ремонтник, мастер, админ): App\Services\RepairCatalog, RecordController::researchRepair
            // «Отремонтировано» следует из статуса: «Отправлен в конвейер» = да (App\Models\ResearchRecord)
            'repair_status' => ['label' => 'Статус', 'type' => 'select',
                'rules' => 'nullable|in:'.implode(',', array_keys(ResearchRecord::STATUSES)),
                'options' => ResearchRecord::statusOptions()],
        ], $faultCode),
        'list_columns' => ['record_date', 'category', 'fuselage_no', 'module_serial', 'frame_serial', 'repair_status'],
    ],

    // =====================================================
    // Проверка ПК
    // =====================================================
    'pc_check' => [
        'title' => 'Проверка ПК',
        'model' => PcCheckRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1'],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'qty', 'fault_code'],
    ],

    // =====================================================
    // Проверка Sophon
    // =====================================================
    'sophon_check' => [
        'title' => 'Проверка Sophon',
        'model' => SophonCheckRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
        ], $workers, [
            'reported_defect' => ['label' => 'Заявленный дефект', 'type' => 'textarea', 'rules' => 'nullable|string'],
            'rejected_by' => ['label' => 'Кто забраковал', 'type' => 'text', 'rules' => 'nullable|string|max:120'],
            'found_defect' => ['label' => 'Выявленный дефект', 'type' => 'textarea', 'rules' => 'nullable|string'],
            'work_done' => ['label' => 'Проделанная работа', 'type' => 'textarea', 'rules' => 'nullable|string'],
            'stand_test' => ['label' => 'Тест на стенде', 'type' => 'text', 'rules' => 'nullable|string|max:120'],
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
            'status' => ['label' => 'Статус', 'type' => 'text', 'rules' => 'nullable|string|max:80'],
        ], $faultCode),
        'list_columns' => ['record_date', 'reported_defect', 'found_defect', 'status', 'fault_code'],
    ],

    // =====================================================
    // Установка ПО на борт
    // =====================================================
    'software_install' => [
        'title' => 'Установка ПО на борт',
        'model' => SoftwareInstallRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1'],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'qty', 'fault_code'],
    ],

    // =====================================================
    // Регулятор мотора
    // =====================================================
    'motor_regulator' => [
        'title' => 'Регулятор мотора',
        'model' => MotorRegulatorRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1'],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'qty', 'fault_code'],
    ],

    // =====================================================
    // Бортовая часть
    // =====================================================
    'bch' => [
        'title' => 'Бортовая часть',
        'model' => BchRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1'],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'qty', 'fault_code'],
    ],

    // =====================================================
    // Провода питания
    // =====================================================
    'power_wires' => [
        'title' => 'Провода питания',
        'model' => PowerWiresRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1'],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'qty', 'fault_code'],
    ],

    // =====================================================
    // Data 15
    // =====================================================
    'data15' => [
        'title' => 'Data 15',
        'model' => Data15Record::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1'],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'qty', 'fault_code'],
    ],

    // =====================================================
    // Data 17
    // =====================================================
    'data17' => [
        'title' => 'Data 17',
        'model' => Data17Record::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1'],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'qty', 'fault_code'],
    ],

    // =====================================================
    // Кронштейн с камерой
    // =====================================================
    'camera_bracket' => [
        'title' => 'Кронштейн с камерой',
        'model' => CameraBracketRecord::class,
        'policy' => RecordPolicy::class,
        // Один кронштейн — один документ: каждое заведение (брак, после ремонта…) — своя запись, но записи
        // с тем же S/N связаны в историю. Список показывает последнюю запись S/N, статистика считает S/N один раз.
        'group_by' => 'serial_number',
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'serial_number' => ['label' => 'S/N кронштейна', 'type' => 'text', 'rules' => 'nullable|string|max:120', 'seen' => true],
            // Подсказка рядом с полем: кто и когда прошил камеру (из «Ночная камера в сборе с дневной»)
            'camera_serial' => ['label' => '№ камеры', 'type' => 'text', 'rules' => 'nullable|string|max:120', 'seen' => true,
                'placeholder' => 'Например DEMO-CAMERA-001 — заполняет считыватель',
                'lookup' => ['sheet' => 'night_camera_assembly', 'match_by' => 'camera_serial',
                    'prefix' => 'flash', 'caption' => 'Прошил']],
            'thermal_serial' => ['label' => 'S/N тепловизора', 'type' => 'text',
                'rules' => 'nullable|string|max:120|regex:/^[A-Za-z0-9._-]+$/', 'placeholder' => 'Необязательно'],
            // Пока необязательное. Список — сотрудники, можно вписать своё
            'assembled_by' => ['label' => 'Кто собирал кронштейн', 'type' => 'combo', 'rules' => 'nullable|string|max:120',
                'options_from' => 'employees', 'placeholder' => 'Выберите сотрудника или впишите'],
            'camera_status' => ['label' => 'Камера', 'type' => 'select', 'rules' => 'nullable',
                'options' => ['Работает', 'Не работает', 'Требует ремонта']],
            'night_camera_status' => ['label' => 'Ночная камера', 'type' => 'select', 'rules' => 'nullable',
                'options' => ['Работает', 'Не работает', 'Требует ремонта']],
            'speed_sensor_status' => ['label' => 'Датчик скорости', 'type' => 'select', 'rules' => 'nullable',
                'options' => ['Работает', 'Не работает', 'Требует замены']],
            'suspension_status' => ['label' => 'Подвес камеры', 'type' => 'select', 'rules' => 'nullable',
                'options' => ['Работает', 'Не работает', 'Требует ремонта']],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
            'comments' => ['label' => 'Комментарии', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'health_fields' => [
            'camera_status',
            'night_camera_status',
            'speed_sensor_status',
            'suspension_status',
        ],
        // «Прошивка камеры» — из «Ночная камера в сборе с дневной» по № камеры (связь CameraBracketRecord::cameraFlash)
        'list_columns' => ['record_date', 'serial_number', 'camera_serial', 'thermal_serial', 'camera_flash'],
        'list_with' => ['cameraFlash'],
    ],

    // =====================================================
    // Ночная камера в сборе с дневной
    // =====================================================
    'night_camera_assembly' => [
        'title' => 'Ночная камера в сборе с дневной',
        'model' => NightCameraAssemblyRecord::class,
        'policy' => RecordPolicy::class,
        'group_by' => 'camera_serial',
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1'],
            'camera_serial' => ['label' => '№ камеры', 'type' => 'text', 'rules' => 'nullable|string|max:120', 'seen' => true,
                'placeholder' => 'Заполняет флешер. Повторные проверки сохраняются в истории камеры'],
            'thermal_serial' => ['label' => 'S/N тепловизора', 'type' => 'text',
                'rules' => 'nullable|string|max:120|regex:/^[A-Za-z0-9._-]+$/', 'placeholder' => 'Необязательно'],
            'flashed_with_day' => ['label' => 'Дневная камера прошита', 'type' => 'select', 'bool' => true, 'rules' => 'required|boolean',
                'options' => ['1' => 'Да', '0' => 'Нет']],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'camera_serial', 'thermal_serial', 'qty', 'flashed_with_day', 'fault_code'],
    ],

    // =====================================================
    // Прошивка роутеров
    // =====================================================
    'router_firmware' => [
        'title' => 'Прошивка роутеров',
        'model' => RouterFirmwareRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            // MAC, модель и прошивку присылает флешер (POST station/router-flash): один роутер — одна запись.
            // Вручную можно, как раньше, записать только количество за день
            'mac_address' => ['label' => 'MAC', 'type' => 'text', 'seen' => true,
                'rules' => ['nullable', 'regex:/^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$/'],
                'hint' => 'Например 02:00:00:00:00:01',
                'messages' => ['regex' => 'MAC: шесть пар знаков через двоеточие.']],
            'router_model' => ['label' => 'Модель', 'type' => 'text', 'rules' => 'nullable|string|max:120'],
            'firmware' => ['label' => 'Версия прошивки', 'type' => 'text', 'rules' => 'nullable|string|max:120'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1', 'default' => 1],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'mac_address', 'router_model', 'firmware', 'qty', 'fault_code'],
    ],

    // =====================================================
    // Датчик скорости
    // =====================================================
    'speed_sensor' => [
        'title' => 'Датчик скорости',
        'model' => SpeedSensorRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'serial_number' => ['label' => 'Серийный номер', 'type' => 'text', 'rules' => 'required|string|max:120', 'seen' => true],
            'is_working' => ['label' => 'Рабочий', 'type' => 'select', 'rules' => 'required',
                'options' => ['Да', 'Нет']],
            'runs_count' => ['label' => 'Кол-во прогонов', 'type' => 'number', 'rules' => 'required|integer|min:1',
                'default' => 3],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'health_fields' => ['is_working'],
        'health_good_values' => ['Да'],
        'fault_sets' => ['is_working' => 'Нет'],   // указан код неисправности — «Рабочий: Нет»
        'list_columns' => ['record_date', 'serial_number', 'is_working', 'runs_count', 'fault_code'],
    ],

    // =====================================================
    // Проверка винтов
    // =====================================================
    'screw_check' => [
        'title' => 'Проверка винтов',
        'model' => ScrewCheckRecord::class,
        'policy' => RecordPolicy::class,
        'fields' => array_merge([
            'record_date' => ['label' => 'Дата', 'type' => 'date', 'rules' => 'required|date'],
            'qty' => ['label' => 'Кол-во за день', 'type' => 'number', 'rules' => 'required|integer|min:1'],
        ], $workers, [
            'notes' => ['label' => 'Примечание', 'type' => 'textarea', 'rules' => 'nullable|string'],
        ], $faultCode),
        'list_columns' => ['record_date', 'qty', 'fault_code'],
    ],

];

// Участок каждой вкладки (slug из таблицы sections). Вкладки без явного
// 'section' относятся к участку испытаний. Для нового участка добавьте
// вкладки с 'section' => '<slug участка>'.
foreach ($map as $slug => $cfg) {
    $map[$slug]['section'] ??= 'ispytaniya';
    // Код неисправности = «Внимание» + «Неисправен» (App\Support\RecordHealth).
    // Кроме ПГП (борт с кодом может быть уже сдан) и исследований (свой статус ремонта)
    $map[$slug]['fault_marks'] ??= ! in_array($slug, ['pgp', 'research'], true);
}

// Категории исследований: все узлы (вкладки) того же участка. Свой вариант можно вписать в поле.
$researchNodes = array_values(array_map(
    fn ($cfg) => $cfg['title'],
    array_filter($map, fn ($cfg, $slug) => $slug !== 'research' && $cfg['section'] === $map['research']['section'], ARRAY_FILTER_USE_BOTH)
));
$map['research']['fields']['category']['options'] = $researchNodes;

return [
    'map' => $map,
];
