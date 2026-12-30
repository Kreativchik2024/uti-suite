/*
 * WebSocket (Laravel Reverb): «пульс» изменений приходит сразу, без ожидания опроса (public/js/pulse.js).
 * Включается, только если на странице есть <meta name="reverb"> (layouts/app, BROADCAST_CONNECTION=reverb).
 * Хост — тот, с которого открыт сайт (один и тот же код работает по IP и по имени), протокол — как у страницы.
 * Сервер Reverb не запущен или связь пропала — страница продолжает работать на опросе.
 */
import Echo from 'laravel-echo';
import Pusher from 'pusher-js';

(function () {
    const meta = document.querySelector('meta[name="reverb"]');
    if (!meta || !window.UtiPulse) return;
    let cfg;
    try { cfg = JSON.parse(meta.content); } catch (e) { return; }
    if (!cfg.key) return;

    try {
        window.Pusher = Pusher;
        const secure = location.protocol === 'https:';
        const echo = new Echo({
            broadcaster: 'reverb',
            key: cfg.key,
            wsHost: location.hostname,
            wsPort: cfg.port || 8080,
            wssPort: cfg.port || 443,
            forceTLS: secure,
            enabledTransports: secure ? ['wss'] : ['ws'],
            // Токен — при каждой авторизации канала (и после переподключения): csrf.js обновляет его на долго открытых страницах.
            // Запрос фоновый — не продлевает сессию при автовыходе.
            authorizer: (channel) => ({
                authorize: (socketId, callback) => {
                    const token = window.csrfToken ? window.csrfToken() : (document.querySelector('meta[name="csrf-token"]')?.content || '');
                    fetch('/broadcasting/auth', {
                        method: 'POST', credentials: 'same-origin',
                        headers: window.UtiPulse.headers({ 'Content-Type': 'application/json', Accept: 'application/json', 'X-CSRF-TOKEN': token }),
                        body: JSON.stringify({ socket_id: socketId, channel_name: channel.name }),
                    })
                        .then(r => (r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status))))
                        .then(data => callback(null, data))
                        .catch(err => callback(err, null));
                },
            }),
        });
        window.Echo = echo;
        window.UtiPulse.attachSocket(echo);
    } catch (e) {
        console.warn('[reverb] нет подключения, обновления — опросом', e);
    }
})();
