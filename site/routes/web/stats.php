<?php

// Блок «Статистика»: общая статистика, зоны, отчёты мастера и «своя смена».

use App\Http\Controllers\ReportController;
use App\Http\Controllers\StatsController;
use App\Http\Controllers\StatsZoneController;
use Illuminate\Support\Facades\Route;

Route::middleware(['auth', 'workers'])->group(function () {
    // Отчёты мастера: смена и анализ брака (по текущему участку)
    Route::get('/reports/shift',   [ReportController::class, 'shift'])->middleware('role:admin,master')->name('reports.shift');
    Route::get('/reports/shift/records', [ReportController::class, 'shiftRecords'])->middleware('role:admin,master')->name('reports.shift.records');
    // Своя смена — любой вошедший пользователь, только записи, где он исполнитель
    Route::get('/reports/my-shift',         [ReportController::class, 'myShift'])->name('reports.my-shift');
    Route::get('/reports/my-shift/records', [ReportController::class, 'myShiftRecords'])->name('reports.my-shift.records');
    Route::get('/reports/defects', [ReportController::class, 'defects'])->middleware('role:admin,master')->name('reports.defects');

    Route::get('/stats',                [StatsController::class, 'index'])->name('stats.index');
    Route::get('/stats/export',         [StatsController::class, 'export'])->middleware('throttle:10,1')->name('stats.export');
    Route::get('/stats/records',        [StatsController::class, 'records'])->name('stats.records');
    Route::get('/stats/records/export', [StatsController::class, 'recordsExport'])->middleware('throttle:10,1')->name('stats.records.export');
    Route::post('/stats/filters',       [StatsController::class, 'saveFilters'])->middleware('throttle:120,1')->name('stats.saveFilters');
    Route::get('/stats/zone1',          [StatsZoneController::class, 'zone1'])->name('stats.zone1');
    Route::get('/stats/zone2',          [StatsZoneController::class, 'zone2'])->name('stats.zone2');
    Route::get('/stats/zone2-chart',    [StatsZoneController::class, 'zone2Chart'])->name('stats.zone2Chart');
    Route::get('/stats/zone2-worker',   [StatsZoneController::class, 'zone2Worker'])->name('stats.zone2Worker');
    Route::get('/stats/zone3',          [StatsZoneController::class, 'zone3'])->name('stats.zone3');
    Route::get('/stats/zone4',          [StatsZoneController::class, 'zone4'])->name('stats.zone4');
    Route::get('/stats/zone4-records',  [StatsZoneController::class, 'zone4Records'])->name('stats.zone4Records');
    Route::get('/stats/zone5',          [StatsZoneController::class, 'zone5'])->name('stats.zone5');
    Route::get('/stats/zone5-chart',    [StatsZoneController::class, 'zone5Chart'])->name('stats.zone5Chart');
    Route::get('/stats/zone6',          [StatsZoneController::class, 'zone6'])->name('stats.zone6');
    Route::get('/stats/zone7',          [StatsZoneController::class, 'zone7'])->name('stats.zone7');
    // Технологи: только мастер, технолог и администратор
    Route::get('/stats/zone8',          [StatsZoneController::class, 'zone8'])->middleware('role:admin,master,technologist')->name('stats.zone8');
});
