<?php

// Блок «Рабочее место и ПИН»: выбор рабочего места, проверка ПИН исполнителя,
// онлайн-присутствие исполнителей, профиль пользователя.

use App\Http\Controllers\ProfileController;
use App\Http\Controllers\RecordController;
use App\Http\Controllers\WorkerSessionController;
use App\Http\Controllers\WorkstationController;
use Illuminate\Support\Facades\Route;

Route::middleware('auth')->group(function () {
    Route::get('/workstation/select',  [WorkstationController::class, 'show'])->name('workstation.show');
    Route::post('/workstation/select', [WorkstationController::class, 'store'])->name('workstation.store');
    Route::post('/workstation/skip',   [WorkstationController::class, 'skip'])->name('workstation.skip');
    Route::post('/workstation/clear',  [WorkstationController::class, 'clear'])->name('workstation.clear');

    // PIN-проверки: доступны и до workers (на /workstation/select)
    // Ограничение попыток: защита ПИН (4–6 цифр) от перебора
    Route::post('/records-pin-check',  [RecordController::class, 'checkEmployeePin'])
        ->middleware('throttle:pin')
        ->name('records.pinCheck');

    // Онлайн-присутствие исполнителей
    Route::post('/worker-sessions/heartbeat', [WorkerSessionController::class, 'heartbeat'])->name('worker-sessions.heartbeat');
    Route::get('/worker-sessions/occupied',   [WorkerSessionController::class, 'occupied'])->name('worker-sessions.occupied');
    Route::post('/worker-sessions/claim',     [WorkerSessionController::class, 'claim'])->name('worker-sessions.claim');
    Route::post('/worker-sessions/release',   [WorkerSessionController::class, 'release'])->name('worker-sessions.release');
});

Route::middleware('auth')->group(function () {
    Route::get('/profile',      [ProfileController::class, 'edit'])->name('profile.edit');
    Route::patch('/profile',    [ProfileController::class, 'update'])->name('profile.update');
    Route::post('/profile/pin', [ProfileController::class, 'updatePin'])->name('profile.pin');
    Route::delete('/profile',   [ProfileController::class, 'destroy'])->name('profile.destroy');
});
