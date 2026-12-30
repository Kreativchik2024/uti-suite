(() => {
    const root = document.getElementById('fault-editor');
    if (!root) return;
    const get = selector => root.querySelector(selector);
    const all = selector => [...root.querySelectorAll(selector)];
    const normalize = value => value.toLowerCase().replaceAll('ё', 'е').trim();
    const nodes = all('[data-node]');
    const toggle = node => node.querySelector(':scope > .fc-node__row > .fc-node__toggle');
    const stateKey = `fault-tree:${location.pathname}${location.search}`;
    let branches = {};
    try { branches = JSON.parse(sessionStorage.getItem(stateKey)) || {}; } catch {}
    const remember = () => {
        try { sessionStorage.setItem(stateKey, JSON.stringify(branches)); } catch {}
    };
    function expand(node, open, save = false) {
        const button = toggle(node);
        if (button.disabled) return;
        button.setAttribute('aria-expanded', String(open));
        node.querySelector('.fc-node__name').setAttribute('aria-expanded', String(open));
        if (save) branches[node.dataset.node] = open;
    }
    for (const node of nodes) {
        branches[node.dataset.node] ??= toggle(node).getAttribute('aria-expanded') === 'true';
    }
    const entries = all('.fc-code[data-id]').map(row => {
        const node = row.closest('[data-node]');
        const text = selector => row.querySelector(selector)?.textContent.trim() || '';
        const code = text('.fc-code__code');
        const description = text('.ft-description');
        const hint = text('.fc-code__hint');
        const path = node.dataset.label;
        const section = row.dataset.section;
        return {
            row, node, code, description, hint, section, path, id: row.dataset.id,
            active: !row.classList.contains('is-off'), review: !!row.querySelector('.ui-badge-warn'),
            check: row.querySelector('input[type=checkbox]'),
            label: `${code} · ${description || 'Без описания'} — ${path}`,
            search: normalize(`${code} ${description} ${hint} ${path}`),
        };
    });
    const search = get('#ft-search');
    const status = get('#ft-status');
    const picked = () => entries.filter(item => item.check.checked);
    function filter() {
        if (!search) return;
        const query = normalize(search.value);
        const words = query.split(/\s+/);
        const matches = text => words.every(word => text.includes(word));
        const filtering = query || status.value;
        const visible = new Set();
        let count = 0;
        for (const item of entries) {
            const ok = !status.value || (status.value === 'review' && item.review)
                || (status.value === 'off' && !item.active) || (status.value === 'picked' && item.check.checked);
            item.row.hidden = !ok || !matches(item.search);
            if (!item.row.hidden) {
                visible.add(item.node);
                count++;
            }
        }
        for (let i = nodes.length - 1; i >= 0; i--) {
            const node = nodes[i];
            node.hidden = !!filtering && !visible.has(node) && (!!status.value || !matches(normalize(node.dataset.label)));
            if (!node.hidden) visible.add(node.parentElement.closest('[data-node]'));
            expand(node, filtering ? true : branches[node.dataset.node]);
        }
        const selected = picked().length;
        get('#ft-count').textContent = `Кодов: ${count} из ${entries.length} `;
        get('#ft-merge').disabled = !selected;
        get('#ft-move').disabled = !selected;
        get('#ft-merge').textContent = selected ? `Объединить (${selected})` : 'Объединить';
        get('#ft-unpick').hidden = !selected;
    }
    search?.addEventListener('input', filter);
    status?.addEventListener('change', filter);
    get('#ft-clear')?.addEventListener('click', () => {
        search.value = status.value = '';
        filter();
        search.focus();
    });
    get('#ft-unpick')?.addEventListener('click', () => {
        for (const item of picked()) item.check.checked = false;
        if (status.value === 'picked') status.value = '';
        filter();
    });
    root.addEventListener('change', event => {
        if (event.target.matches('.fc-code input[type=checkbox]')) filter();
    });
    filter();

    const editor = get('#ft-edit');
    const editForm = editor.querySelector('form');
    const createUrl = editForm.action;
    function edit(item, group = '') {
        const fields = editForm.elements;
        const groupId = item?.node.dataset.node || group;
        editForm.action = item?.row.dataset.url || createUrl;
        fields._method.disabled = !item;
        fields.group_id.value = groupId === '0' ? '' : groupId;
        fields.section_id.value = item?.section || '';
        fields.is_active.checked = item?.active ?? true;
        fields.description.required = !item;
        for (const key of ['code', 'description', 'hint']) fields[key].value = item?.[key] || '';
        get('#ft-title').textContent = item ? `Изменить ${item.code}` : 'Добавить код';
        get('#ft-active').hidden = !item;
        const remove = get('#ft-delete');
        remove.hidden = !item;
        remove.onclick = item ? () => get(`#ft-delete-${item.id}`).requestSubmit() : null;
        get('#ft-warning').hidden = true;
        fields.code.oninput = () => { get('#ft-warning').hidden = !item || item.code === fields.code.value.trim(); };
        fields.group_id.onchange = () => { fields.code.required = !!item || !fields.group_id.value; };
        fields.group_id.onchange();
        editor.showModal();
        fields.description.focus();
    }
    function revealGroup(id) {
        id ||= '0';
        while (id) {
            branches[id] = true;
            id = get(`[data-node="${id}"]`)?.parentElement.closest('[data-node]')?.dataset.node;
        }
        remember();
    }
    editForm.addEventListener('submit', () => revealGroup(editForm.elements.group_id.value));
    if (root.dataset.highlight) {
        const ids = new Set(root.dataset.highlight.split(','));
        const results = entries.filter(entry => ids.has(entry.id));
        if (results.length) {
            revealGroup(results[0].node.dataset.node);
            filter();
            results.forEach(entry => entry.row.classList.add('ft-result'));
            requestAnimationFrame(() => results[0].row.scrollIntoView({block: 'center'}));
            root.addEventListener('pointerdown', () => {
                results.forEach(entry => entry.row.classList.remove('ft-result'));
            }, {once: true});
        }
    }
    if (entries.length) window.initFaultMove({root, entries, picked, expand, revealGroup});

    const dialog = get('#ft-combine');
    const mergeForm = dialog.querySelector('form');
    const submit = mergeForm.querySelector('[type=submit]');
    const lookup = dialog.querySelector('[type=search]');
    let selection = [];
    let target = null;
    const auto = get('#ft-auto');
    let nextCode = null;
    let revision = 0;
    async function updateNumber() {
        const request = ++revision;
        nextCode = null;
        submit.disabled = true;
        if (!target) return;
        const label = get('#ft-number');
        if (auto.checked) {
            label.textContent = 'Подбираем свободный номер…';
            try {
                const response = await fetch(target.node.dataset.next, {headers: {Accept: 'application/json'}, cache: 'no-store'});
                if (!response.ok) throw new Error();
                const {code} = await response.json();
                if (request !== revision) return;
                if (!code || code.length > 100) throw new Error();
                nextCode = code;
            } catch {
                if (request === revision) label.textContent = 'Не удалось получить номер. Повторите выбор или оставьте текущий номер.';
                return;
            }
        }
        label.textContent = nextCode ? `Итоговый код: ${target.code} → ${nextCode}` : `Итоговый код: ${target.code}`;
        submit.disabled = false;
    }
    auto.addEventListener('change', updateNumber);
    function preview(item) {
        target = item;
        const sources = selection.filter(entry => entry !== item);
        get('#ft-choice').hidden = !!item;
        get('#ft-preview').hidden = get('#ft-notice').hidden = !item;
        get('#ft-kept').textContent = item?.label || '';
        get('#ft-caption').textContent = item ? 'Будут заменены и удалены' : 'Выбрано для объединения';
        get('#ft-sources').replaceChildren(...sources.map(source => {
            const li = document.createElement('li');
            li.textContent = source.label;
            return li;
        }));
        auto.checked = !!item?.node.dataset.next;
        get('#ft-number-mode').hidden = !auto.checked;
        updateNumber();
        if (item) get('#ft-back').focus();
    }
    function options() {
        const q = normalize(lookup.value);
        const choices = [...selection, ...entries.filter(entry => !selection.includes(entry))]
            .filter(entry => entry.active && entry.section === selection[0].section
                && !(selection.length === 1 && selection[0] === entry) && entry.search.includes(q));
        const list = get('#ft-options');
        list.replaceChildren(...choices.map(entry => {
            const button = document.createElement('button');
            button.type = 'button';
            button.textContent = entry.label;
            button.onclick = () => preview(entry);
            return button;
        }));
        if (!choices.length) list.textContent = 'Нет подходящих кодов. Проверьте поиск и участок.';
    }
    function merge(items) {
        if (!items.length) return;
        if (items.length > 50) return alert('За раз можно выбрать до 50 кодов.');
        if (items.some(item => item.section !== items[0].section)) return alert('Выберите коды одного участка.');
        selection = items;
        lookup.value = '';
        const best = items.length > 1 && items.filter(entry => entry.active).sort((a, b) =>
            Number(a.review) - Number(b.review) || a.code.localeCompare(b.code, 'ru', {numeric: true}))[0];
        preview(best || null);
        if (!best) options();
        dialog.showModal();
    }
    lookup.addEventListener('input', options);
    lookup.addEventListener('keydown', event => {
        if (event.key === 'Enter') event.preventDefault();
    });
    get('#ft-back').onclick = () => { preview(null); options(); lookup.focus(); };
    mergeForm.addEventListener('submit', event => {
        if (!target || submit.disabled || (auto.checked && !nextCode)) return event.preventDefault();
        const sources = selection.filter(entry => entry !== target);
        mergeForm.action = sources[0].row.dataset.action;
        const field = (name, value) => {
            const input = document.createElement('input');
            Object.assign(input, {type: 'hidden', name, value});
            mergeForm.append(input);
        };
        field('target', target.code);
        field('target_id', target.id);
        if (nextCode) {
            field('next_code', nextCode);
            field('next_group', target.node.dataset.node);
        }
        revealGroup(target.node.dataset.node);
        sources.forEach((source, i) => {
            if (i) field('extra[]', source.id);
            field('expected[]', source.code);
        });
        submit.disabled = true;
    });
    root.addEventListener('click', event => {
        const button = event.target.closest('button');
        if (!button) return;
        const data = button.dataset;
        if (button.matches('.fc-node__toggle, .fc-node__name')) {
            const node = button.closest('[data-node]');
            expand(node, toggle(node).getAttribute('aria-expanded') !== 'true', true);
            remember();
        } else if ('expand' in data) {
            nodes.forEach(node => expand(node, data.expand === '1', true));
            remember();
        } else if ('add' in data) edit(null, data.add);
        else if (button.matches('.ft-open')) edit(entries.find(item => item.row.contains(button)));
        else if ('edit' in data) edit(entries.find(item => item.id === data.edit));
        else if ('files' in data) get('#ft-files').showModal();
        else if ('close' in data) button.closest('dialog').close();
        else if ('merge' in data) merge(entries.filter(item => item.id === data.merge));
        else if (button.id === 'ft-merge') merge(picked());
    });
})();
