<?php

namespace App\Services;

use RuntimeException;

/** Ошибка ключа или кода компьютера. Текст — для оператора (на русском). */
class LicenseException extends RuntimeException {}
