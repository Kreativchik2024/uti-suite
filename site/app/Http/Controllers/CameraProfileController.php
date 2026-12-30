<?php

namespace App\Http\Controllers;

use App\Services\CameraProfile;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\Storage;

/** Администратор: профиль прошивки камер — прошивки дневной камеры и тепловизора, конфигурация, параметры. */
class CameraProfileController extends Controller
{
    public function __construct(private CameraProfile $profile) {}

    public function index()
    {
        $files = [];
        foreach (array_keys(CameraProfile::FILES) as $kind) $files[$kind] = $this->profile->files($kind);

        return view('camera-profile.index', [
            'kinds'    => CameraProfile::FILES,
            'files'    => $files,
            'groups'   => CameraProfile::PARAMS,
            'settings' => $this->profile->settings(),
            'history'  => \App\Models\AuditLog::where('area', 'camera_profile')->orderByDesc('id')->limit(30)->get(),
            'labels'   => ['camera_profile' => CameraProfile::labels()],
            'limit_mb' => self::uploadLimitMb(),
        ]);
    }

    /** Сколько МБ пропустит PHP (upload_max_filesize / post_max_size) — показываем рядом с кнопкой загрузки. */
    private static function uploadLimitMb(): int
    {
        $mb = function (string $v): int {
            $n = (int) $v;
            return match (strtolower(substr(trim($v), -1))) { 'g' => $n * 1024, 'k' => intdiv($n, 1024), 'm' => $n, default => intdiv($n, 1048576) };
        };

        return min($mb((string) ini_get('upload_max_filesize')), $mb((string) ini_get('post_max_size')));
    }

    public function saveParams(Request $r)
    {
        $rules = [];
        foreach (CameraProfile::flatParams() as $k => $p) {
            $rules[$k] = match ($p['type']) {
                'bool' => ['nullable', 'boolean'],
                'int'  => ['required', 'integer', 'min:0', 'max:100000'],
                'num'  => ['required', 'numeric', 'min:0', 'max:100000'],
                default => ['nullable', 'string', 'max:200'],
            };
        }
        foreach (['old_ip', 'new_ip', 'new_gw'] as $k) $rules[$k] = ['required', 'ip'];
        $rules['zoom_speed'] = ['required', 'integer', 'min:1', 'max:8'];
        $data = $r->validate($rules);
        $this->profile->saveParams($data, Auth::user()?->name);

        return back()->with('status', 'Параметры сохранены — флешеры возьмут их при следующей синхронизации профиля');
    }

    public function upload(Request $r, string $kind)
    {
        $k = CameraProfile::kind($kind);
        $r->validate(['file' => ['required', 'file', 'max:' . ($k['max_mb'] * 1024)]],
                     ['file.uploaded' => 'Файл не загрузился: он больше лимита сервера (upload_max_filesize / post_max_size)']);
        try {
            $name = $this->profile->store($kind, $r->file('file'), $r->boolean('make_active'), Auth::user()?->name);
        } catch (\InvalidArgumentException $e) {
            return back()->withErrors(['file' => $e->getMessage()]);
        }

        return back()->with('status', "{$k['label']}: файл {$name} загружен");
    }

    public function activate(string $kind, string $name)
    {
        $this->profile->activate($kind, $name, Auth::user()?->name);

        return back()->with('status', CameraProfile::kind($kind)['label'] . ": рабочий {$name}");
    }

    public function download(string $kind, string $name)
    {
        $path = $this->profile->path($kind, $name);
        abort_unless($path, 404);

        return Storage::disk('local')->download($path, basename($path));
    }

    public function destroy(string $kind, string $name)
    {
        $this->profile->delete($kind, $name, Auth::user()?->name);

        return back()->with('status', "Файл {$name} удалён");
    }
}
