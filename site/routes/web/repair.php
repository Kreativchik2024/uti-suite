<?php

// Блок «Ремонт и брак»: пометки технолога и исследования по записи, журнал брака,
// справочники узлов ремонта и кодов неисправностей.

use App\Http\Controllers\DefectBoardController;
use App\Http\Controllers\FaultCodeController;
use App\Http\Controllers\RecordReviewController;
use App\Http\Controllers\RepairItemController;
use App\Http\Controllers\RepairOutcomeController;
use Illuminate\Support\Facades\Route;

Route::middleware(['auth', 'workers'])->group(function () {
    Route::get('/repair-outcomes', RepairOutcomeController::class)
        ->middleware('role:admin,master,technologist,repair')->name('repair-outcomes.index');
    // Пометка технолога ПГП — только группа «Технолог»
    Route::patch('/records/{sheet}/{id}/tech', [RecordReviewController::class, 'tech'])->middleware('role:technologist')->name('records.tech');
    // Исследования: статус кнопками — ремонтник (и мастер, админ); комментарии — все
    Route::post('/records/{sheet}/{id}/start-research', [RecordReviewController::class, 'startResearch'])->middleware('throttle:30,1')->name('records.startResearch');
    Route::patch('/records/{sheet}/{id}/research-status', [RecordReviewController::class, 'researchStatus'])->middleware('role:repair,master,admin')->name('records.researchStatus');
    // Ремонт / замена и узел — ремонтник (мастер, админ); акт на замену — технолог (мастер, админ)
    Route::patch('/records/{sheet}/{id}/research-repair', [RecordReviewController::class, 'researchRepair'])->middleware('role:repair,master,admin')->name('records.researchRepair');
    // Отмена последнего сохранения ремонта или статуса (в течение пары минут, тем же пользователем)
    Route::post('/records/{sheet}/{id}/research-undo', [RecordReviewController::class, 'researchUndo'])->middleware('role:repair,master,admin')->name('records.researchUndo');
    Route::patch('/records/{sheet}/{id}/research-act', [RecordReviewController::class, 'researchAct'])->middleware('role:technologist,master,admin')->name('records.researchAct');
    Route::post('/records/{sheet}/{id}/comments', [RecordReviewController::class, 'comment'])->middleware('throttle:30,1')->name('records.comment');
});

// Журнал брака (бракованные борта ПГП) и его статистика: мастер, технолог и администратор
Route::middleware(['auth', 'workers', 'role:admin,master,technologist'])->controller(DefectBoardController::class)->group(function () {
    Route::get('/defect-boards', 'index')->name('defect-boards.index');
    Route::get('/defect-boards/export', 'export')->middleware('throttle:10,1')->name('defect-boards.export');
    Route::post('/defect-boards/{defectBoard}/scrap', 'scrap')->middleware('throttle:30,1')->name('defect-boards.scrap');
    Route::post('/defect-boards/{defectBoard}/restore', 'restore')->middleware('throttle:30,1')->name('defect-boards.restore');
});

Route::middleware(['auth', 'role:admin'])->group(function () {
    // Свои варианты узлов для «Ремонт / Замена» — проверка администратором
    Route::get('/repair-items', [RepairItemController::class, 'index'])->name('repair-items.index');
    Route::patch('/repair-items/{repairItem}/approve', [RepairItemController::class, 'approve'])->name('repair-items.approve');
    Route::delete('/repair-items/{repairItem}', [RepairItemController::class, 'reject'])->name('repair-items.reject');

    // Справочник кодов неисправностей
    Route::get('/fault-codes', [FaultCodeController::class, 'index'])->name('fault-codes.index');
    Route::post('/fault-codes', [FaultCodeController::class, 'store'])->name('fault-codes.store');
    Route::get('/fault-codes/template', [FaultCodeController::class, 'template'])->name('fault-codes.template');
    Route::get('/fault-codes/export', [FaultCodeController::class, 'export'])->middleware('throttle:10,1')->name('fault-codes.export');
    Route::post('/fault-codes/wipe', [FaultCodeController::class, 'wipe'])->name('fault-codes.wipe');
    Route::post('/fault-codes/move', [FaultCodeController::class, 'move'])->name('fault-codes.move');
    Route::get('/fault-code-groups/{group}/next', [FaultCodeController::class, 'next'])->name('fault-codes.groups.next');
    Route::post('/fault-codes/import', [FaultCodeController::class, 'import'])->middleware('throttle:10,1')->name('fault-codes.import');
    Route::patch('/fault-codes/{faultCode}', [FaultCodeController::class, 'update'])->name('fault-codes.update');
    Route::patch('/fault-codes/{faultCode}/approve', [FaultCodeController::class, 'approve'])->name('fault-codes.approve');
    Route::post('/fault-codes/{faultCode}/merge', [FaultCodeController::class, 'merge'])->name('fault-codes.merge');
    Route::post('/fault-code-groups', [FaultCodeController::class, 'storeGroup'])->name('fault-codes.groups.store');
    Route::patch('/fault-code-groups/{group}', [FaultCodeController::class, 'updateGroup'])->name('fault-codes.groups.update');
    Route::delete('/fault-code-groups/{group}', [FaultCodeController::class, 'destroyGroup'])->name('fault-codes.groups.destroy');
    Route::delete('/fault-codes/{faultCode}', [FaultCodeController::class, 'destroy'])->name('fault-codes.destroy');
});
