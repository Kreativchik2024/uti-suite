/* ============================================================
   Удобство работы мастера и технолога — общий JS (без сборки vite). Стили — public/css/workflow.css.

   <select data-combobox>  — выбор из длинного списка с поиском (исполнители ~300 фамилий).
       Поверх select появляется поле ввода со списком: печатаете часть фамилии — список сужается.
       Клавиатура: ↓/↑ — по списку, Enter — выбрать, Esc — закрыть, Alt+↓ — открыть весь список.
       Значение хранит сам select: форма, проверки и чужие обработчики change (ПИН, дубли) работают
       как раньше. Без JS остаётся обычный select.
   <a data-focus-field="worker1"> — ссылка в сводке ошибок: прокрутить к полю и поставить в него курсор.

   Подключается в layouts/app.blade.php (defer).
   ============================================================ */
(function () {
    'use strict';

    var Uti = window.Uti = window.Uti || {};
    var MAX_SHOWN = 60;      // больше в списке не рисуем — подсказываем уточнить
    var seq = 0;

    function norm(s) {
        return String(s == null ? '' : s).toLowerCase().replace(/ё/g, 'е').replace(/\s+/g, ' ').trim();
    }

    function Combo(select) {
        this.select = select;
        this.id = 'uti-combo-' + (++seq);
        this.open = false;
        this.items = [];          // показанные пункты: { value, text, disabled }
        this.active = -1;
        this.last = null;         // последнее показанное значение select
        this.build();
        this.sync(true);
        var self = this;
        // Значение select могут сменить скрипты (откат при неверном ПИН, Alpine x-model, «Сохранить и добавить ещё»)
        select.addEventListener('change', function () { self.sync(true); });
        this.timer = setInterval(function () {
            if (!document.contains(select)) { clearInterval(self.timer); return; }
            self.sync(false);
        }, 250);
    }

    Combo.prototype.build = function () {
        var s = this.select, self = this;
        var wrap = document.createElement('div');
        wrap.className = 'ui-combo';
        var input = document.createElement('input');
        input.type = 'text';
        input.className = 'ui-combo__input ' + (s.getAttribute('data-combobox-class') || s.className);
        input.setAttribute('role', 'combobox');
        input.setAttribute('aria-autocomplete', 'list');
        input.setAttribute('aria-expanded', 'false');
        input.setAttribute('aria-controls', this.id + '-list');
        input.setAttribute('autocomplete', 'off');
        input.setAttribute('spellcheck', 'false');
        input.placeholder = s.getAttribute('data-combobox-placeholder') || 'Начните вводить фамилию';
        // подпись поля: <label for=…> переносим на поле ввода, иначе — по aria-label
        if (s.id) {
            var label = document.querySelector('label[for="' + s.id + '"]');
            input.id = s.id + '-combo';
            if (label) label.setAttribute('for', input.id);
        }
        var lbl = s.getAttribute('aria-label') || (s.closest('.worker-cell, .ws-slot') && (s.closest('.worker-cell, .ws-slot').querySelector('label') || {}).textContent);
        if (!s.id && lbl) input.setAttribute('aria-label', String(lbl).replace(/\*/g, '').trim());
        if (s.required) input.setAttribute('aria-required', 'true');

        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'ui-combo__toggle';
        btn.tabIndex = -1;
        btn.setAttribute('aria-label', 'Показать весь список');
        btn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M19 9l-7 7-7-7"/></svg>';

        var list = document.createElement('ul');
        list.className = 'ui-combo__list';
        list.id = this.id + '-list';
        list.setAttribute('role', 'listbox');
        list.hidden = true;

        s.classList.add('ui-combo__native');
        s.setAttribute('tabindex', '-1');
        s.setAttribute('aria-hidden', 'true');
        s.parentNode.insertBefore(wrap, s);
        wrap.appendChild(s);              // select остаётся в форме — прозрачным слоем под полем
        wrap.appendChild(input);
        wrap.appendChild(btn);
        wrap.appendChild(list);
        this.wrap = wrap; this.input = input; this.list = list; this.btn = btn;

        input.addEventListener('focus', function () { input.select(); });
        input.addEventListener('input', function () { self.show(input.value); });
        input.addEventListener('keydown', function (e) { self.key(e); });
        input.addEventListener('blur', function () {
            setTimeout(function () {
                if (wrap.contains(document.activeElement)) return;
                // стёрли текст и ушли — исполнитель снят
                if (input.value.trim() === '' && s.value !== '') self.choose('');
                self.close(); self.sync(true);
            }, 120);
        });
        btn.addEventListener('mousedown', function (e) { e.preventDefault(); });
        btn.addEventListener('click', function () {
            if (self.open) { self.close(); return; }
            input.focus(); self.show('');
        });
        list.addEventListener('mousedown', function (e) { e.preventDefault(); });   // фокус остаётся в поле
        list.addEventListener('click', function (e) {
            var li = e.target.closest('[role="option"]');
            if (!li || li.getAttribute('aria-disabled') === 'true') return;
            self.choose(self.items[+li.dataset.i].value);
            self.close();
        });
        // форма сброшена (type=reset) — текст вслед за select
        if (s.form) s.form.addEventListener('reset', function () { setTimeout(function () { self.sync(true); }, 0); });
        // проверка формы (required): select лежит прозрачным под полем — подсказка браузера встаёт на место поля
        s.addEventListener('invalid', function () { wrap.classList.add('is-invalid'); });
    };

    Combo.prototype.options = function () {
        return Array.prototype.map.call(this.select.options, function (o) {
            return { value: o.value, text: (o.textContent || '').trim(), disabled: o.disabled };
        });
    };

    Combo.prototype.sync = function (force) {
        var s = this.select;
        var v = s.value;
        this.input.disabled = s.disabled;
        this.btn.disabled = s.disabled;
        if (!force && v === this.last) return;
        this.last = v;
        if (this.open && !force) return;      // не мешаем набирать
        var o = s.selectedIndex >= 0 ? s.options[s.selectedIndex] : null;
        this.input.value = o && o.value !== '' ? (o.textContent || '').trim() : '';
        if (v) this.wrap.classList.remove('is-invalid');
    };

    Combo.prototype.show = function (query) {
        var q = norm(query);
        var all = this.options();
        var empty = all.filter(function (o) { return o.value === ''; })[0];
        var starts = [], contains = [];
        all.forEach(function (o) {
            if (o.value === '') return;
            var t = norm(o.text);
            if (!q) { starts.push(o); return; }
            var i = t.indexOf(q);
            if (i === 0 || t.indexOf(' ' + q) > -1) starts.push(o);
            else if (i > -1) contains.push(o);
        });
        var found = starts.concat(contains);
        var more = Math.max(0, found.length - MAX_SHOWN);
        this.items = (empty && !q ? [{ value: '', text: 'Не выбран', disabled: false, clear: true }] : []).concat(found.slice(0, MAX_SHOWN));

        var html = '';
        var cur = this.select.value;
        var self = this;
        this.items.forEach(function (o, i) {
            html += '<li role="option" id="' + self.id + '-o' + i + '" data-i="' + i + '"'
                + ' class="ui-combo__opt' + (o.clear ? ' ui-combo__opt--clear' : '') + '"'
                + ' aria-selected="' + (o.value === cur ? 'true' : 'false') + '"'
                + (o.disabled ? ' aria-disabled="true"' : '') + '>' + esc(o.text) + '</li>';
        });
        if (!found.length) html += '<li class="ui-combo__empty" role="presentation">Никого не нашлось — проверьте фамилию</li>';
        else if (more) html += '<li class="ui-combo__empty" role="presentation">Ещё ' + more + ' — уточните фамилию</li>';
        this.list.innerHTML = html;
        this.list.hidden = false;
        this.open = true;
        this.input.setAttribute('aria-expanded', 'true');
        // активный пункт: текущий выбор, иначе первый доступный найденный
        var start = -1;
        for (var i = 0; i < this.items.length; i++) {
            if (this.items[i].disabled) continue;
            if (!q && this.items[i].value === cur) { start = i; break; }
            if (start === -1 && (q || !this.items[i].clear)) start = i;
        }
        this.move(start, true);
    };

    Combo.prototype.close = function () {
        if (!this.open) return;
        this.open = false;
        this.list.hidden = true;
        this.active = -1;
        this.input.setAttribute('aria-expanded', 'false');
        this.input.removeAttribute('aria-activedescendant');
    };

    Combo.prototype.move = function (i, absolute) {
        var n = this.items.length;
        if (!n) { this.active = -1; return; }
        var idx = absolute ? i : this.active + i;
        var step = absolute ? 1 : (i < 0 ? -1 : 1);
        for (var k = 0; k < n && idx >= 0 && idx < n && this.items[idx].disabled; k++) idx += step;
        if (idx < 0 || idx >= n || this.items[idx].disabled) { if (!absolute) return; idx = -1; }
        var prev = this.list.querySelector('.is-active');
        if (prev) prev.classList.remove('is-active');
        this.active = idx;
        if (idx < 0) { this.input.removeAttribute('aria-activedescendant'); return; }
        var li = this.list.querySelector('[data-i="' + idx + '"]');
        if (li) {
            li.classList.add('is-active');
            this.input.setAttribute('aria-activedescendant', li.id);
            if (li.scrollIntoView) li.scrollIntoView({ block: 'nearest' });
        }
    };

    Combo.prototype.choose = function (value) {
        var s = this.select;
        if (s.value !== value) {
            s.value = value;
            s.dispatchEvent(new Event('input', { bubbles: true }));
            s.dispatchEvent(new Event('change', { bubbles: true }));   // ПИН, дубли, Alpine x-model
        }
        this.sync(true);   // обработчик мог откатить выбор (нет ПИН, занят) — показываем, что в select
    };

    Combo.prototype.key = function (e) {
        switch (e.key) {
            case 'ArrowDown':
                e.preventDefault();
                if (!this.open) { this.show(e.altKey ? '' : this.input.value === this.selectedText() ? '' : this.input.value); return; }
                this.move(1);
                break;
            case 'ArrowUp':
                e.preventDefault();
                if (this.open) this.move(-1);
                break;
            case 'Enter':
                if (!this.open) return;          // закрытый список — Enter отправляет форму, как обычно
                e.preventDefault();
                if (this.active > -1) { this.choose(this.items[this.active].value); this.close(); }
                break;
            case 'Escape':
                if (!this.open) return;
                e.preventDefault();
                e.stopPropagation();
                this.close(); this.sync(true);
                break;
            case 'Tab':
                this.close();
                break;
        }
    };

    Combo.prototype.selectedText = function () {
        var o = this.select.selectedIndex >= 0 ? this.select.options[this.select.selectedIndex] : null;
        return o && o.value !== '' ? (o.textContent || '').trim() : '';
    };

    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    Uti.combobox = function (root) {
        (root || document).querySelectorAll('select[data-combobox]:not([data-combobox-ready])').forEach(function (s) {
            s.setAttribute('data-combobox-ready', '');
            s.comboboxUi = new Combo(s);
        });
    };

    /* ---------------- Сводка ошибок: ссылка ведёт к полю ---------------- */
    document.addEventListener('click', function (e) {
        var a = e.target.closest && e.target.closest('[data-focus-field]');
        if (!a) return;
        var name = a.getAttribute('data-focus-field');
        var form = a.closest('form') || document;
        var field = form.querySelector('[name="' + name + '"]') || form.querySelector('[name="' + name + '[]"]');
        if (!field) return;
        e.preventDefault();
        var target = field.comboboxUi ? field.comboboxUi.input : field;
        var box = target.closest('.worker-cell, [data-field-wrap], div') || target;
        if (box.scrollIntoView) box.scrollIntoView({ block: 'center', behavior: 'smooth' });
        setTimeout(function () { try { target.focus({ preventScroll: true }); } catch (x) { target.focus(); } }, 250);
    });

    function init() { Uti.combobox(document); }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
})();
