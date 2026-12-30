<?php

namespace App\Support;

/**
 * Минимальная версия программ на станциях («УТИ Флешер»): STATION_MIN_CLIENT_VERSION.
 * Программа передаёт версию заголовком X-Client-Version (API станций) или полем client_version (лицензия).
 * Нет версии или она ниже минимальной — запрос отклоняется: старые копии и отдельные старые скрипты
 * не получают данные с сайта и теряют лицензию. Пустой минимум — проверка выключена.
 */
final class ClientVersion
{
    public static function minimum(): string
    {
        return trim((string) config('services.stations.min_client_version', ''));
    }

    public static function tooOld(?string $version): bool
    {
        $min = self::minimum();
        if ($min === '') return false;
        $version = trim((string) $version);
        if (!preg_match('/\A\d+(\.\d+)*\z/', $version)) return true;   // нет версии / не число — старая копия

        return version_compare($version, $min, '<');
    }

    public static function message(): string
    {
        return 'Версия программы устарела: нужна «УТИ Флешер» ' . self::minimum() . ' или новее — установите обновление.';
    }
}
