<?php

namespace Database\Seeders;

use App\Models\User;
use Illuminate\Database\Seeder;
use Illuminate\Support\Facades\Hash;
use Illuminate\Support\Str;

/**
 * Первый администратор. Пароль в коде не хранится: ADMIN_PASSWORD из .env, иначе — случайный,
 * выводится один раз в консоль. Существующего администратора не трогает (пароль не сбрасывается).
 */
class AdminUserSeeder extends Seeder
{
    public function run(): void
    {
        $email = (string) env('ADMIN_EMAIL', 'admin@example.invalid');
        if (User::where('email', $email)->exists()) {
            $this->command?->info("Администратор {$email} уже есть — пароль не меняется.");
            return;
        }

        $password = (string) env('ADMIN_PASSWORD', '');
        $generated = $password === '';
        if ($generated) {
            $password = Str::password(20);
        }

        $user = new User(['name' => 'Администратор', 'email' => $email, 'password' => Hash::make($password)]);
        $user->forceFill(['role' => 'admin', 'is_active' => true, 'approved_at' => now()])->save();

        if ($generated) {
            $this->command?->warn("Администратор {$email}, пароль (показан один раз): {$password}");
        }
    }
}
