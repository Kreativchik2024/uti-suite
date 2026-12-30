window.initFaultMove = function ({root, entries, picked, expand, revealGroup}) {
    const dialog = root.querySelector('#ft-transfer');
    const form = dialog.querySelector('form');
    const destination = form.elements.group_id;
    const submit = form.querySelector('[type=submit]');
    const payload = root.querySelector('#ft-payload');
    let moving = [];
    function validate() {
        submit.disabled = destination.selectedIndex < 0 ||
            moving.every(item => item.node.dataset.node === (destination.value || '0'));
    }
    function prepare(items, node = null) {
        if (!items.length) return;
        if (items.length > 100) return alert('За раз можно перенести до 100 кодов.');
        moving = items;
        destination.value = node ? (node.dataset.node === '0' ? '' : node.dataset.node) : '-1';
        root.querySelector('#ft-moving').textContent = items.map(item => item.code).join(', ');
        validate();
        if (node && items.length === 1 && !submit.disabled) form.requestSubmit();
        else dialog.showModal();
    }
    destination.addEventListener('change', validate);
    form.addEventListener('submit', event => {
        if (submit.disabled) return event.preventDefault();
        payload.replaceChildren();
        moving.forEach((item, index) => {
            for (const [key, value] of Object.entries({id: item.id, from: item.node.dataset.node, code: item.code})) {
                const input = document.createElement('input');
                Object.assign(input, {type: 'hidden', name: `items[${index}][${key}]`, value});
                payload.append(input);
            }
        });
        revealGroup(destination.value);
        submit.disabled = true;
    });
    root.querySelector('#ft-move').onclick = () => prepare(picked());
    function selection(handle) {
        const item = entries.find(entry => entry.row.contains(handle));
        return item.check.checked ? picked() : [item];
    }

    let drag;
    let suppressClick = false;
    root.addEventListener('click', event => {
        const handle = event.target.closest('.ft-grip');
        if (handle && (!suppressClick || event.detail === 0)) prepare(selection(handle));
    });
    function track() {
        const {x, y, ghost, items} = drag;
        const dy = y < 90 ? -12 : y > innerHeight - 60 ? 12 : 0;
        if (dy) window.scrollBy(0, dy);
        ghost.style.transform = `translate3d(${Math.max(4, Math.min(x + 12, innerWidth - ghost.offsetWidth - 8))}px,${Math.max(0, y - 45)}px,0)`;
        const node = document.elementFromPoint(x, y)?.closest('.fc-tree [data-node]');
        const target = node && items.some(item => item.node !== node) ? node : null;
        if (target !== drag.target) {
            drag.target?.classList.remove('ft-drop');
            clearTimeout(drag.open);
            drag.target = target;
            if (target) {
                target.classList.add('ft-drop');
                drag.open = setTimeout(() => expand(target, true), 550);
            }
            ghost.textContent = drag.label + (target ? ` → ${target.dataset.label}` : '');
        }
        drag.frame = requestAnimationFrame(track);
    }
    function finish(drop) {
        if (!drag) return;
        const {handle, id, items, ghost, target, frame, open} = drag;
        drag = null;
        cancelAnimationFrame(frame);
        clearTimeout(open);
        target?.classList.remove('ft-drop');
        ghost?.remove();
        items.forEach(item => item.row.classList.remove('ft-dragging'));
        if (handle.hasPointerCapture(id)) handle.releasePointerCapture(id);
        if (drop && ghost && target) prepare(items, target);
    }
    root.addEventListener('pointerdown', event => {
        const handle = event.target.closest('.ft-grip');
        if (!handle || drag || event.button !== 0 || !event.isPrimary) return;
        suppressClick = false;
        handle.setPointerCapture(event.pointerId);
        drag = {handle, id: event.pointerId, items: selection(handle), startX: event.clientX, startY: event.clientY};
    });
    root.addEventListener('pointermove', event => {
        if (event.pointerId !== drag?.id) return;
        drag.x = event.clientX;
        drag.y = event.clientY;
        if (drag.ghost || Math.hypot(drag.x - drag.startX, drag.y - drag.startY) < 6) return;
        suppressClick = true;
        drag.ghost = document.createElement('div');
        drag.ghost.className = 'ft-ghost';
        drag.label = drag.items.length === 1 ? drag.items[0].code : `Кодов: ${drag.items.length}`;
        drag.ghost.textContent = drag.label;
        document.body.append(drag.ghost);
        drag.items.forEach(item => item.row.classList.add('ft-dragging'));
        track();
    });
    root.addEventListener('pointerup', event => {
        if (event.pointerId !== drag?.id) return;
        if (drag.ghost) {
            cancelAnimationFrame(drag.frame);
            drag.x = event.clientX;
            drag.y = event.clientY;
            track();
        }
        finish(true);
    });
    for (const type of ['pointercancel', 'lostpointercapture']) {
        root.addEventListener(type, event => { if (event.pointerId === drag?.id) finish(false); });
    }
    window.addEventListener('blur', () => finish(false));
    window.addEventListener('keydown', event => { if (event.key === 'Escape') finish(false); });
};
