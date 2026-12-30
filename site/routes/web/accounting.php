<?php

// Блок «Учёт»: записи вкладок (список, карточка, форма, выгрузка, загрузка из таблицы), поиск.

use App\Http\Controllers\PgpBoardController;
use App\Http\Controllers\RecordController;
use App\Http\Controllers\RecordImportController;
use App\Http\Controllers\SearchController;
use Illuminate\Support\Facades\Route;

Route::middleware(['auth', 'workers'])->group(function () {
    Route::get('/search', [SearchController::class, 'index'])->name('search');

    // Загрузка записей вкладки из таблицы (до /records/{sheet}/{id}, чтобы «import» не принялся за id)
    Route::middleware('role:admin,master')->controller(RecordImportController::class)->group(function () {
        Route::get('/records/{sheet}/import',          'form')->name('records.import.form');
        Route::post('/records/{sheet}/import/preview', 'upload')->name('records.import.preview');
        Route::post('/records/{sheet}/import/sheet',   'sheet')->name('records.import.sheet');
        Route::post('/records/{sheet}/import',         'save')->name('records.import.save');
    });
    Route::get('/records/{sheet}',           [RecordController::class, 'index'])->name('records.index');
    Route::get('/records/{sheet}/create',    [RecordController::class, 'create'])->name('records.create');
    Route::post('/records/{sheet}',          [RecordController::class, 'store'])->name('records.store');
    Route::get('/records/{sheet}/lookup',    [RecordController::class, 'lookup'])->name('records.lookup');
    // «Уже был на проверке» — по номеру модуля в форме этой же вкладки
    Route::get('/records/{sheet}/seen',      [RecordController::class, 'seen'])->middleware('throttle:120,1')->name('records.seen');
    // Номер борта ПГП не должен повторяться по шести цифрам после Z
    Route::get('/records/{sheet}/board-number-duplicate', [RecordController::class, 'boardNumberDuplicate'])->middleware('throttle:120,1')->name('records.boardNumberDuplicate');
    // Выгрузка текущей выборки списка в Excel — те же права и лимит, что у выгрузки списков статистики
    Route::get('/records/{sheet}/export',    [RecordController::class, 'export'])->middleware(['role:admin,master,technologist', 'throttle:10,1'])->name('records.export');
    // Форма ПГП: что известно о борте по введённым номерам (моторама, фюзеляж, периферия)
    Route::get('/records/{sheet}/board-journal', [PgpBoardController::class, 'journal'])->middleware('throttle:120,1')->name('records.boardJournal');
    Route::get('/records/{sheet}/fault-codes', [RecordController::class, 'faultCodes'])->middleware('throttle:120,1')->name('records.faultCodes');
    Route::get('/records/{sheet}/{id}',      [RecordController::class, 'show'])->name('records.show');
    Route::get('/records/{sheet}/{id}/edit', [RecordController::class, 'edit'])->name('records.edit');
    Route::put('/records/{sheet}/{id}',      [RecordController::class, 'update'])->name('records.update');
    Route::delete('/records/{sheet}/{id}',   [RecordController::class, 'destroy'])->name('records.destroy');
});
