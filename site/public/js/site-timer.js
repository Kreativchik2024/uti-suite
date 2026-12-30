(() => {
    'use strict';
    const root = document.getElementById('site-timer');
    if (!root) return;

    const dialog = root.querySelector('#timer-controls');
    const intro = root.querySelector('#timer-intro');
    const digits = root.querySelector('[data-digits]');
    const label = root.querySelector('[data-clock-label]');
    const numbers = digits.querySelectorAll('b');
    let state = JSON.parse(root.dataset.state);
    let deadline = Date.now() + state.remaining;
    let tick, retry;

    function render() {
        clearTimeout(tick);
        const remaining = Math.max(0, deadline - Date.now());
        const minutes = Math.ceil(remaining / 60000);
        root.hidden = !dialog && !state.ends_at;
        root.classList.toggle('is-finished', !!state.ends_at && !minutes);
        digits.hidden = !minutes;
        label.hidden = !!minutes;
        label.textContent = state.ends_at ? 'Время вышло' : 'Задать таймер';
        if (!minutes) {
            intro?.close();
            return;
        }
        const values = [Math.floor(minutes / 1440), Math.floor(minutes / 60) % 24, minutes % 60];
        numbers.forEach((node, i) => { node.textContent = String(values[i]).padStart(2, '0'); });
        if (intro) {
            const units = [['день', 'дня', 'дней'], ['час', 'часа', 'часов'], ['минута', 'минуты', 'минут']];
            const rules = new Intl.PluralRules('ru');
            intro.querySelectorAll('b').forEach((node, i) => {
                node.textContent = numbers[i].textContent;
                const plural = rules.select(values[i]);
                node.nextSibling.textContent = units[i][plural === 'one' ? 0 : plural === 'few' ? 1 : 2];
            });
            intro.style.setProperty('--days-size', `${Math.min(14, 43 / numbers[0].textContent.length)}vw`);
        }
        tick = setTimeout(render, remaining - (minutes - 1) * 60000 + 10);
    }

    async function sync(body) {
        const started = Date.now();
        const response = await fetch(root.dataset.url, {
            method: body ? 'POST' : 'GET',
            headers: body ? { Accept: 'application/json' } : window.UtiPulse.headers({ Accept: 'application/json' }),
            body, cache: 'no-store',
        });
        if (!response.ok) {
            if (response.status === 422) throw new Error((await response.json()).message);
            throw new Error('Не удалось обновить таймер. Обновите страницу и попробуйте ещё раз.');
        }
        const incoming = await response.json();
        if (incoming.now < state.now) return;
        state = incoming;
        deadline = Date.now() + state.remaining - (Date.now() - started) / 2;
        render();
    }

    function refresh() {
        clearTimeout(retry);
        sync().catch(() => {
            retry = setTimeout(refresh, 30000);
        });
    }

    render();
    if (intro && deadline > Date.now()) {
        intro.showModal();
        setTimeout(() => intro.close(), 3000);
        window.addEventListener('pagehide', () => intro.close(), { once: true });
    }
    document.addEventListener('pulse:timer', refresh);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) render(); });
    window.addEventListener('pageshow', event => { if (event.persisted) refresh(); });
    if (window.UtiPulse.version('timer') !== document.querySelector('script[data-timer]').dataset.timer) refresh();

    if (!dialog) return;
    const form = dialog.querySelector('form');
    const error = form.querySelector('[role=alert]');
    const buttons = form.querySelectorAll('[type=submit]');
    root.querySelector('[data-open]').addEventListener('click', () => {
        form.elements.ends_at.value = state.ends_at ?? '';
        form.querySelector('[value=reset]').hidden = !state.ends_at;
        error.hidden = true;
        dialog.showModal();
    });
    dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
    form.addEventListener('submit', async event => {
        event.preventDefault();
        const body = new FormData(form);
        body.set('action', event.submitter?.value ?? 'set');
        error.hidden = true;
        buttons.forEach(button => { button.disabled = true; });
        try {
            await sync(body);
            dialog.close();
        } catch (reason) {
            error.textContent = reason.message;
            error.hidden = false;
        } finally {
            buttons.forEach(button => { button.disabled = false; });
        }
    });
})();
