<?php

/**
 * @author Смирнов Александр
 */

use App\Http\Controllers\CameraTrainingController;
use App\Http\Controllers\ClientErrorController;
use App\Http\Controllers\FlasherCounterController;
use App\Http\Controllers\FlasherShiftController;
use App\Http\Controllers\LicenseAdminController;
use App\Http\Controllers\LicenseController;
use App\Http\Controllers\MiniPcReferenceController;
use App\Http\Controllers\StationController;
use App\Http\Controllers\UpdateController;
use App\Http\Middleware\AdminOnly;
use App\Http\Middleware\LicenseTokenForUpdates;
use App\Http\Middleware\StationKey;
use Illuminate\Support\Facades\Route;

// Программы на рабочих станциях: флешер камер, считыватель номера камеры, флешер модулей связи.
Route::prefix('station')->middleware([StationKey::class, 'throttle:120,1'])->group(function () {
    Route::get('/ping', [StationController::class, 'ping']);
    Route::get('/employees', [StationController::class, 'employees']);
    Route::post('/verify', [StationController::class, 'verify']);
    Route::get('/fault-codes', [StationController::class, 'faultCodes']);
    Route::get('/camera/{serial}', [StationController::class, 'camera'])->where('serial', '[A-Za-z0-9._-]{1,120}');
    Route::get('/seen', [StationController::class, 'seen']);              // «уже был на проверке»
    Route::post('/camera-flash', [StationController::class, 'cameraFlash']);
    Route::post('/camera-bracket', [StationController::class, 'cameraBracket']);
    Route::post('/comm-module-flash', [StationController::class, 'commModuleFlash']);   // MANET Flasher
    Route::post('/router-flash', [StationController::class, 'routerFlash']);       // раздел «Роутер»
    Route::post('/minipc-flash', [StationController::class, 'miniPcFlash']);
    Route::get('/minipc-references', [MiniPcReferenceController::class, 'index']);
    Route::post('/minipc-references', [MiniPcReferenceController::class, 'store']);
    Route::get('/minipc-references/{fingerprint}', [MiniPcReferenceController::class, 'show'])
        ->where('fingerprint', '[a-f0-9]{64}');
    Route::get('/comm-licenses', [StationController::class, 'commLicenses']);       // список лицензий
    Route::get('/comm-licenses/download', [StationController::class, 'commLicenseFile']);    // ?path=партия/файл
    Route::get('/comm-profile', [StationController::class, 'commProfile']);        // параметры + рабочий .msconf
    Route::get('/comm-profile/msconf', [StationController::class, 'commProfileMsconf']); // скачать рабочий .msconf
    Route::get('/camera-profile', [StationController::class, 'cameraProfile']);      // флешер камер: параметры + файлы
    Route::get('/camera-profile/file/{kind}', [StationController::class, 'cameraProfileFile'])
        ->where('kind', 'day_fw|thermal_fw|day_cfg');                                         // скачать рабочий файл
});

Route::post('station/camera-training', CameraTrainingController::class)
    ->middleware([StationKey::class, 'throttle:600,1,training:']);

// Лицензии «УТИ Флешер» и обновления программы. Без ключа станции: защита — подписанный ключ лицензии
// (привязан к ПК) и подпись архива обновления (ключ релизов у владельца).
Route::prefix('station')->middleware(['throttle:120,1'])->group(function () {
    Route::post('/license/activate', [LicenseController::class, 'activate']);
    Route::post('/license/check', [LicenseController::class, 'check']);
    Route::post('/counters', [FlasherCounterController::class, 'report']);   // общий счётчик копий
    Route::post('/shift', [FlasherShiftController::class, 'report']);     // «Итог смены» всех копий
    Route::post('/client-errors', [ClientErrorController::class, 'report']);      // ошибки флешеров
    // Обновления — для копий с действующей лицензией (токен как в /counters; пока мягкий режим — см. config/uti.php)
    Route::middleware(LicenseTokenForUpdates::class)->group(function () {
        Route::get('/update/manifest', [UpdateController::class, 'manifest']);
        Route::get('/update/package/{version}', [UpdateController::class, 'package'])->where('version', '\d+(\.\d+)*');
    });
});

// Администратор (X-Admin-Token, иначе 404).
Route::prefix('admin')->middleware([AdminOnly::class])->group(function () {
    Route::get('/licenses', [LicenseAdminController::class, 'index']);
    Route::post('/licenses', [LicenseAdminController::class, 'store']);
    Route::post('/licenses/{serial}/revoke', [LicenseAdminController::class, 'revoke'])->where('serial', '\d+');
    Route::post('/licenses/{serial}/restore', [LicenseAdminController::class, 'restore'])->where('serial', '\d+');
    Route::post('/release', [UpdateController::class, 'upload']);
});
