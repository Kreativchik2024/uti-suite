<?php

namespace App\Models;

use App\Services\SectionContext;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

/**
 * Запись журнала действий. Создаётся только через AuditLog::write().
 * Записи журнала не изменяются и не удаляются из интерфейса (только очистка по сроку).
 */
class AuditLog extends Model
{
    public const UPDATED_AT = null;

    /** Сколько дней хранить журнал (команда audit:prune). */
    public const RETENTION_DAYS = 365;

    public const AREAS = [
        'records'   => 'Записи учёта',
        'users'     => 'Пользователи',
        'employees' => 'Сотрудники',
        'sections'  => 'Участки',
        'news'      => 'Новости',
        'firmware'  => 'Прошивки',
        'profile'   => 'Профиль',
        'auth'      => 'Вход в систему',
        'chat'      => 'Чат',
        'system'    => 'Обслуживание',
        'fault_codes' => 'Коды неисправностей',
        'field_prefills' => 'Заготовки полей',
        'comm_profile' => 'Профиль модулей связи',
        'camera_profile' => 'Профиль камер',
        'stations' => 'Ключи станций',
        'defect_boards' => 'Журнал брака',
        'norms' => 'Нормы за смену',
    ];

    public const ACTIONS = [
        'created'      => 'создано',
        'updated'      => 'изменено',
        'deleted'      => 'удалено',
        'login'        => 'вход',
        'login_failed' => 'неудачный вход',
        'pin_failed'   => 'неверный ПИН',
        'logout'       => 'выход',
        'role'         => 'смена роли',
        'approved'     => 'активирован',
        'deactivated'  => 'деактивирован',
        'merged'       => 'объединено',
        'unmerged'     => 'восстановлено',
        'password'     => 'сброс пароля',
        'pin'          => 'ПИН',
        'sections'     => 'участки',
        'imported'     => 'импорт',
        'status'       => 'смена статуса',
        'two_factor'   => 'двухфакторная защита',
        'pinned'       => 'закреплено',
        'run'          => 'запуск',
        'download'     => 'скачивание',
        'unpinned'     => 'откреплено',
    ];

    /** Поля, значения которых в журнал не пишутся. */
    private const SECRET_FIELDS = ['password', 'pin_hash', 'remember_token', 'session_id', 'two_factor_secret', 'two_factor_recovery_codes'];

    protected $guarded = ['*'];

    protected function casts(): array
    {
        return ['changes' => 'array', 'created_at' => 'datetime'];
    }

    public function user(): BelongsTo
    {
        return $this->belongsTo(User::class);
    }

    public function section(): BelongsTo
    {
        return $this->belongsTo(Section::class);
    }

    /**
     * Записать действие текущего пользователя.
     *
     * @param  array{subject_type?:string, subject_id?:int, section_id?:int, changes?:array, user?:User}  $opt
     */
    public static function write(string $area, string $action, string $summary, array $opt = []): void
    {
        $user = $opt['user'] ?? auth()->user();
        $request = app()->runningInConsole() && ! app()->runningUnitTests() ? null : request();

        $sectionId = $opt['section_id'] ?? null;
        if ($sectionId === null && ! array_key_exists('section_id', $opt) && $user) {
            $sectionId = app(SectionContext::class)->current()?->id;
        }

        (new static)->forceFill([
            'user_id'      => $user?->id,
            'user_name'    => $user?->name ?? (app()->runningInConsole() ? 'система' : 'гость'),
            'area'         => $area,
            'action'       => $action,
            'subject_type' => $opt['subject_type'] ?? null,
            'subject_id'   => $opt['subject_id'] ?? null,
            'section_id'   => $sectionId,
            'summary'      => mb_strimwidth($summary, 0, 255, '…'),
            'changes'      => isset($opt['changes']) ? self::clean($opt['changes']) : null,
            'ip'           => $request?->ip(),
        ])->save();
    }

    /** Убирает секреты и слишком длинные значения. */
    private static function clean(array $changes): ?array
    {
        $out = [];
        foreach ($changes as $field => $pair) {
            if (in_array($field, self::SECRET_FIELDS, true)) {
                $out[$field] = ['•••', '•••'];
                continue;
            }
            $out[$field] = array_map(fn ($v) => is_string($v) ? mb_strimwidth($v, 0, 300, '…') : $v, (array) $pair);
        }

        return $out ?: null;
    }

    public function actionLabel(): string
    {
        return self::ACTIONS[$this->action] ?? $this->action;
    }

    /**
     * Куда ведёт ссылка «открыть» в журнале: [вкладка, id записи] или null.
     * Ремонт/статус исследования пишутся с subject_type = 'record' — это исследование (вкладка research).
     */
    public function openTarget(): ?array
    {
        if ($this->area === 'research' && $this->subject_type === 'record' && $this->subject_id) {
            return ['research', (int) $this->subject_id];
        }
        if ($this->area === 'records' && $this->subject_type && $this->subject_id) {
            return [$this->subject_type, (int) $this->subject_id];
        }

        return null;
    }

    /** Запись вкладки ещё существует (для ссылки «открыть»). */
    public function isLiveRecord(): bool
    {
        $target = $this->openTarget();
        if (! $target) return false;
        $cfg = config("sheets.map.{$target[0]}");
        return ! empty($cfg['model']) && $cfg['model']::query()->whereKey($target[1])->exists();
    }

    /** Журнальная запись «удалено» по этой записи вкладки — её снимок (если запись удалена). */
    public function snapshotLog(): ?self
    {
        if ($this->area !== 'records' || ! $this->subject_type || ! $this->subject_id) return null;
        if ($this->action === 'deleted') return $this;

        return self::where('area', 'records')->where('action', 'deleted')
            ->where('subject_type', $this->subject_type)->where('subject_id', $this->subject_id)
            ->orderByDesc('id')->first();
    }

    public function areaLabel(): string
    {
        return self::AREAS[$this->area] ?? $this->area;
    }
}
