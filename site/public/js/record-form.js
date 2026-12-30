/* Форма записи: поиск по таблице, подсказки, выбор исполнителей (resources/views/records/_form.blade.php). */
document.addEventListener('DOMContentLoaded', function () {
    // Возврат к форме суперадмина — новая отправка. Двойной клик сохраняет прежний номер.
    const token = document.querySelector('input[data-renew-on-return]');
    if (token) {
        window.addEventListener('pageshow', function (event) {
            if (!event.persisted && performance.getEntriesByType('navigation')[0]?.type !== 'back_forward') return;
            const bytes = crypto.getRandomValues(new Uint8Array(16));
            token.value = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
        });
    }

    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return { '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' }[c];
        });
    }

    document.querySelectorAll('.lookup-input:not([disabled])').forEach(function (input) {
        var timer = null;
        var resultEl = input.parentElement.querySelector('.lookup-result');
        if (!resultEl) return;

        // Подставить полный номер (нашли по последним символам или выбрали из вариантов)
        resultEl.addEventListener('click', function (e) {
            var btn = e.target.closest('[data-lookup-fill]');
            if (!btn) return;
            e.preventDefault();
            input.value = btn.dataset.lookupFill;
            input.dispatchEvent(new Event('input', { bubbles: true }));
            input.dispatchEvent(new Event('change', { bubbles: true }));
        });

        function fillBtn(serial, text) {
            return '<button type="button" data-lookup-fill="' + esc(serial) + '" class="ml-1 px-1.5 py-0.5 rounded border border-current font-mono text-xs hover:opacity-80">'
                + esc(text || serial) + '</button>';
        }

        function render(data) {
            if (data && !data.found && data.candidates && data.candidates.length) {
                resultEl.innerHTML = '<div class="inline-flex flex-wrap items-center gap-1 px-2.5 py-1 rounded-md border bg-amber-50 border-amber-200 text-xs text-amber-800">'
                    + '<span>Подходит несколько — выберите или введите больше символов:</span>'
                    + data.candidates.map(function (s) { return fillBtn(s); }).join('')
                    + '</div>';
                return;
            }
            if (!data || !data.found) {
                resultEl.innerHTML = '<div class="inline-flex flex-wrap items-center gap-2 px-2.5 py-1 rounded-md border bg-gray-50 border-gray-200 text-xs text-gray-500">Не найдено в таблице</div>';
                return;
            }
            var isGreen = data.health === 'green';
            var cls = isGreen ? 'bg-emerald-50 border-emerald-200 text-emerald-800' : 'bg-red-50 border-red-200 text-red-800';
            var icon = isGreen ? '✓' : '✗';
            resultEl.innerHTML =
                '<div class="inline-flex flex-wrap items-center gap-2 px-2.5 py-1 rounded-md border ' + cls + ' text-xs font-medium">'
                + '<span class="font-bold">' + icon + '</span>'
                + (data.caption ? '<span class="opacity-70">' + esc(data.caption) + ':</span>' : '')
                + '<span>' + esc(data.workers || data.worker1 || '—') + '</span>'
                + '<span class="opacity-50">·</span>'
                + '<span>' + esc(data.record_date || '—') + '</span>'
                + '<span class="opacity-50">·</span>'
                + '<span>' + esc(data.status_text || '') + '</span>'
                + '</div>'
                + (data.by_suffix && data.serial
                    ? '<div class="mt-1 text-xs" style="color: var(--ui-text-2)"><span class="opacity-70">Полный номер:</span> <span class="font-mono">'
                        + esc(data.serial) + '</span>' + fillBtn(data.serial, 'Подставить') + '</div>'
                    : '')
                + (data.details || []).map(function (d) {
                    return '<div class="mt-1 text-xs" style="color: var(--ui-text-2)"><span class="opacity-70">'
                        + esc(d.label) + ':</span> ' + esc(d.value) + '</div>';
                }).join('');
        }

        function doLookup() {
            var val = input.value.trim();
            if (val === '') { resultEl.innerHTML = ''; return; }
            var url = input.dataset.lookupUrl + '?field=' + encodeURIComponent(input.dataset.lookupField) + '&value=' + encodeURIComponent(val);
            // общая обёртка запросов — public/js/interaction.js (фоновая подсказка: без курсора ожидания)
            Uti.request(url, { quiet: true }).then(function (res) {
                if (res.status === 0) { resultEl.innerHTML = ''; return; }
                render(res.ok ? res.data : null);
            });
        }

        input.addEventListener('input', function () {
            clearTimeout(timer);
            timer = setTimeout(doLookup, 400);
        });
    });

    // --- «Уже был на проверке»: номер модуля уже есть в этой вкладке (поля с 'seen' в config/sheets.php) ---
    document.querySelectorAll('[data-seen]').forEach(function (box) {
        var form = box.closest('form');
        var input = form && form.querySelector('[name="' + box.dataset.seen + '"]');
        if (!input || input.disabled) return;
        var timer = null, last = null;

        function times(n) {
            var d = n % 10, h = n % 100;
            return n + (d >= 2 && d <= 4 && (h < 12 || h > 14) ? ' раза' : ' раз');
        }

        function load() {
            clearTimeout(timer);
            var val = input.value.trim();
            if (val === last) return;
            last = val;
            box.innerHTML = '';
            if (val === '') return;
            var url = box.dataset.url + '?field=' + encodeURIComponent(box.dataset.seen) + '&value=' + encodeURIComponent(val)
                + (box.dataset.except ? '&except=' + encodeURIComponent(box.dataset.except) : '');
            Uti.request(url, { quiet: true }).then(function (res) {
                if (val !== last) return;                       // номер уже изменили — ответ устарел
                if (!res.ok || !res.data) { last = null; return; }
                var d = res.data;
                if (!d.count) return;
                var good = d.health === 'green';
                box.innerHTML = '<div class="px-2.5 py-1.5 rounded-md border text-xs '
                    + (good ? 'bg-amber-50 border-amber-200 text-amber-800' : 'bg-red-50 border-red-200 text-red-800') + '">'
                    + '<b>Уже был на проверке: ' + times(d.count) + '.</b> Последняя — '
                    + esc(d.record_date || '—') + ' · ' + esc(d.workers || '—') + ' · ' + esc(d.status_text || '')
                    + (d.url ? ' <a href="' + esc(d.url) + '" target="_blank" rel="noopener" class="underline font-semibold">открыть запись ↗</a>' : '')
                    + '</div>';
            });
        }

        input.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(load, 400); });
        input.addEventListener('change', load);
        load();   // правка записи или возврат формы с ошибкой — номер уже введён
    });

    // --- ПГП: номер борта уникален по первым шести цифрам после Z ---
    document.querySelectorAll('[data-board-number-duplicate]').forEach(function (box) {
        var form = box.closest('form');
        var input = form && form.querySelector('[name="board_number"]');
        if (!input || input.disabled) return;
        var buttons = Array.prototype.slice.call(form.querySelectorAll('button[type="submit"]'));
        var timer = null, version = 0, checking = false, duplicate = false;

        function keyOf(value) {
            var compact = String(value || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
            var match = compact.match(/Z(\d{6})/);
            return match ? match[1] : '';
        }

        function blockButtons(block) {
            buttons.forEach(function (button) {
                if (block && !button.disabled) {
                    button.disabled = true;
                    button.dataset.boardDuplicateDisabled = '1';
                } else if (!block && button.dataset.boardDuplicateDisabled) {
                    button.disabled = false;
                    delete button.dataset.boardDuplicateDisabled;
                }
            });
        }

        function load() {
            clearTimeout(timer);
            var val = input.value.trim();
            var key = keyOf(val);
            var current = ++version;
            duplicate = false;
            checking = false;
            blockButtons(false);
            box.innerHTML = '';
            input.removeAttribute('aria-invalid');
            input.setCustomValidity('');
            if (!key) return;

            checking = true;
            input.setCustomValidity('Подождите: проверяем номер борта.');
            var url = box.dataset.url + '?value=' + encodeURIComponent(val)
                + (box.dataset.except ? '&except=' + encodeURIComponent(box.dataset.except) : '');
            Uti.request(url, { quiet: true }).then(function (res) {
                if (current !== version) return;
                checking = false;
                if (!res.ok || !res.data) { input.setCustomValidity(''); return; }
                duplicate = res.data.duplicate === true;
                if (!duplicate) { input.setCustomValidity(''); return; }

                var message = String(res.data.message || 'Такой борт уже внесён. Сохранение запрещено.');
                input.setAttribute('aria-invalid', 'true');
                input.setCustomValidity(message);
                blockButtons(true);
                box.innerHTML = '<div class="px-2.5 py-1.5 rounded-md border text-xs bg-red-50 border-red-200 text-red-800">'
                    + '<b>' + esc(message) + '</b>'
                    + (res.data.url ? ' <a href="' + esc(res.data.url) + '" target="_blank" rel="noopener" class="underline font-semibold">открыть запись ↗</a>' : '')
                    + '</div>';
            });
        }

        input.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(load, 300); });
        input.addEventListener('change', load);
        form.addEventListener('submit', function (e) {
            if (!checking && !duplicate) return;
            e.preventDefault();
            input.reportValidity();
        });
        load();
    });

    // --- Указан код неисправности — итог проверки сам становится «Неисправен» ('fault_sets'; сервер делает то же) ---
    document.querySelectorAll('[data-fault-sets]').forEach(function (note) {
        var form = note.closest('form');
        var target = form && form.querySelector('[name="' + note.dataset.faultSets + '"]');
        var codeEl = form && form.querySelector('[name="fault_code"]');
        if (!target || !codeEl) return;
        var bad = note.dataset.value, on = false, before = null;

        function set(value) {
            if (target.value === value) return;
            target.value = value;
            target.dispatchEvent(new Event('change', { bubbles: true }));
        }

        function apply(code) {
            var now = String(code || '').trim() !== '';
            if (now === on) return;
            on = now;
            note.hidden = !on;
            if (on) { before = target.value; set(bad); }
            else if (before !== null) { set(before); before = null; }   // код убрали — как было до него
        }

        form.addEventListener('fault-code-changed', function (e) { apply(e.detail && e.detail.value); });
        // Пока код указан, другой итог выбрать нельзя
        target.addEventListener('change', function () { if (on) set(bad); });
        apply(codeEl.value);
    });

    // --- ПГП: «Что известно об этом борте» — при вводе моторамы, фюзеляжа или номеров периферии ---
    (function () {
        var box = document.querySelector('[data-board-journal]');
        if (!box) return;
        var form = box.closest('form');
        var names = ['frame_serial', 'fuselage_number', 'manet_number', 'cross3_number', 'bracket_serial'];
        var timer = null, last = null;

        function load() {
            var params = new URLSearchParams();
            names.forEach(function (n) {
                var el = form && form.querySelector('[name="' + n + '"]');
                var v = el ? String(el.value || '').trim() : '';
                if (v) params.set(n, v);
            });
            var query = params.toString();
            if (query === last) return;
            last = query;
            if (!query) { box.innerHTML = ''; return; }
            Uti.request(box.dataset.url + '?' + query + (box.dataset.except ? '&except=' + encodeURIComponent(box.dataset.except) : ''), { accept: 'html', quiet: true })
                .then(function (res) {
                    if (res.status === 0) return;                       // нет связи — оставляем как было
                    if (params.toString() === last) { box.innerHTML = res.ok ? String(res.data || '') : ''; prefill(); }
                });
        }

        // Борт вернулся после ремонта — данные борта из прошлой записи в ПУСТЫЕ поля (введённое не трогаем)
        function prefill() {
            var src = box.querySelector('[data-board-prefill]');
            if (!src || !form) return;
            var data;
            try { data = JSON.parse(src.getAttribute('data-board-prefill') || '{}'); } catch (e) { return; }
            Object.keys(data).forEach(function (name) {
                var el = form.querySelector('[name="' + name + '"]:not([type=hidden])');
                if (!el || el.disabled || el.readOnly || String(el.value || '').trim() !== '') return;
                if (el.tagName === 'SELECT' && !Array.prototype.some.call(el.options, function (o) { return o.value === String(data[name]); })) return;
                el.value = data[name];
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            });
        }

        names.forEach(function (n) {
            var el = form && form.querySelector('[name="' + n + '"]');
            if (!el) return;
            el.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(load, 500); });
            el.addEventListener('change', load);
        });
        load();   // при правке записи — сразу по уже введённым номерам
    })();

    // --- МАСКА IP: в поле последнего октета — только цифры ---
    document.querySelectorAll('input[data-ip-suffix]').forEach(function (inp) {
        inp.addEventListener('input', function () {
            var clean = inp.value.replace(/\D+/g, '').slice(0, 3);
            if (clean !== inp.value) inp.value = clean;
        });
    });

    // --- ЗАВИСИМЫЕ ПОЛЯ: блок «показать после заполнения» и «обязательно, если …» ---
    (function () {
        var form = document.querySelector('.record-form-card') && document.querySelector('.record-form-card').closest('form');
        if (!form) return;

        function valueOf(field) {
            var el = form.querySelector('[name="' + field + '"]');
            return el ? String(el.value || '').trim() : '';
        }

        function sync() {
            form.querySelectorAll('[data-show-when-filled]').forEach(function (block) {
                block.hidden = valueOf(block.dataset.showWhenFilled) === '';
            });

            form.querySelectorAll('[data-required-when-field]').forEach(function (wrap) {
                var on = valueOf(wrap.dataset.requiredWhenField) === wrap.dataset.requiredWhenValue;
                if (wrap.dataset.requiredUnless) on = !on;   // «обязательно, кроме этого значения»
                var input = wrap.querySelector('input[name], select[name], textarea[name]');
                if (input && !input.disabled) input.required = on;
                var badge = wrap.querySelector('[data-required-badge]');
                if (badge) badge.hidden = !on;
            });
        }

        var watched = {};
        form.querySelectorAll('[data-show-when-filled]').forEach(function (b) { watched[b.dataset.showWhenFilled] = true; });
        form.querySelectorAll('[data-required-when-field]').forEach(function (w) { watched[w.dataset.requiredWhenField] = true; });
        Object.keys(watched).forEach(function (field) {
            var el = form.querySelector('[name="' + field + '"]');
            if (el) { el.addEventListener('change', sync); el.addEventListener('input', sync); }
        });
        sync();
    })();

    // --- ПРОВЕРКА НА ДУБЛИКАТЫ (для всех пользователей) ---
    var workerSelects = document.querySelectorAll('select[data-worker-field]');
    workerSelects.forEach(function (select) {
        select.dataset.prevValue = select.value;
        select.addEventListener('change', function () {
            var val = select.value;
            if (!val) {
                select.dataset.prevValue = '';
                return;
            }
            
            var isDup = false;
            workerSelects.forEach(function (other) {
                if (other !== select && other.value === val) {
                    isDup = true;
                }
            });

            if (isDup) {
                select.value = select.dataset.prevValue || '';
                var cell = select.closest('.worker-cell');
                var badge = cell ? cell.querySelector('.worker-pin-badge') : null;
                if (badge) {
                    badge.innerHTML = '<span class="text-[11px] text-red-600 font-medium">✗ Уже выбран</span>';
                    setTimeout(function(){ badge.innerHTML = ''; }, 2500);
                } else {
                    alert('Этот исполнитель уже выбран в другом поле.');
                }
            } else {
                select.dataset.prevValue = val;
            }
        });
    });
});
