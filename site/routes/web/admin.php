<?php

// Блок «Админка»: пользователи, сотрудники, участки, журнал действий, заготовки полей, система.
// Админские разделы без 'workers', чтобы не блокировались при входе.

use App\Http\Controllers\AuditController;
use App\Http\Controllers\EmployeeController;
use App\Http\Controllers\FieldPrefillController;
use App\Http\Controllers\SectionController;
use App\Http\Controllers\SystemController;
use App\Http\Controllers\UserController;
use Illuminate\Support\Facades\Route;

// Список сотрудников: админ — полный доступ, мастер — только просмотр (исполнителям закрыт)
Route::get('/employees', [EmployeeController::class, 'index'])
    ->middleware(['auth', 'role:admin,master'])->name('employees.index');

Route::middleware(['auth', 'role:admin'])->group(function () {
    Route::get('/users',                     [UserController::class, 'index'])->name('users.index');
    Route::patch('/users/{user}/approve',    [UserController::class, 'approve'])->name('users.approve');
    Route::patch('/users/{user}/deactivate', [UserController::class, 'deactivate'])->name('users.deactivate');
    Route::patch('/users/{user}/password',   [UserController::class, 'resetPassword'])->name('users.password');
    Route::patch('/users/{user}/pin',        [UserController::class, 'resetPin'])->name('users.pin');
    Route::delete('/users/{user}',           [UserController::class, 'destroy'])->name('users.destroy');

    Route::get('/employees/export',   [EmployeeController::class, 'export'])->middleware('throttle:10,1')->name('employees.export');
    Route::get('/employees/template', [EmployeeController::class, 'template'])->name('employees.template');
    Route::get('/employees/import',   [EmployeeController::class, 'importForm'])->name('employees.importForm');
    Route::post('/employees/import',  [EmployeeController::class, 'import'])->name('employees.import');

    Route::get('/employees/create',          [EmployeeController::class, 'create'])->name('employees.create');
    Route::post('/employees',                [EmployeeController::class, 'store'])->name('employees.store');
    Route::get('/employees/{employee}/edit', [EmployeeController::class, 'edit'])->name('employees.edit');
    Route::put('/employees/{employee}',      [EmployeeController::class, 'update'])->name('employees.update');
    Route::delete('/employees/{employee}',   [EmployeeController::class, 'destroy'])->name('employees.destroy');

    Route::get('/audit', [AuditController::class, 'index'])->name('audit.index');
    Route::get('/audit/{log}/snapshot', [AuditController::class, 'snapshot'])->name('audit.snapshot');

    // Заготовки полей (ПГП): текст, который уже стоит в пустом поле формы
    Route::get('/field-prefills',         [FieldPrefillController::class, 'index'])->name('field-prefills.index');
    Route::put('/field-prefills/{sheet}', [FieldPrefillController::class, 'save'])->name('field-prefills.save');

    Route::get('/system', [SystemController::class, 'index'])->name('system.index');
    Route::get('/system/status', [SystemController::class, 'status'])->name('system.status');
    Route::get('/system/metrics', [SystemController::class, 'metrics'])->middleware('throttle:60,1')->name('system.metrics');
    Route::get('/system/errors', [SystemController::class, 'errors'])->name('system.errors');
    Route::get('/system/client-errors', [\App\Http\Controllers\ClientErrorController::class, 'index'])->name('system.client-errors');
    Route::post('/system/run/{task}', [SystemController::class, 'run'])->middleware('throttle:10,1')->name('system.run');
    Route::get('/system/backup/download', [SystemController::class, 'downloadBackup'])->middleware('password.confirm')->name('system.backup.download');
    Route::get('/system/logs/download', [SystemController::class, 'downloadLog'])->name('system.logs.download');
    Route::post('/system/logs/clear', [SystemController::class, 'clearLogs'])->name('system.logs.clear');

    Route::get('/sections',              [SectionController::class, 'index'])->name('sections.index');
    Route::post('/sections',             [SectionController::class, 'store'])->name('sections.store');
    Route::patch('/sections/{section}',  [SectionController::class, 'update'])->name('sections.update');
    Route::patch('/users/{user}/sections', [SectionController::class, 'assign'])->name('users.sections');
});
