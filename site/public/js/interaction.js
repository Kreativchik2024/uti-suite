/* ============================================================
   Отклик интерфейса — общий JS (без сборки vite). Стили — public/css/interaction.css.

   window.Uti.request(url, opts)  — запрос к серверу: CSRF, JSON, понятные ошибки, занятость.
   window.Uti.toast(text, opts)   — всплывающее сообщение (AJAX, «страница осталась внизу»).
   window.Uti.confirm(opts)       — окно подтверждения; Promise<boolean>.

   Разметка, которую понимает этот файл:
     <form data-confirm="Удалить запись?" data-confirm-object="№ 15" [data-confirm-ok="Удалить"]
           [data-confirm-title="…"] [data-confirm-tone="normal"]>
         — перед отправкой спросить в общем окне (по умолчанию красная кнопка «Удалить»).
           Без JS форма отправляется сразу, как раньше. То же на <button data-confirm> внутри формы.
     <tr data-href="/records/…"> — строка-ссылка: клик, Ctrl/⌘-клик и средняя кнопка — новая вкладка,
           Enter с клавиатуры. Клики по ссылкам, кнопкам и полям внутри строки не перехватываются.
     <a aria-disabled="true">  — недоступная ссылка: клик игнорируется.

   Подключается в <head> (синхронно, после csrf.js) — layouts/app.blade.php и layouts/guest.blade.php.
   ============================================================ */
(function () {
    'use strict';

    var Uti = window.Uti = window.Uti || {};

    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    /* ---------------- Занятость: курсор ожидания на всей странице ---------------- */
    var busyCount = 0;
    function busyOn()  { if (++busyCount === 1) document.documentElement.classList.add('uti-busy'); }
    function busyOff() { busyCount = Math.max(0, busyCount - 1); if (!busyCount) document.documentElement.classList.remove('uti-busy'); }

    function list(x) {
        if (!x) return [];
        if (x.nodeType) return [x];
        return Array.prototype.slice.call(x).filter(Boolean);
    }

    /* ---------------- Uti.request ----------------
       opts:
         method   'GET' | 'POST' | … (по умолчанию POST, если есть json/form/body, иначе GET)
         json     объект → тело JSON
         form     объект | URLSearchParams | FormData → тело формы
         body     тело как есть
         accept   'json' (по умолчанию) | 'html' | 'text'
         headers  дополнительные заголовки
         busy     элемент(ы): на время запроса aria-busy, кнопки disabled; повторный вызов,
                  пока он занят, не отправляется (защита от двойного нажатия)
         lock     строка-ключ: то же без элемента
         timeout  мс (по умолчанию 30 000)
         quiet    true — без курсора ожидания (фоновые запросы)
         keepalive true — отправить, даже если страницу закрывают
       Результат (Promise, никогда не отклоняется):
         { ok, status, data, error, skipped }
         ok = HTTP 2xx и в JSON нет ok:false; error — текст для человека «что случилось и что делать».
    */
    var locks = {};
    var STATUS_TEXT = {
        0:   'Нет связи с сервером. Проверьте сеть и повторите.',
        401: 'Сессия завершилась. Войдите снова.',
        403: 'Нет доступа к этому действию.',
        404: 'Не найдено. Обновите страницу.',
        409: 'Конфликт: данные уже изменены. Обновите страницу.',
        413: 'Файл слишком большой.',
        419: 'Страница устарела. Обновите её и повторите.',
        422: 'Проверьте введённые данные.',
        429: 'Слишком много попыток. Подождите минуту и повторите.',
    };
    // стандартные английские ответы Laravel — заменяем на понятные
    var GENERIC = /^(Server Error|Too Many Attempts\.?|Unauthenticated\.?|CSRF token mismatch\.?|This action is unauthorized\.?|Not Found|Forbidden|Page Expired)$/i;

    function errorText(status, data) {
        if (data && typeof data === 'object') {
            if (data.error && typeof data.error === 'string') return data.error;
            if (data.errors && typeof data.errors === 'object') {
                for (var k in data.errors) {
                    var v = data.errors[k];
                    if (v) return Array.isArray(v) ? String(v[0]) : String(v);
                }
            }
            if (data.message && typeof data.message === 'string' && !GENERIC.test(data.message.trim())) return data.message;
        }
        if (STATUS_TEXT[status]) return STATUS_TEXT[status];
        if (status >= 500) return 'Ошибка на сервере (' + status + '). Повторите позже; если не проходит — сообщите администратору.';
        return 'Не удалось выполнить запрос (' + status + ').';
    }

    function toParams(obj) {
        if (obj instanceof URLSearchParams || (typeof FormData !== 'undefined' && obj instanceof FormData)) return obj;
        var p = new URLSearchParams();
        Object.keys(obj || {}).forEach(function (k) {
            var v = obj[k];
            if (Array.isArray(v)) v.forEach(function (x) { p.append(k, x == null ? '' : x); });
            else p.append(k, v == null ? '' : v);
        });
        return p;
    }

    Uti.request = function (url, opts) {
        opts = opts || {};
        var els = list(opts.busy);
        var key = opts.lock || null;

        if ((key && locks[key]) || els.some(function (el) { return el.getAttribute('aria-busy') === 'true'; })) {
            return Promise.resolve({ ok: false, skipped: true, status: 0, data: null, error: '' });
        }

        var hasBody = opts.json !== undefined || opts.form !== undefined || opts.body !== undefined;
        var method = String(opts.method || (hasBody ? 'POST' : 'GET')).toUpperCase();
        var accept = opts.accept === 'html' ? 'text/html' : (opts.accept === 'text' ? 'text/plain' : 'application/json');
        var headers = Object.assign({ 'Accept': accept, 'X-Requested-With': 'XMLHttpRequest' }, opts.headers || {});
        var body = opts.body;
        if (opts.json !== undefined) { body = JSON.stringify(opts.json); headers['Content-Type'] = 'application/json'; }
        else if (opts.form !== undefined) { body = toParams(opts.form); }
        if (method !== 'GET' && method !== 'HEAD' && typeof window.csrfToken === 'function' && !headers['X-CSRF-TOKEN']) {
            headers['X-CSRF-TOKEN'] = window.csrfToken();
        }

        // занятость
        if (key) locks[key] = true;
        var restore = els.map(function (el) {
            var wasDisabled = 'disabled' in el ? el.disabled : null;
            el.setAttribute('aria-busy', 'true');
            if (wasDisabled === false) el.disabled = true;
            return function () {
                el.removeAttribute('aria-busy');
                if (wasDisabled === false) el.disabled = false;
            };
        });
        if (!opts.quiet) busyOn();

        var ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
        var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, opts.timeout || 30000) : null;
        var timedOut = false;
        if (ctrl) ctrl.signal.addEventListener('abort', function () { timedOut = true; });

        var init = { method: method, headers: headers, credentials: 'same-origin', cache: opts.cache || 'no-store' };
        if (body !== undefined && method !== 'GET' && method !== 'HEAD') init.body = body;
        if (ctrl) init.signal = ctrl.signal;
        if (opts.keepalive) init.keepalive = true;      // запрос доживёт до конца, даже если страницу закрыли

        return fetch(url, init).then(function (r) {
            var ct = r.headers.get('Content-Type') || '';
            var parse = ct.indexOf('json') !== -1
                ? r.json().catch(function () { return null; })
                : r.text().catch(function () { return ''; });
            return parse.then(function (data) {
                var ok = r.ok && !(data && typeof data === 'object' && data.ok === false);
                return { ok: ok, status: r.status, data: data, error: ok ? '' : errorText(r.status, data) };
            });
        }, function () {
            return {
                ok: false, status: 0, data: null,
                error: timedOut ? 'Сервер не ответил вовремя. Проверьте сеть и повторите.' : STATUS_TEXT[0],
            };
        }).then(function (res) {
            if (timer) clearTimeout(timer);
            if (key) delete locks[key];
            restore.forEach(function (fn) { fn(); });
            if (!opts.quiet) busyOff();
            return res;
        });
    };

    /* ---------------- Uti.toast ----------------
       opts: tone 'ok' | 'error' | 'info', href + linkText (ссылка в сообщении), timeout (мс) */
    var box = null;
    Uti.toast = function (text, opts) {
        if (!text) return null;
        opts = opts || {};
        var tone = opts.tone || 'ok';
        if (!box || !box.isConnected) {
            box = document.createElement('div');
            box.className = 'ui-toasts';
            document.body.appendChild(box);
        }
        var el = document.createElement('div');
        el.className = 'ui-toast ui-toast--' + tone;
        el.setAttribute('role', tone === 'error' ? 'alert' : 'status');
        el.innerHTML = '<span>' + esc(text) + '</span>'
            + (opts.href ? '<a class="ui-toast__link" href="' + esc(opts.href) + '">' + esc(opts.linkText || 'Открыть') + '</a>' : '')
            + '<button type="button" class="ui-toast__x" aria-label="Закрыть">×</button>';
        box.appendChild(el);
        var hide = function () {
            el.classList.add('is-hiding');
            setTimeout(function () { el.remove(); }, 400);
        };
        el.querySelector('.ui-toast__x').addEventListener('click', hide);
        var ms = opts.timeout || (tone === 'error' ? 7000 : (opts.href ? 6000 : 3500));
        var t = setTimeout(hide, ms);
        // пока курсор над сообщением — не прячем (успеть нажать ссылку)
        el.addEventListener('mouseenter', function () { clearTimeout(t); });
        el.addEventListener('mouseleave', function () { t = setTimeout(hide, 2000); });
        return el;
    };

    /* ---------------- Uti.confirm ----------------
       opts: title, message, object (название удаляемого), ok (текст кнопки), cancel, danger (true по умолчанию) */
    var dlg = null;
    function buildDialog() {
        dlg = document.createElement('dialog');
        dlg.className = 'ui-confirm';
        dlg.setAttribute('aria-labelledby', 'ui-confirm-title');
        dlg.setAttribute('aria-describedby', 'ui-confirm-text');
        dlg.innerHTML = '<form method="dialog">'
            + '<div class="ui-confirm__body">'
            + '<h2 class="ui-confirm__title" id="ui-confirm-title"></h2>'
            + '<p class="ui-confirm__text" id="ui-confirm-text"></p>'
            + '<span class="ui-confirm__object" hidden></span>'
            + '</div>'
            + '<div class="ui-confirm__actions">'
            + '<button type="submit" value="cancel" class="ui-btn ui-btn--ghost" data-role="cancel"></button>'
            + '<button type="submit" value="ok" class="ui-btn" data-role="ok"></button>'
            + '</div></form>';
        document.body.appendChild(dlg);
        return dlg;
    }

    Uti.confirm = function (opts) {
        opts = typeof opts === 'string' ? { message: opts } : (opts || {});
        if (typeof HTMLDialogElement === 'undefined') {
            return Promise.resolve(window.confirm([opts.message, opts.object].filter(Boolean).join('\n')));
        }
        if (!dlg || !dlg.isConnected) buildDialog();
        if (dlg.open) dlg.close('cancel');
        var danger = opts.danger !== false;
        dlg.querySelector('.ui-confirm__title').textContent = opts.title || (danger ? 'Подтвердите удаление' : 'Подтвердите действие');
        dlg.querySelector('.ui-confirm__text').textContent = opts.message || '';
        var obj = dlg.querySelector('.ui-confirm__object');
        obj.textContent = opts.object || '';
        obj.hidden = !opts.object;
        var okBtn = dlg.querySelector('[data-role="ok"]');
        okBtn.textContent = opts.ok || (danger ? 'Удалить' : 'Да');
        okBtn.className = 'ui-btn ' + (danger ? 'ui-btn--danger' : 'ui-btn--primary');
        dlg.querySelector('[data-role="cancel"]').textContent = opts.cancel || 'Отмена';
        dlg.returnValue = '';

        return new Promise(function (resolve) {
            dlg.addEventListener('close', function onClose() {
                dlg.removeEventListener('close', onClose);
                resolve(dlg.returnValue === 'ok');
            });
            dlg.showModal();
            // по умолчанию фокус на «Отмена»: случайный Enter ничего не удалит
            dlg.querySelector('[data-role="cancel"]').focus();
        });
    };

    function confirmOpts(el) {
        var d = el.dataset;
        return {
            message: d.confirm,
            object: d.confirmObject || '',
            title: d.confirmTitle || '',
            ok: d.confirmOk || '',
            danger: d.confirmTone !== 'normal',
        };
    }

    // Формы с data-confirm (и кнопки с data-confirm). Слушаем window в фазе перехвата —
    // раньше csrf.js (document), чтобы отменённая отправка не блокировала кнопки «Сохранение…».
    window.addEventListener('submit', function (e) {
        var form = e.target;
        if (!(form instanceof HTMLFormElement)) return;
        var submitter = e.submitter || null;
        var src = submitter && submitter.hasAttribute('data-confirm') ? submitter
            : (form.hasAttribute('data-confirm') ? form : null);
        if (!src) return;
        // подтверждено недавно: пропускаем (csrf.js при устаревшем токене отправляет форму повторно)
        if (form._utiConfirmedAt && Date.now() - form._utiConfirmedAt < 15000) return;

        e.preventDefault();
        e.stopImmediatePropagation();
        Uti.confirm(confirmOpts(src)).then(function (yes) {
            if (!yes) return;
            form._utiConfirmedAt = Date.now();
            if (typeof form.requestSubmit === 'function') {
                form.requestSubmit(submitter && submitter.form === form ? submitter : undefined);
            } else {
                form.submit();
            }
        });
    }, true);

    /* ---------------- Строки-ссылки tr[data-href] ---------------- */
    var INTERACTIVE = 'a,button,input,select,textarea,label,summary,form,[role="button"],[contenteditable="true"]';

    function rowFrom(e) {
        var t = e.target;
        if (!t || !t.closest) return null;
        var row = t.closest('tr[data-href]');
        if (!row) return null;
        var hit = t.closest(INTERACTIVE);
        if (hit && row.contains(hit)) return null;    // своя ссылка/кнопка внутри строки
        return row;
    }
    function selecting() {
        var s = window.getSelection && window.getSelection();
        return s && !s.isCollapsed && String(s).trim() !== '';
    }
    function openRow(row, newTab) {
        var href = row.getAttribute('data-href');
        if (!href) return;
        if (newTab) window.open(href, '_blank', 'noopener');
        else window.location.href = href;
    }

    document.addEventListener('click', function (e) {
        var a = e.target && e.target.closest && e.target.closest('a[aria-disabled="true"]');
        if (a) { e.preventDefault(); return; }

        if (e.button !== 0) return;
        var row = rowFrom(e);
        if (!row || selecting()) return;
        openRow(row, e.ctrlKey || e.metaKey || e.shiftKey);
    });
    // средняя кнопка: без автопрокрутки и — в новой вкладке
    document.addEventListener('mousedown', function (e) {
        if (e.button === 1 && rowFrom(e)) e.preventDefault();
    });
    document.addEventListener('auxclick', function (e) {
        if (e.button !== 1) return;
        var row = rowFrom(e);
        if (row) { e.preventDefault(); openRow(row, true); }
    });
    document.addEventListener('keydown', function (e) {
        if (e.key !== 'Enter' || e.target.tagName !== 'TR' || !e.target.hasAttribute('data-href')) return;
        e.preventDefault();
        openRow(e.target, e.ctrlKey || e.metaKey);
    });

    // tabindex для строк-ссылок (и для строк, подгруженных позже — pulse.js меняет страницу)
    function enhanceRows(root) {
        (root || document).querySelectorAll('tr[data-href]:not([tabindex])').forEach(function (tr) {
            tr.setAttribute('tabindex', '0');
        });
    }
    document.addEventListener('DOMContentLoaded', function () {
        enhanceRows();
        if ('MutationObserver' in window) {
            var pending = false;
            new MutationObserver(function () {
                if (pending) return;
                pending = true;
                requestAnimationFrame(function () { pending = false; enhanceRows(); });
            }).observe(document.body, { childList: true, subtree: true });
        }
    });
    // вернулись кнопкой «Назад» — подтверждение спрашиваем снова
    window.addEventListener('pageshow', function (e) {
        if (e.persisted) document.querySelectorAll('form').forEach(function (f) { f._utiConfirmedAt = 0; });
    });
})();
