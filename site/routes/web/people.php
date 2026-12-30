<?php

// Профили сотрудников, достижения и нормы за смену.

use App\Http\Controllers\AchievementController;
use App\Http\Controllers\PeopleController;
use Illuminate\Support\Facades\Route;

Route::middleware('auth')->group(function () {
    Route::get('/people/{user}',                [PeopleController::class, 'show'])->whereNumber('user')->name('people.show');

    Route::get('/achievements',                 [AchievementController::class, 'index'])->name('achievements.index');
    Route::get('/achievements/showcase',        [AchievementController::class, 'showcase'])->name('achievements.showcase');
    Route::patch('/achievements/{achievement}', [AchievementController::class, 'toggle'])->whereNumber('achievement')->middleware('throttle:60,1')->name('achievements.toggle');

    Route::get('/achievements/norms',           [AchievementController::class, 'norms'])->middleware('role:admin,master')->name('achievements.norms');
    Route::put('/achievements/norms',           [AchievementController::class, 'saveNorms'])->middleware('role:admin,master')->name('achievements.norms.save');
});
