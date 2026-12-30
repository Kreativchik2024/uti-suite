/* ============================================================
   Ввод ПИН сотрудника — одна реализация на весь сайт (без сборки vite).
   Раньше было два своих окна: records/_worker_pin_modal и workstation/select.

   Uti.workerPin.ask('Иванов И.И.') → Promise<{ ok, employeeName, expiresAt, serverNow }>
     ok = false — пользователь закрыл окно (Отмена, Esc, клик мимо).

   Проверяет ПИН сервер (POST records.pinCheck): длина, блокировка после неверных попыток
   и срок подтверждения — только там. Здесь лишь подсказка формата «4–6 цифр» до запроса.
   URL берётся из data-url тега <script> (partials/worker-pin.blade.php).
   Стили — public/css/workflow.css (.ui-pin).
   ============================================================ */
(function () {
    'use strict';

    var Uti = window.Uti = window.Uti || {};
    if (Uti.workerPin) return;

    var script = document.currentScript;
    var url = script ? script.getAttribute('data-url') : '';

    var el = null, who, input, err, okBtn, cancelBtn;
    var pending = null;          // { name, resolve }
    var returnFocus = null;

    function token() {
        var meta = document.querySelector('meta[name="csrf-token"]');
        return (window.csrfToken && window.csrfToken()) || (meta ? meta.getAttribute('content') : '');
    }

    function build() {
        if (el) return;
        el = document.createElement('div');
        el.className = 'ui-pin';
        el.hidden = true;
        el.innerHTML =
            '<div class="ui-pin__card ui-card" role="dialog" aria-modal="true" aria-labelledby="uti-pin-title" aria-describedby="uti-pin-who">'
          +   '<div class="ui-pin__head">'
          +     '<span class="ui-icon-tile ui-icon-tile--sm" aria-hidden="true">'
          +       '<svg class="w-4 h-4" width="16" height="16" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"/></svg>'
          +     '</span>'
          +     '<div><h3 id="uti-pin-title" class="ui-pin__title">ПИН сотрудника</h3>'
          +     '<p id="uti-pin-who" class="ui-pin__who"></p></div>'
          +   '</div>'
            // form="…" отвязывает поле от формы записи: браузер не подставит сюда сохранённый пароль
          +   '<input type="password" class="ui-pin__input" form="uti-pin-detached" inputmode="numeric" maxlength="6"'
          +     ' autocomplete="one-time-code" placeholder="4–6 цифр" aria-label="ПИН сотрудника">'
          +   '<div class="ui-pin__err" role="alert" hidden></div>'
          +   '<div class="ui-pin__actions">'
          +     '<button type="button" class="ui-btn ui-btn--ghost" data-pin-cancel>Отмена</button>'
          +     '<button type="button" class="ui-btn ui-btn--primary" data-pin-ok>Подтвердить</button>'
          +   '</div>'
          + '</div>';
        document.body.appendChild(el);

        who = el.querySelector('.ui-pin__who');
        input = el.querySelector('.ui-pin__input');
        err = el.querySelector('.ui-pin__err');
        okBtn = el.querySelector('[data-pin-ok]');
        cancelBtn = el.querySelector('[data-pin-cancel]');

        okBtn.addEventListener('click', submit);
        cancelBtn.addEventListener('click', function () { close({ ok: false }); });
        el.addEventListener('mousedown', function (e) { if (e.target === el) close({ ok: false }); });
        el.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') { e.preventDefault(); close({ ok: false }); return; }
            if (e.key === 'Enter' && e.target === input) { e.preventDefault(); submit(); return; }
            if (e.key === 'Tab') {                       // фокус не уходит из окна
                var f = [input, cancelBtn, okBtn];
                var i = f.indexOf(document.activeElement);
                if (e.shiftKey && i <= 0) { e.preventDefault(); f[f.length - 1].focus(); }
                else if (!e.shiftKey && i === f.length - 1) { e.preventDefault(); f[0].focus(); }
            }
        });
    }

    function showError(text) {
        err.textContent = text;
        err.hidden = !text;
        input.setAttribute('aria-invalid', text ? 'true' : 'false');
    }

    function close(result) {
        if (!el || el.hidden) return;
        el.hidden = true;
        document.documentElement.classList.remove('ui-pin-open');
        var p = pending;
        pending = null;
        if (returnFocus && document.contains(returnFocus)) { try { returnFocus.focus(); } catch (e) {} }
        returnFocus = null;
        if (p) p.resolve(result);
    }

    function submit() {
        if (!pending) return;
        var pin = (input.value || '').trim();
        if (!/^\d{4,6}$/.test(pin)) { showError('ПИН — 4–6 цифр.'); input.focus(); return; }
        showError('');
        var name = pending.name;

        Uti.request(url, {
            form: { short_name: name, pin: pin, _token: token() },
            busy: [okBtn, input],
            lock: 'worker-pin-check',
        }).then(function (res) {
            if (res.skipped || !pending || pending.name !== name) return;
            if (res.ok && res.data && res.data.ok !== false) {
                close({
                    ok: true,
                    employeeName: (res.data.employee_name || name).trim(),
                    expiresAt: parseInt(res.data.expires_at, 10) || 0,
                    serverNow: parseInt(res.data.server_now, 10) || 0,
                });
            } else {
                showError(res.error || 'ПИН не подошёл.');
                input.value = '';
                input.focus();
            }
        });
    }

    Uti.workerPin = {
        ask: function (name) {
            build();
            if (pending) pending.resolve({ ok: false });   // прошлое окно — отменено новым
            return new Promise(function (resolve) {
                pending = { name: name, resolve: resolve };
                returnFocus = document.activeElement;
                who.textContent = name;
                input.value = '';
                showError('');
                el.hidden = false;
                document.documentElement.classList.add('ui-pin-open');
                setTimeout(function () { input.focus(); }, 30);
            });
        },
        setUrl: function (u) { url = u; },
    };
})();
