/* ============================================================
   Тема оформления: «auto» (как в системе) / «light» / «dark» /
   «peaky» («Острые козырьки»), «blueprint» («Конструкторское бюро»), «minions» («Миньоны», светлая), «darkknight» («Тёмный рыцарь»), «pcb» («Печатная плата»), «terminal» («Терминал»), «bunker» («Бункер»), «cartoon» («Мультик», светлая), «anime» («Аниме», светлая), «newyear» («Новый год»), «uti-v2» («Точная сборка», светлая), «cosmos-flight» («Межзвёздный полёт») —
   основа тёмная (или светлая: SKINS[имя] = false) + public/css/themes/*.css (атрибут html[data-ui-theme]).

   Подключается СИНХРОННО в <head> обоих макетов — тема применяется
   до отрисовки страницы, без мигания белым.

   API:
     window.getThemeMode()        → активный режим
     window.setThemeMode(mode)    — выбрать режим (сохраняется в браузере)
     window.toggleDark()          — совместимость: переключить светлая/тёмная

   При каждом изменении — событие document 'themechange'
   (detail: { mode, dark }); на него подписаны графики статистики.
   ============================================================ */
(function () {
    'use strict';

    var KEY = 'theme';
    var MODES = ['auto', 'light', 'default', 'dark', 'peaky', 'blueprint', 'minions', 'darkknight', 'pcb', 'terminal', 'bunker', 'cartoon', 'anime', 'newyear', 'winter', 'uti-v2', 'cosmos-flight'];
    // Оформленные темы: имя режима → тёмная ли основа
    var SKINS = { peaky: true, blueprint: true, minions: false, darkknight: true, pcb: true, terminal: true, bunker: true, cartoon: false, anime: false, newyear: true, winter: true, 'uti-v2': false, 'cosmos-flight': true };
    var media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

    function readMode() {
        try {
            // Старые ссылки и сохранённый выбор открывают новую сцену.
            var params = new URLSearchParams(window.location.search);
            var forced = params.get('theme') || params.get('THEME');
            if (forced === 'cosmos') return 'cosmos-flight';
            if (forced === 'default') return 'light';
            if (forced && MODES.indexOf(forced) !== -1) return forced;
            var stored = localStorage.getItem(KEY);
            if (stored === 'cosmos') {
                localStorage.setItem(KEY, 'cosmos-flight');
                return 'cosmos-flight';
            }
            if (stored === 'default') return 'light';
            return (stored && stored !== 'auto' && MODES.indexOf(stored) !== -1) ? stored : 'auto';
        } catch (e) {
            return 'auto';
        }
    }

    var mode = readMode();

    function systemDark() { return !!(media && media.matches); }
    function isDark() {
        if (SKINS.hasOwnProperty(mode)) return SKINS[mode];
        return mode === 'dark' || (mode === 'auto' && systemDark());
    }

    // До первого кадра WebGL показываем последний кадр этой вкладки, без элементов страницы.
    function flightBackdrop() {
        var root = document.documentElement;
        if (mode !== 'cosmos-flight') {
            root.style.removeProperty('--flight-still');
            return;
        }
        try {
            var still = sessionStorage.getItem('uti.flight.v1.still');
            if (still && /^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(still)) {
                root.style.setProperty('--flight-still', 'url("' + still + '")');
            }
            var settings = JSON.parse(localStorage.getItem('uti.flight.v1.prefs') || '{}');
            if (Number.isFinite(settings.glass)) root.style.setProperty('--flight-alpha', settings.glass);
        } catch (e) { /* Недоступное хранилище: остаётся статический фон темы. */ }
    }

    function apply(notify) {
        var dark = isDark();
        var root = document.documentElement;
        root.classList.toggle('dark', dark);
        root.setAttribute('data-theme-mode', mode);
        if (SKINS.hasOwnProperty(mode)) root.setAttribute('data-ui-theme', mode);
        else root.removeAttribute('data-ui-theme');
        flightBackdrop();
        // До Alpine восстанавливаем видимость сводки, чтобы её раскрытие не сдвигало статистику.
        if (['uti-v2', 'cosmos-flight'].includes(mode) && /\/stats\/?$/.test(window.location.pathname)) {
            var expanded = true;
            try {
                var statsUi = JSON.parse(localStorage.getItem('uti-stats-ui') || '{}');
                expanded = statsUi.expanded1 !== false;
            } catch (e) {}
            root.setAttribute('data-uti-stats-expanded', expanded ? '1' : '0');
        } else root.removeAttribute('data-uti-stats-expanded');
        if (notify) {
            document.dispatchEvent(new CustomEvent('themechange', { detail: { mode: mode, dark: dark } }));
        }
    }

    /* CSS и скрипты оформленной темы — только активной (раньше сервер отдавал все 10 тем на каждой странице).
       Список адресов — window.UI_SKIN_ASSETS из partials/theme-skins.blade.php ({css: {тема: url}, js: {тема: [url]}, bg: url}).
       Пока страница разбирается (<head>) — document.write: такой <link> блокирует отрисовку, как обычный,
       и страница не мелькает без стилей темы. После загрузки (выбор темы в меню) — обычной вставкой в <head>. */
    var added = {};
    function addAsset(kind, url) {
        if (!url || added[url]) return;
        added[url] = true;
        if (document.readyState === 'loading' && !document.body) {
            document.write(kind === 'css'
                ? '<link rel="stylesheet" href="' + url + '">'
                : '<script src="' + url + '" defer><\/script>');
            return;
        }
        var el;
        if (kind === 'css') { el = document.createElement('link'); el.rel = 'stylesheet'; el.href = url; }
        else { el = document.createElement('script'); el.src = url; }
        document.head.appendChild(el);
        return el;
    }
    /** Подключить файлы активной темы; then — вызвать, когда её CSS загружен (сразу, если уже был). */
    window.uiLoadSkin = function (then) {
        var a = window.UI_SKIN_ASSETS, done = false;
        var finish = function () { if (!done && then) { done = true; then(); } };
        if (!a || !SKINS.hasOwnProperty(mode)) return finish();
        var link = addAsset('css', a.css && a.css[mode]);
        addAsset('js', a.bg);                                   // фоновые картинки — общие для всех тем
        ((a.js && a.js[mode]) || []).forEach(function (u) { addAsset('js', u); });
        if (!link) return finish();
        link.onload = link.onerror = finish;                    // выбор темы в меню: включаем, когда стили уже есть
        setTimeout(finish, 1500);
    };

    window.getThemeMode = function () { return mode; };

    window.setThemeMode = function (next) {
        if (next === 'default') next = 'light';
        if (MODES.indexOf(next) === -1) next = 'auto';
        mode = next;
        try {
            if (mode === 'auto') localStorage.removeItem(KEY);
            else localStorage.setItem(KEY, mode);
        } catch (e) {}
        var chosen = mode;
        window.uiLoadSkin(function () { if (mode === chosen) apply(true); });
    };

    // Совместимость со старыми кнопками: светлая ↔ тёмная
    window.toggleDark = function () {
        window.setThemeMode(isDark() ? 'light' : 'dark');
    };

    // В режиме «Авто» следуем за системой на лету
    if (media) {
        var onSystemChange = function () { if (mode === 'auto') apply(true); };
        if (media.addEventListener) media.addEventListener('change', onSystemChange);
        else if (media.addListener) media.addListener(onSystemChange);
    }

    // Выбор в другой вкладке — применяем и здесь
    window.addEventListener('storage', function (e) {
        if (e.key === KEY) { mode = readMode(); window.uiLoadSkin(function () { apply(true); }); }
    });

    apply(false);
    window.addEventListener('pageshow', function (e) {
        if (e.persisted) flightBackdrop();
    });
})();
