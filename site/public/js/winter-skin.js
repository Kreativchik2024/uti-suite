(function () {
    'use strict';

    function active() { return document.documentElement.getAttribute('data-ui-theme') === 'winter'; }
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const key = 'uti.winter.v1';
    const modes = {
        wave: 'Бегущая волна', sparkle: 'Звёздное мерцание', alternate: 'Через одну',
        breathe: 'Дыхание', rainbow: 'Радуга', steady: 'Постоянный свет', off: 'Выключена',
    };
    const defaults = {mode: 'wave', speed: 1, brightness: 85, frost: true, snow: true};
    let prefs = {...defaults};
    try {
        const saved = JSON.parse(localStorage.getItem(key));
        if (saved && Object.hasOwn(modes, saved.mode)) prefs.mode = saved.mode;
        if (Number.isFinite(saved?.speed)) prefs.speed = Math.max(.25, Math.min(3, saved.speed));
        if (Number.isFinite(saved?.brightness)) prefs.brightness = Math.max(10, Math.min(100, saved.brightness));
        for (const name of ['frost', 'snow']) {
            if (typeof saved?.[name] === 'boolean') prefs[name] = saved[name];
        }
    } catch { /* Системный запрет хранения не мешает настройке текущей страницы. */ }

    let controls, panel, toggle;
    const hosts = '.ui-nav, .auth__card, .ui-legal-top, .ui-consent__card';

    function decorate(host) {
        const lights = document.createElement('div');
        lights.className = 'winter-lights';
        lights.setAttribute('aria-hidden', 'true');
        host.append(lights);
        const observer = new ResizeObserver(([entry]) => {
            const count = Math.max(8, Math.round(entry.contentRect.width / 192) * 8);
            if (lights.childElementCount === count) return;
            lights.style.backgroundSize = `${800 / count}% 30px`;
            const bulbs = document.createDocumentFragment();
            for (let i = 0; i < count; i++) {
                const bulb = document.createElement('i');
                bulb.style.setProperty('--step', (i % 16) / 16);
                bulb.style.setProperty('--phase', Math.random());
                bulbs.append(bulb);
            }
            lights.replaceChildren(bulbs);
        });
        observer.observe(lights);
        return () => { observer.disconnect(); lights.remove(); };
    }

    function showPanel(open) {
        panel.hidden = !open;
        toggle.setAttribute('aria-expanded', String(open));
        if (open) panel.querySelector('select').focus({preventScroll: true});
    }

    function applySettings() {
        const root = document.documentElement;
        root.dataset.winterLights = prefs.mode;
        root.toggleAttribute('data-winter-frost', prefs.frost);
        root.style.setProperty('--winter-period', `${2.8 / prefs.speed}s`);
        root.style.setProperty('--winter-brightness', prefs.brightness / 100);
        for (const field of panel.querySelectorAll('input, select')) {
            if (field.type === 'checkbox') field.checked = prefs[field.name];
            else field.value = prefs[field.name];
        }
        panel.querySelector('[name="speed"]').disabled = motion.matches || ['steady', 'off'].includes(prefs.mode);
        panel.querySelector('[name="brightness"]').disabled = prefs.mode === 'off';
        panel.querySelector('[name="snow"]').disabled = motion.matches;
        panel.querySelector('small').hidden = !motion.matches;
        panel.querySelector('#winter-speed').textContent = `${prefs.speed}×`;
        panel.querySelector('#winter-brightness').textContent = `${prefs.brightness}%`;
        if (prefs.snow && !document.hidden && !motion.matches) startSnow();
        else stopSnow();
    }

    function buildControls() {
        controls = document.createElement('div');
        controls.className = 'winter-controls';
        controls.innerHTML = `
            <button type="button" class="winter-toggle" aria-label="Настройки зимней сказки"
                title="Настройки зимней сказки" aria-controls="winter-panel" aria-expanded="false">❄</button>
            <section id="winter-panel" aria-label="Зимняя сказка" hidden>
                <header><strong>Зимняя сказка</strong><button type="button" aria-label="Закрыть">×</button></header>
                <label>Гирлянда<select name="mode">${Object.entries(modes).map(([id, title]) =>
                    `<option value="${id}">${title}</option>`).join('')}</select></label>
                <label>Скорость <span id="winter-speed"></span><input name="speed" type="range" min=".25" max="3" step=".25"></label>
                <label>Яркость <span id="winter-brightness"></span><input name="brightness" type="range" min="10" max="100" step="5"></label>
                <label><input name="frost" type="checkbox">Иней на полях и таблицах</label>
                <label><input name="snow" type="checkbox">Снегопад</label>
                <small hidden>Анимация отключена в системе</small>
                <button type="button" class="winter-reset">Сбросить настройки</button>
            </section>`;
        document.body.append(controls);
        toggle = controls.querySelector('.winter-toggle');
        panel = controls.querySelector('section');
        toggle.onclick = () => showPanel(panel.hidden);
        panel.querySelector('header button').onclick = () => { showPanel(false); toggle.focus(); };
        function save() {
            applySettings();
            try { localStorage.setItem(key, JSON.stringify(prefs)); } catch { /* Только до перезагрузки. */ }
        }
        panel.querySelector('.winter-reset').onclick = () => { prefs = {...defaults}; save(); };
        panel.oninput = ({target}) => {
            prefs[target.name] = target.type === 'checkbox' ? target.checked :
                target.type === 'range' ? target.valueAsNumber : target.value;
            save();
        };
        document.addEventListener('pointerdown', e => {
            if (!panel.hidden && !controls.contains(e.target)) showPanel(false);
        });
        controls.addEventListener('focusout', e => {
            if (e.relatedTarget && !controls.contains(e.relatedTarget)) showPanel(false);
        });
        document.addEventListener('keydown', e => {
            if (!panel.hidden && e.key === 'Escape') { showPanel(false); toggle.focus(); }
        });
    }
    // ---------- Падающий снег на канве ----------
    let canvas, ctx, flakes = [], raf = 0, W = 0, H = 0, dpr = 1, running = false, previous = 0;

    function resize() {
        if (!canvas) return;
        dpr = Math.min(window.devicePixelRatio || 1, 2);
        W = window.innerWidth; H = window.innerHeight;
        canvas.width = W * dpr; canvas.height = H * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const target = Math.round(Math.min(240, (W * H) / 6500));
        while (flakes.length < target) flakes.push(newFlake(true));
        if (flakes.length > target) flakes.length = target;
    }

    function newFlake(spread) {
        const depth = Math.random() ** 2;
        const r = .65 + depth * 3.5;
        return {
            x: Math.random() * W,
            y: spread ? Math.random() * H : -8,
            r: r,
            sp: 11 + depth * 58,
            sw: Math.random() * Math.PI * 2, // фаза покачивания
            sa: .4 + Math.random() * .85,
            amp: 4 + depth * 20,
            o: .35 + Math.random() * .55
        };
    }

    function frame(now) {
        if (!running) return;
        const dt = Math.min((now - previous) / 1000, .05);
        previous = now;
        const gust = Math.sin(now * .00039) * .46 + Math.sin(now * .0011) * .14;
        ctx.clearRect(0, 0, W, H);
        ctx.fillStyle = '#f2faff';
        for (let i = 0; i < flakes.length; i++) {
            const f = flakes[i];
            f.sw += f.sa * dt;
            f.y += f.sp * dt;
            f.x += (Math.sin(f.sw) * f.amp + gust * f.sp) * dt;
            if (f.x < -8) f.x = W + 8;
            if (f.x > W + 8) f.x = -8;
            if (f.y - f.r > H) { flakes[i] = newFlake(false); continue; }
            ctx.globalAlpha = f.o * (.82 + .18 * Math.sin(f.sw * 3));
            ctx.beginPath();
            ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
            ctx.fill();
            if (f.r > 3.3) {
                ctx.globalAlpha *= .18;
                ctx.beginPath();
                ctx.arc(f.x, f.y, f.r * 1.7, 0, Math.PI * 2);
                ctx.fill();
            }
        }
        ctx.globalAlpha = 1;
        raf = requestAnimationFrame(frame);
    }

    function startSnow() {
        if (running) return;
        if (!canvas) {
            canvas = document.createElement('canvas');
            canvas.id = 'winter-snow';
            canvas.setAttribute('aria-hidden', 'true');
            document.body.appendChild(canvas);
            ctx = canvas.getContext('2d');
            window.addEventListener('resize', function () { if (running) resize(); });
        }
        if (!ctx) return;
        canvas.style.display = 'block';
        previous = performance.now();
        running = true;
        resize();
        raf = requestAnimationFrame(frame);
    }

    function stopSnow() {
        running = false;
        if (raf) cancelAnimationFrame(raf);
        if (canvas) { canvas.style.display = 'none'; ctx && ctx.clearRect(0, 0, canvas.width, canvas.height); }
    }

    let cleanups = [];
    function sync() {
        if (!active()) {
            stopSnow();
            if (controls) { showPanel(false); controls.hidden = true; }
            for (const cleanup of cleanups) cleanup();
            cleanups = [];
            const root = document.documentElement;
            delete root.dataset.winterLights;
            root.removeAttribute('data-winter-frost');
            root.style.removeProperty('--winter-period');
            root.style.removeProperty('--winter-brightness');
            return;
        }
        if (!controls) buildControls();
        controls.hidden = false;
        if (!cleanups.length) cleanups = Array.from(document.querySelectorAll(hosts), decorate);
        applySettings();
    }

    function start() {
        sync();
        document.addEventListener('themechange', sync);
        document.addEventListener('visibilitychange', sync);
        motion.addEventListener('change', sync);
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
