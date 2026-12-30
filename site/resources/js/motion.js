// «Жизнь» интерфейса: счётчики, отклик кнопок,
// индикатор перехода. Стили — resources/css/motion.css.
// Правила: только transform/opacity; при «меньше движения» почти всё выключено;
// клики не перехватываются (слушатели пассивные, preventDefault нигде нет).

const reduced = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const onReady = (fn) => (document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', fn) : fn());

// Появление карточек и строк при загрузке убрано: оно прятало содержимое до загрузки скрипта
// и показывало его с задержкой до ~0,7 с — страницы казались медленными. Всё видно сразу.

// ---------- Счётчики: [data-count] прокручивает число от 0 до значения ----------
// Значение берётся из текста («1 234» → 1234), итоговый текст — ровно исходный,
// поэтому живое обновление (public/js/pulse.js) не видит лишней разницы.
function counters() {
    const els = [...document.querySelectorAll('[data-count]')];
    if (!els.length || reduced()) return;

    const run = (el) => {
        const original = el.textContent;
        const target = parseInt(original.replace(/[^\d-]/g, ''), 10);
        if (!Number.isFinite(target) || target === 0) return;
        const fmt = new Intl.NumberFormat('ru-RU');
        const dur = Math.min(450, 250 + Math.log10(Math.abs(target) + 1) * 60);   // коротко: число не должно «ждать»
        const t0 = performance.now();
        let shown = original;
        const tick = (t) => {
            if (!el.isConnected || el.textContent !== shown) return; // число заменили снаружи (pulse.js)
            const p = Math.min(1, (t - t0) / dur);
            const eased = 1 - Math.pow(1 - p, 3);
            shown = p < 1 ? fmt.format(Math.round(target * eased)).replace(/[  ]/g, ' ') : original;
            el.textContent = shown;
            if (p < 1) requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
    };

    const io = new IntersectionObserver((entries) => entries.forEach((e) => {
        if (e.isIntersecting) { io.unobserve(e.target); run(e.target); }
    }));
    els.forEach((el) => io.observe(el));
}

// ---------- Кнопки: световое пятно от точки нажатия ----------
function ripple() {
    document.addEventListener('pointerdown', (e) => {
        if (reduced() || e.button !== 0) return;
        const btn = e.target instanceof Element ? e.target.closest('.ui-btn') : null;
        if (!btn || btn.disabled) return;
        const r = btn.getBoundingClientRect();
        btn.style.setProperty('--rx', `${e.clientX - r.left}px`);
        btn.style.setProperty('--ry', `${e.clientY - r.top}px`);
        btn.classList.remove('is-rippling');
        void btn.offsetWidth; // перезапуск анимации при повторном нажатии
        btn.classList.add('is-rippling');
    }, { passive: true });
    document.addEventListener('animationend', (e) => {
        if (e.animationName === 'motion-ripple') e.target.classList?.remove('is-rippling');
    });
}

// ---------- Индикатор перехода: тонкая полоса сверху ----------
function progress() {
    let bar = null;
    let timer = null;

    const start = () => {
        if (!bar) {
            bar = document.createElement('div');
            bar.className = 'motion-progress';
            bar.setAttribute('aria-hidden', 'true');
            document.body.appendChild(bar);
        }
        bar.classList.remove('is-done');
        bar.classList.add('is-on');
        clearTimeout(timer);
        // Скачивание файла не уводит со страницы — полоса гаснет сама
        timer = setTimeout(stop, 12000);
    };
    const stop = () => {
        clearTimeout(timer);
        if (!bar) return;
        bar.classList.remove('is-on');
        bar.classList.add('is-done');
        document.querySelectorAll('.ui-btn[data-busy]').forEach((b) => delete b.dataset.busy);
    };

    const leavesPage = (a) => {
        if (!a || a.target && a.target !== '_self' || a.hasAttribute('download')) return false;
        const href = a.getAttribute('href') || '';
        if (!href || href.startsWith('#') || /^(javascript|mailto|tel):/i.test(href)) return false;
        const url = new URL(a.href, location.href);
        if (url.origin !== location.origin) return false;
        if (url.pathname === location.pathname && url.search === location.search && url.hash) return false;
        return !/\.(pdf|xlsx?|docx?|csv|zip|png|jpe?g)$/i.test(url.pathname);
    };

    // Решение принимаем после всех обработчиков (Alpine, onclick): если кто-то
    // отменил действие (preventDefault), полосу не показываем.
    document.addEventListener('click', (e) => {
        if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        const a = e.target instanceof Element ? e.target.closest('a[href]') : null;
        // Кликабельные строки (onclick="location=…") уводят со страницы без ссылки
        const row = !a && e.target instanceof Element ? e.target.closest('[onclick*="location"]') : null;
        setTimeout(() => { if (!e.defaultPrevented && (leavesPage(a) || row)) start(); }, 0);
    });
    document.addEventListener('submit', (e) => {
        const form = e.target;
        setTimeout(() => {
            if (e.defaultPrevented || form.target && form.target !== '_self') return;
            start();
            const btn = e.submitter;
            if (btn?.classList.contains('ui-btn')) btn.dataset.busy = '1';
        }, 0);
    });
    // Возврат кнопкой «Назад» из кеша браузера — полоса не должна висеть
    window.addEventListener('pageshow', stop);
}

onReady(() => {
    if (document.querySelector('[data-count], .dash-output')) {
        document.documentElement.setAttribute('data-motion-intro', '');
        setTimeout(() => document.documentElement.removeAttribute('data-motion-intro'), 800);
    }
    counters();
    ripple();
    progress();
});
