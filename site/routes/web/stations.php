<?php

// Блок «Станции и флешеры»: ключи станций, лицензии и профиль модулей связи,
// профиль прошивки камер, прошивки и их категории.

use App\Http\Controllers\CameraProfileController;
use App\Http\Controllers\CommLicenseController;
use App\Http\Controllers\CommProfileController;
use App\Http\Controllers\FirmwareCategoryController;
use App\Http\Controllers\FirmwareController;
use App\Http\Controllers\StationKeyController;
use Illuminate\Support\Facades\Route;

Route::middleware(['auth', 'role:admin'])->group(function () {
    // Лицензии модулей связи (партии .dat + .xlsx) — их скачивает MANET Flasher
    Route::get('/comm-licenses', [CommLicenseController::class, 'index'])->name('comm-licenses.index');
    Route::post('/comm-licenses', [CommLicenseController::class, 'store'])->name('comm-licenses.store');
    Route::get('/comm-licenses/{batch}/{file}', [CommLicenseController::class, 'download'])->name('comm-licenses.download');
    Route::delete('/comm-licenses/{batch}', [CommLicenseController::class, 'destroy'])->name('comm-licenses.destroy');
    Route::post('/comm-licenses-folder', [CommLicenseController::class, 'storeFolder'])->name('comm-licenses.folder');
    // Профиль прошивки модулей связи: значения инструкции и бэкапы .msconf
    Route::get('/comm-profile', [CommProfileController::class, 'index'])->name('comm-profile.index');
    Route::post('/comm-profile/params', [CommProfileController::class, 'saveParams'])->name('comm-profile.params');
    Route::post('/comm-profile/msconf', [CommProfileController::class, 'uploadMsconf'])->name('comm-profile.msconf.upload');
    Route::post('/comm-profile/msconf/{name}/activate', [CommProfileController::class, 'activate'])->name('comm-profile.msconf.activate');
    Route::get('/comm-profile/msconf/{name}', [CommProfileController::class, 'download'])->name('comm-profile.msconf.download');
    Route::delete('/comm-profile/msconf/{name}', [CommProfileController::class, 'destroy'])->name('comm-profile.msconf.destroy');
    // Станции: свой ключ X-Station-Key у каждого рабочего места флешеров (выдать / перевыпустить / отозвать)
    Route::get('/stations', [StationKeyController::class, 'index'])->name('stations.index');
    Route::post('/stations/camera-trainer', [StationKeyController::class, 'trainer'])->name('stations.trainer');
    Route::post('/stations', [StationKeyController::class, 'store'])->middleware('throttle:20,1')->name('stations.store');
    Route::post('/stations/{station}/rotate', [StationKeyController::class, 'rotate'])->middleware('throttle:20,1')->name('stations.rotate');
    Route::post('/stations/{station}/revoke', [StationKeyController::class, 'revoke'])->name('stations.revoke');

    // Профиль прошивки камер: прошивки дневной камеры и тепловизора, конфигурация, параметры — их скачивает флешер камер
    Route::get('/camera-profile', [CameraProfileController::class, 'index'])->name('camera-profile.index');
    Route::post('/camera-profile/params', [CameraProfileController::class, 'saveParams'])->name('camera-profile.params');
    Route::post('/camera-profile/{kind}', [CameraProfileController::class, 'upload'])->where('kind', 'day_fw|thermal_fw|day_cfg')->name('camera-profile.upload');
    Route::post('/camera-profile/{kind}/{name}/activate', [CameraProfileController::class, 'activate'])->where('kind', 'day_fw|thermal_fw|day_cfg')->name('camera-profile.activate');
    Route::get('/camera-profile/{kind}/{name}', [CameraProfileController::class, 'download'])->where('kind', 'day_fw|thermal_fw|day_cfg')->name('camera-profile.download');
    Route::delete('/camera-profile/{kind}/{name}', [CameraProfileController::class, 'destroy'])->where('kind', 'day_fw|thermal_fw|day_cfg')->name('camera-profile.destroy');

    Route::get('/firmware/categories', [FirmwareCategoryController::class, 'index'])->middleware('section.feature:firmware')->name('firmware.categories.index');
    Route::post('/firmware/categories', [FirmwareCategoryController::class, 'store'])->middleware('section.feature:firmware')->name('firmware.categories.store');
    Route::delete('/firmware/categories/{category}', [FirmwareCategoryController::class, 'destroy'])->middleware('section.feature:firmware')->name('firmware.categories.destroy');
});

// Мастер и Админ: убран 'workers' для действий с контентом
Route::middleware(['auth', 'role:admin,master'])->group(function () {
    Route::get('/firmware/create', [FirmwareController::class, 'create'])->middleware('section.feature:firmware')->name('firmware.create');
    Route::post('/firmware', [FirmwareController::class, 'store'])->middleware('section.feature:firmware')->name('firmware.store');
    Route::patch('/firmware/{version}/status', [FirmwareController::class, 'status'])->middleware('section.feature:firmware')->name('firmware.status');
    Route::delete('/firmware/{version}', [FirmwareController::class, 'destroy'])->middleware('section.feature:firmware')->name('firmware.destroy');
});

Route::middleware(['auth', 'workers'])->group(function () {
    Route::get('/firmware', [FirmwareController::class, 'index'])->middleware('section.feature:firmware')->name('firmware.index');
    Route::get('/firmware/{version}/download', [FirmwareController::class, 'download'])->middleware('section.feature:firmware')->name('firmware.download');
});
