<?php

namespace App\Http\Controllers;

use App\Http\Middleware\StationKey;
use App\Models\AuditLog;
use App\Models\Setting;
use App\Models\Station;
use Illuminate\Http\RedirectResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Cache;

/** Администрирование → «Станции»: свой ключ X-Station-Key у каждого рабочего места флешеров. */
class StationKeyController extends Controller
{
    public function index()
    {
        return view('stations.index', [
            'stations' => Station::orderByRaw('revoked_at is not null')->orderBy('name')->get(),
            'trainerId' => (int) Setting::get('camera.trainer_station', CameraTrainingController::DEFAULT_TRAINER),
            'trainerPc' => CameraTrainingController::TRAINER_PC,
            'legacyOn' => (string) config('services.stations.key') !== '',
            'legacyUsed' => Cache::get(StationKey::LEGACY_USED),
            'history' => AuditLog::where('area', 'stations')->latest('id')->limit(30)->get(),
        ]);
    }

    public function trainer(Request $request): RedirectResponse
    {
        $data = $request->validate(['station_id' => ['required', 'integer', 'min:-1']]);
        $id = (int) $data['station_id'];
        $station = $id > 0 ? Station::whereNull('revoked_at')->findOrFail($id) : null;
        Setting::set('camera.trainer_station', $id);
        $message = 'Тренер камер: '.($id === CameraTrainingController::DEFAULT_TRAINER
            ? CameraTrainingController::TRAINER_PC : ($station?->name ?? 'не назначен'));
        AuditLog::write('stations', 'updated', $message);

        return back()->with('status', $message);
    }

    public function store(Request $r)
    {
        $data = $r->validate(['name' => ['required', 'string', 'max:100', 'unique:stations,name']],
            ['name.unique' => 'Станция с таким названием уже есть']);
        [$key, $fields] = Station::newKey();
        $station = Station::create(['name' => trim($data['name'])] + $fields);
        AuditLog::write('stations', 'created', "Станция «{$station->name}»: выдан ключ …{$station->key_hint}",
            ['subject_type' => 'station', 'section_id' => null]);

        return back()->with('new_key', ['name' => $station->name, 'key' => $key]);
    }

    public function rotate(Station $station)
    {
        [$key, $fields] = Station::newKey();
        $old = $station->key_hint;
        $station->forceFill($fields + ['revoked_at' => null])->save();
        AuditLog::write('stations', 'updated', "Станция «{$station->name}»: новый ключ …{$station->key_hint} (старый …{$old} больше не действует)",
            ['subject_type' => 'station', 'section_id' => null]);

        return back()->with('new_key', ['name' => $station->name, 'key' => $key]);
    }

    public function revoke(Station $station)
    {
        if ($station->isActive()) {
            $station->forceFill(['revoked_at' => now()])->save();
            AuditLog::write('stations', 'deleted', "Станция «{$station->name}»: ключ …{$station->key_hint} отозван",
                ['subject_type' => 'station', 'section_id' => null]);
        }

        return back()->with('status', "Ключ станции «{$station->name}» отозван — её флешеры больше не получат данные");
    }
}
