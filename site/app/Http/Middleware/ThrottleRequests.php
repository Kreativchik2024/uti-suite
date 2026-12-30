<?php

namespace App\Http\Middleware;

use Illuminate\Routing\Middleware\ThrottleRequests as BaseThrottleRequests;

/**
 * Ограничение частоты с отдельным счётчиком на каждый маршрут.
 *
 * Стандартный throttle:N,M считает все такие маршруты в одном счётчике на пользователя (или IP).
 * Фоновые запросы открытой страницы (seen, session/ping, коды неисправностей) набирали его за минуту,
 * и первое же нажатие «Обновить кеш» (throttle:10,1) получало 429.
 * Именованные лимитеры (throttle:login, pin, chat) сюда не попадают: у них свои ключи.
 */
class ThrottleRequests extends BaseThrottleRequests
{
    protected function resolveRequestSignature($request)
    {
        $route = $request->route();
        $scope = $route ? ($route->getName() ?: $request->method() . ' ' . $route->uri()) : '';

        return parent::resolveRequestSignature($request) . '|' . $scope;
    }
}
