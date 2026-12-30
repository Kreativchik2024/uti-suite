<?php

use Illuminate\Support\Facades\Broadcast;

Broadcast::channel('App.Models.User.{id}', function ($user, $id) {
    return (string) $user->id === (string) $id;
});

// «Пульс» изменений (App\Events\PulseChanged): любой вошедший пользователь
Broadcast::channel('pulse', fn ($user) => (bool) $user);
