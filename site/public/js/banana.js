// Время восстановления общее для страниц и вкладок этого пользователя.
(() => {
    const script = document.currentScript;
    const user = Number(script.dataset.user);
    const key = `uti-banana:${user}`;
    const fruit = new URL('../images/bananas.svg', script.src).href;
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const minute = 60_000;
    let deadline = 0, timer, stage, caption, fallen = false;

    function restore() {
        clearTimeout(timer);
        stage?.remove();
        stage = caption = null;
        fallen = false;
        deadline = 0;
    }

    function sync() {
        try {
            const end = Number(localStorage.getItem(key));
            if (end > Date.now() && end <= Date.now() + minute + 5000) deadline = end;
        } catch { /* Хранилище отключено: таймер продолжает работать в этой вкладке. */ }
        tick();
    }

    document.addEventListener('chat:banana', ({ detail }) => {
        if (detail?.recipient !== user || detail.sender === user) return;
        const { id } = detail;
        const now = Date.now();
        try {
            // Повторная доставка после сбоя подтверждения прочтения.
            const seen = JSON.parse(localStorage.getItem(key + ':seen') || '[]');
            if (seen.includes(id)) return;
            localStorage.setItem(key + ':seen', JSON.stringify([...seen.slice(-63), id]));
            const end = Number(localStorage.getItem(key));
            if (end > now && end <= now + minute + 5000) return sync();
        } catch {}
        if (deadline > now) return;
        deadline = now + 5000 + minute;
        try { localStorage.setItem(key, deadline); } catch {}
        tick();
    });
    window.addEventListener('storage', e => { if (e.key === key) sync(); });
    window.addEventListener('pageshow', sync);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) sync(); });

    function tick() {
        clearTimeout(timer);
        const left = deadline - Date.now();
        if (left <= 0) return restore();
        timer = setTimeout(tick, left > minute ? (left % 1000 || 1000) : left);
        if (!stage) {
            stage = document.createElement('dialog');
            stage.style.cssText = `position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;
                margin:0;padding:0;border:0;overflow:hidden;background:transparent;pointer-events:none;z-index:2147483647`;
            caption = document.createElement('div');
            caption.style.cssText = `position:absolute;inset:0;display:grid;place-items:center;z-index:2;
                font:1000 min(35vw,35vh)/1 system-ui;color:#ffe133;paint-order:stroke fill;
                -webkit-text-stroke:.07em #301635;text-shadow:.035em .06em #e44720`;
            stage.append(caption);
            document.body.append(stage);
            stage.show();
        }
        if (left > minute) {
            const digit = String(Math.ceil((left - minute) / 1000));
            if (caption.textContent === digit) return;
            caption.textContent = digit;
            if (!reduced.matches) caption.animate([
                { transform: 'scale(1.3) rotate(-8deg)' }, { transform: 'scale(1)' }
            ], { duration: 250, easing: 'cubic-bezier(.23,1,.32,1)' });
            return;
        }
        if (!fallen) {
            fallen = true;
            try { collapse(left > minute - 1000 && !reduced.matches); }
            catch { return restore(); }
        }
    }

    // Собираем только видимую часть страницы. Не клонируем Alpine, формы и обработчики.
    function fragments() {
        const pieces = [];
        const range = document.createRange();
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
        for (let node; (node = walker.nextNode()) && pieces.length < 200;) {
            const text = node.nodeType === Node.TEXT_NODE;
            if (text && !node.data.trim()) continue;
            const el = text ? node.parentElement : node;
            if (stage.contains(el) || el.matches('script,style,template,[hidden]')) continue;
            if (text) range.selectNodeContents(node);
            const r = (text ? range : el).getBoundingClientRect();
            if (r.width < 3 || r.height < 3 || r.bottom <= 0 || r.top >= innerHeight ||
                r.right <= 0 || r.left >= innerWidth) continue;
            const css = getComputedStyle(el);
            if (css.visibility !== 'visible' || css.opacity === '0') continue;
            const image = el instanceof HTMLImageElement && !text;
            if (!text && !image && css.backgroundColor === 'rgba(0, 0, 0, 0)' && !parseFloat(css.borderTopWidth)) continue;
            const x = (Math.max(0, r.left) + Math.min(innerWidth, r.right)) / 2;
            const y = (Math.max(0, r.top) + Math.min(innerHeight, r.bottom)) / 2;
            if (!el.contains(document.elementFromPoint(x, y))) continue;
            const piece = document.createElement(image ? 'img' : 'div');
            if (image) piece.src = el.currentSrc || el.src;
            if (text) piece.textContent = node.data.trim();
            Object.assign(piece.style, {
                position: 'absolute', overflow: 'hidden', maxWidth: 'none',
                left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${r.height + 2}px`,
                font: css.font, color: css.color, lineHeight: text && r.height < 40 ? `${r.height}px` : css.lineHeight,
                background: text ? 'transparent' : css.backgroundColor,
                border: text ? 'none' : css.borderTop, borderRadius: text ? '0' : css.borderRadius,
            });
            pieces.push({ piece, r, text });
        }
        return pieces;
    }

    function collapse(animate) {
        const pieces = fragments();
        stage.close();
        stage.style.background = 'radial-gradient(ellipse at 50% 90%,#46324d,#181327 75%)';
        stage.style.pointerEvents = 'auto';
        stage.oncancel = e => e.preventDefault();
        caption.remove();
        stage.showModal();
        for (const { piece, r, text } of pieces) {
            piece.ariaHidden = 'true';
            const scale = Math.min(1, innerWidth * .42 / r.width, innerHeight * .17 / r.height);
            const spread = Math.random() - .5;
            const x = innerWidth * (.5 + spread * .68) - r.left - r.width / 2;
            const y = innerHeight * (1 - (.03 + Math.random() * .21) * (1 - Math.abs(spread) * 1.6))
                - r.top - r.height * (1 + scale) / 2;
            const angle = Math.random() * 64 - 32;
            const pose = t => `translate(${x*t}px,${y*t*t}px) rotate(${angle*t}deg) scale(${1+(scale-1)*t})`;
            piece.style.transform = pose(1);
            if (!text) piece.style.boxShadow = '0 4px 12px #10071f55';
            stage.append(piece);
            if (animate) piece.animate([
                ...Array.from({ length: 11 }, (_, i) => ({ transform: pose(i/10), offset: i * .08 })),
                { transform: pose(.97), offset: .89 }, { transform: pose(1) },
            ], { duration: 900 + Math.random() * 500, delay: Math.random() * 180, fill: 'backwards' });
        }
        if (animate) explode();
    }

    function explode() {
        const burst = document.createElement('div');
        burst.textContent = 'БАХ!';
        burst.style.cssText = `position:absolute;inset:0;margin:auto;width:min(90vw,65vh);aspect-ratio:1;
            display:grid;place-items:center;background:radial-gradient(#fffbc3 22%,#ffd216 44%,#ff4317 60%);
            color:#39152e;font:italic 1000 min(16vw,12vh) system-ui;text-shadow:4px 5px white`;
        const star = Array.from({ length: 32 }, (_, i) => {
            const a = i * Math.PI / 16, radius = i % 2 ? 31 : 50;
            return `${50 + radius*Math.cos(a)}% ${50 + radius*Math.sin(a)}%`;
        });
        burst.style.clipPath = `polygon(${star.join(',')})`;
        stage.append(burst);
        burst.animate([
            { transform: 'scale(.9) rotate(-18deg)', opacity: 0 },
            { transform: 'scale(1.25) rotate(-7deg)', opacity: 1, offset: .18 },
            { transform: 'rotate(-10deg)', opacity: 1, offset: .72 },
            { transform: 'scale(1.45)', opacity: 0 },
        ], 900).onfinish = () => burst.remove();
        for (let i = 0; i < 32; i++) {
            const img = document.createElement('img');
            img.src = fruit;
            img.alt = '';
            img.style.cssText = `position:absolute;left:50%;top:50%;width:${32 + Math.random()*66}px`;
            stage.append(img);
            const a = i * Math.PI / 16, speed = .65 + Math.random() * .65;
            img.animate(Array.from({ length: 16 }, (_, j) => {
                const t = j / 15;
                const x = 120 * Math.cos(a) * speed * t;
                const y = 160 * Math.sin(a) * speed * t + 95 * t*t;
                return { transform: `translate(${x}vw,${y}vh) rotate(${i*60 + t*650}deg)`, opacity: Math.min(1, 4*(1-t)) };
            }), 1100 + Math.random() * 500).onfinish = () => img.remove();
        }
    }

    window.utiBananaLoaded = true;
    sync();
})();
