<?php

/**
 * @author Смирнов Александр
 */

use App\Http\Controllers\BattleshipController;
use App\Http\Controllers\ChatController;
use App\Http\Controllers\ChatGroupController;
use App\Http\Controllers\ConsentController;
use App\Http\Controllers\DashboardController;
use App\Http\Controllers\GameController;
use App\Http\Controllers\MediaController;
use App\Http\Controllers\NewsController;
use App\Http\Controllers\SectionController;
use App\Http\Controllers\SiteTimerController;
use App\Http\Controllers\SpaceAssetController;
use App\Http\Middleware\LogoutWhenIdle;
use App\Support\Pulse;
use Illuminate\Support\Facades\Route;

// Свежий CSRF-токен для долго открытых страниц (public/js/csrf.js) — защита от 419
Route::get('/csrf-token', fn () => response()
    ->json(['token' => csrf_token()])
    ->header('Cache-Control', 'no-store, private'))
    ->middleware('throttle:60,1')
    ->name('csrf.refresh');

// Правила пользования, cookie и согласие на обработку персональных данных (доступно и гостям)
Route::get('/rules', [ConsentController::class, 'rules'])->name('legal.rules');
Route::post('/consent', [ConsentController::class, 'accept'])->middleware('throttle:20,1')->name('consent.accept');

// Пользователь активен (public/js/idle.js) — продлевает сессию при автовыходе по бездействию
Route::get('/session/ping', fn () => response()->json(['ok' => true])->header('Cache-Control', 'no-store'))
    ->middleware(['auth', 'throttle:20,1'])->name('session.ping');

// Сколько секунд пользователь бездействует по данным сервера (все вкладки и устройства) — перед автовыходом
Route::get('/session/status', fn () => response()->json([
    'idle_seconds' => max(0, now()->getTimestamp() - (int) session(LogoutWhenIdle::KEY, now()->getTimestamp())),
    'limit_seconds' => (int) config('auth.idle_logout_minutes') * 60,
])->header('Cache-Control', 'no-store'))->middleware(['auth', 'throttle:30,1'])->name('session.status');

// «Пульс» изменений (public/js/pulse.js): метки версий чата и статистики — страница догружает изменившееся без перезагрузки
Route::get('/pulse', fn () => response()->json(Pulse::all())->header('Cache-Control', 'no-store'))
    ->middleware(['auth', 'throttle:240,1'])->name('pulse');

Route::get('/site-timer', [SiteTimerController::class, 'show'])->middleware('auth')->name('site-timer.show');
Route::post('/site-timer', [SiteTimerController::class, 'update'])
    ->middleware(['auth', 'role:admin', 'throttle:60,1', 'pulse:timer'])->name('site-timer.update');

// Выбор текущего участка (в шапке)
Route::post('/section/switch', [SectionController::class, 'switch'])->middleware('auth')->name('section.switch');

Route::get('/', [DashboardController::class, 'index'])
    ->middleware(['auth', 'workers'])
    ->name('dashboard');

Route::middleware('auth')->group(function () {
    Route::get('/news/latest', [NewsController::class, 'latest'])->name('news.latest');
    Route::post('/api/space/asset', [SpaceAssetController::class, 'store'])
        ->middleware('throttle:12,1')->name('space.asset.store');
    Route::get('/api/space/asset/{hash}', [SpaceAssetController::class, 'show'])
        ->where('hash', '[a-f0-9]{64}')->name('space.asset.show');
});

Route::get('/news', [NewsController::class, 'index'])->name('news.index');

Route::get('/news/{news}', [NewsController::class, 'show'])
    ->name('news.show')
    ->whereNumber('news');

// Мастер и Админ: убран 'workers' для действий с контентом
Route::middleware(['auth', 'role:admin,master'])->group(function () {
    Route::get('/news/create', [NewsController::class, 'create'])->name('news.create');
    Route::post('/news', [NewsController::class, 'store'])->name('news.store');
    Route::get('/news/{news}/edit', [NewsController::class, 'edit'])->name('news.edit');
    Route::put('/news/{news}', [NewsController::class, 'update'])->name('news.update');
    Route::delete('/news/{news}', [NewsController::class, 'destroy'])->name('news.destroy');
    Route::delete('/news/{news}/images/{image}', [NewsController::class, 'destroyImage'])->name('news.images.destroy');
});

// Игры (меню профиля) — отдельно от рабочей статистики; админ включает и выключает
Route::middleware(['auth', 'games'])->prefix('games')->name('games.')->group(function () {
    Route::get('/', [GameController::class, 'index'])->name('index');
    Route::post('/toggle', [GameController::class, 'toggle'])->name('toggle');
    Route::delete('/board', [GameController::class, 'forget'])->name('board.forget');

    Route::get('/minesweeper', [GameController::class, 'minesweeper'])->name('minesweeper');
    Route::post('/minesweeper', [GameController::class, 'minesweeperStart'])->middleware('throttle:30,1')->name('minesweeper.start');
    Route::post('/minesweeper/{session}/open', [GameController::class, 'minesweeperOpen'])->middleware('throttle:600,1')->name('minesweeper.open');

    Route::get('/snake', [GameController::class, 'snake'])->name('snake');
    Route::post('/snake', [GameController::class, 'snakeStart'])->middleware('throttle:30,1')->name('snake.start');
    Route::post('/snake/{session}/finish', [GameController::class, 'snakeFinish'])->middleware('throttle:30,1')->name('snake.finish');

    Route::post('/battleship/bot', [BattleshipController::class, 'vsBot'])->middleware('throttle:20,1')->name('battleship.bot');
    Route::post('/battleship/invite', [BattleshipController::class, 'invite'])->middleware('throttle:10,1')->name('battleship.invite');
    Route::get('/battleship/{game}', [BattleshipController::class, 'show'])->name('battleship.show');
    Route::get('/battleship/{game}/state', [BattleshipController::class, 'state'])->name('battleship.state');
    Route::post('/battleship/{game}/accept', [BattleshipController::class, 'accept'])->name('battleship.accept');
    Route::post('/battleship/{game}/decline', [BattleshipController::class, 'decline'])->name('battleship.decline');
    Route::post('/battleship/{game}/shuffle', [BattleshipController::class, 'shuffle'])->middleware('throttle:60,1')->name('battleship.shuffle');
    Route::post('/battleship/{game}/place', [BattleshipController::class, 'place'])->middleware('throttle:60,1')->name('battleship.place');
    Route::post('/battleship/{game}/ready', [BattleshipController::class, 'ready'])->name('battleship.ready');
    Route::post('/battleship/{game}/shoot', [BattleshipController::class, 'shoot'])->middleware('throttle:200,1')->name('battleship.shoot');
    Route::post('/battleship/{game}/surrender', [BattleshipController::class, 'surrender'])->name('battleship.surrender');
});

// Чат: общий канал и личные сообщения (опрос с клиента)
Route::middleware(['auth', 'pulse:chat'])->prefix('chat')->name('chat.')->group(function () {
    Route::get('/panel', [ChatController::class, 'panel'])->name('panel');   // разметка панели — подгружается при первом открытии
    Route::get('/summary', [ChatController::class, 'summary'])->name('summary');
    Route::get('/conversations', [ChatController::class, 'conversations'])->name('conversations');
    Route::get('/users', [ChatController::class, 'users'])->name('users');
    Route::get('/messages', [ChatController::class, 'messages'])->name('messages');
    Route::post('/messages', [ChatController::class, 'send'])->middleware('throttle:chat')->name('send');
    Route::post('/read', [ChatController::class, 'read'])->name('read');
    Route::post('/messages/{message}/react', [ChatController::class, 'react'])->middleware('throttle:60,1')->name('react');
    Route::post('/messages/{message}/pin', [ChatController::class, 'pin'])->middleware('throttle:30,1')->name('pin');
    Route::post('/typing', [ChatController::class, 'typing'])->middleware('throttle:40,1')->name('typing');
    // Групповые беседы: создать с несколькими участниками, добавить ещё, исключить / выйти, переименовать
    Route::post('/groups', [ChatGroupController::class, 'create'])->middleware('throttle:20,1')->name('groups.create');
    Route::get('/groups/{group}', [ChatGroupController::class, 'show'])->name('groups.show');
    Route::post('/groups/{group}/members', [ChatGroupController::class, 'addMembers'])->middleware('throttle:30,1')->name('groups.members.add');
    Route::post('/groups/{group}/remove', [ChatGroupController::class, 'removeMember'])->middleware('throttle:30,1')->name('groups.members.remove');
    Route::post('/groups/{group}/rename', [ChatGroupController::class, 'rename'])->middleware('throttle:20,1')->name('groups.rename');
    Route::get('/attachments/{attachment}/{variant?}', [ChatController::class, 'attachment'])
        ->whereIn('variant', ['thumb'])->name('attachment');
});

Route::get('/media/{path}', [MediaController::class, 'show'])
    ->where('path', '.*')
    ->middleware('auth')
    ->name('media.show');

// Блоки разделов (порядок важен для совпадения URL — не переставлять):
require __DIR__.'/web/workplace.php';   // рабочее место и ПИН
require __DIR__.'/web/admin.php';       // админка
require __DIR__.'/web/stations.php';    // станции и флешеры
require __DIR__.'/web/accounting.php';  // учёт
require __DIR__.'/web/repair.php';      // ремонт и брак
require __DIR__.'/web/stats.php';       // статистика
require __DIR__.'/web/people.php';      // профили, достижения, нормы

require __DIR__.'/auth.php';
