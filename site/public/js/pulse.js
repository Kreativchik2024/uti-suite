/*
 * «Пульс» изменений: страница узнаёт о новых сообщениях чата и изменениях записей без перезагрузки.
 *
 * Раз в несколько секунд — лёгкий запрос GET /pulse (метки версий тем, App\Support\Pulse).
 * Метка темы сменилась — на document приходит событие 'pulse:<тема>' (например, 'pulse:chat',
 * 'pulse:stats'), и подписчик догружает только своё. Вкладка свёрнута — опрос реже;
 * вкладка снова на экране — сразу проверка.
 *
 * Подписка: document.addEventListener('pulse:stats', () => ...);
 * Фоновый fetch (не продлевает сессию при автовыходе): UtiPulse.headers() — заголовки для своих запросов.
 */
(function () {
    'use strict';
    var script = document.currentScript;
    var url = script && script.dataset.url;
    if (!url || window.UtiPulse) return;

    var VISIBLE_MS = 3000, HIDDEN_MS = 15000, MAX_BACKOFF_MS = 60000;
    var SOCKET_MS = 60000;   // WebSocket на связи — опрос только как страховка
    var versions = { timer: script.dataset.timer }, timer = null, busy = false, failures = 0, stopped = false, socketUp = false;

    function schedule(ms) {
        clearTimeout(timer);
        if (!stopped) timer = setTimeout(check, ms);
    }

    function nextDelay() {
        var base = socketUp ? SOCKET_MS : (document.hidden ? HIDDEN_MS : VISIBLE_MS);
        return failures ? Math.min(MAX_BACKOFF_MS, base * Math.pow(2, failures)) : base;
    }

    /** Первая метка — исходная. Для таймера исходная метка уже есть в шапке. */
    function apply(topic, version) {
        var prev = versions[topic];
        versions[topic] = version;
        if (prev === undefined || prev === version) return;
        document.dispatchEvent(new CustomEvent('pulse:' + topic, { detail: { version: version } }));
    }

    function check() {
        if (busy) return;
        busy = true;
        fetch(url, { credentials: 'same-origin', cache: 'no-store', headers: { 'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (res) {
                // Сессия закончилась — дальше не опрашиваем (страницу перезагрузит idle.js или следующий клик)
                if (res.status === 401 || res.status === 419) { stopped = true; return null; }
                if (!res.ok) throw new Error('HTTP ' + res.status);
                return res.json();
            })
            .then(function (data) {
                failures = 0;
                if (!data) return;
                Object.keys(data).forEach(function (topic) { apply(topic, data[topic]); });
            })
            .catch(function () { failures++; })
            .then(function () { busy = false; schedule(nextDelay()); });
    }

    document.addEventListener('visibilitychange', function () {
        if (!document.hidden) { failures = 0; schedule(0); }
    });

    /*
     * Блоки, которые рисует сервер: <div data-live="имя" data-live-auto="stats">. Сменилась метка темы —
     * та же страница загружается в фоне и содержимое блока подменяется (атрибуты самого блока, в том числе
     * Alpine, остаются). Изменения пачкой — одно обновление через секунду после последнего.
     */
    var blockTimers = {}, blockPending = {};
    function backgroundHeaders(extra) {
        return Object.assign({ 'X-Background-Refresh': '1', 'X-Requested-With': 'XMLHttpRequest' }, extra || {});
    }
    function refreshBlocks(topic) {
        var blocks = document.querySelectorAll('[data-live-auto="' + topic + '"][data-live]');
        if (!blocks.length) return Promise.resolve();
        return fetch(location.href, { credentials: 'same-origin', cache: 'no-store', headers: backgroundHeaders({ Accept: 'text/html' }) })
            .then(function (res) { return res.ok && !res.redirected ? res.text() : null; })
            .then(function (html) {
                if (!html) return;
                var doc = new DOMParser().parseFromString(html, 'text/html');
                blocks.forEach(function (el) {
                    var fresh = doc.querySelector('[data-live="' + el.dataset.live + '"]');
                    if (fresh && fresh.innerHTML !== el.innerHTML) el.innerHTML = fresh.innerHTML;
                });
            })
            .catch(function () {});
    }
    function queueBlocks(topic) {
        if (document.hidden) { blockPending[topic] = true; return; }
        clearTimeout(blockTimers[topic]);
        blockTimers[topic] = setTimeout(function () { refreshBlocks(topic); }, topic === 'stats' ? 5000 + Math.random() * 3000 : 1000);   // статистика — вразброс 5–8 с, чтобы вкладки не шли на сервер разом
    }
    ['stats', 'chat'].forEach(function (topic) {
        document.addEventListener('pulse:' + topic, function () { queueBlocks(topic); });
    });
    document.addEventListener('visibilitychange', function () {
        if (document.hidden) return;
        Object.keys(blockPending).forEach(function (topic) { delete blockPending[topic]; queueBlocks(topic); });
    });

    window.UtiPulse = {
        version: function (topic) { return versions[topic]; },
        /** Проверить прямо сейчас (например, после своего действия). */
        check: function () { schedule(0); },
        /** Заголовки фонового запроса: автообновление не считается действием пользователя. */
        headers: backgroundHeaders,
        /** Перезагрузить блоки [data-live-auto=topic] сейчас. */
        refreshBlocks: refreshBlocks,
        /**
         * WebSocket (resources/js/echo.js): события канала private-pulse приходят сразу.
         * Пока соединение живо — опрос раз в минуту; оборвалось — снова каждые 3 с и сразу проверка (вдруг что-то пропустили).
         */
        attachSocket: function (echo) {
            try {
                echo.private('pulse').listen('.pulse', function (e) {
                    if (e && e.topic) apply(e.topic, e.version);
                });
                var conn = echo.connector && echo.connector.pusher && echo.connector.pusher.connection;
                if (!conn) return;
                conn.bind('state_change', function (s) {
                    var up = s.current === 'connected';
                    if (up === socketUp) return;
                    socketUp = up;
                    schedule(up ? nextDelay() : 0);
                });
            } catch (e) { socketUp = false; }
        },
    };

    schedule(0);
})();
