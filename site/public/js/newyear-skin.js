/* ============================================================
   Тема «Новый год» (themes/newyear.css): живые детали —
   падающий снег на канве во весь экран, снежный сугроб внизу
   и два снеговика по краям (ватный/в цилиндре и в шапке с шарфом).
   Только оформление: клики проходят насквозь, разметка не меняется.
   В других темах и при отключённой анимации снег не идёт.
   ============================================================ */
(function () {
    'use strict';

    function active() { return document.documentElement.getAttribute('data-ui-theme') === 'newyear'; }
    function reducedMotion() { return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); }

    // ---------- Снеговик (SVG). variant 0 — цилиндр, 1 — шапка с помпоном ----------
    function snowmanSvg(variant) {
        var hat = variant === 0
            ? '<rect x="30" y="4" width="32" height="7" rx="2" fill="#2a2a33"/>' +
              '<rect x="36" y="-10" width="20" height="18" rx="2" fill="#2a2a33"/>' +
              '<rect x="36" y="0" width="20" height="4" fill="#e23b4b"/>'
            : '<path d="M33 10 Q46 -14 59 10 Z" fill="#e23b4b"/>' +
              '<rect x="31" y="8" width="30" height="7" rx="3.5" fill="#f4f7ff"/>' +
              '<circle cx="46" cy="-9" r="5" fill="#f4f7ff"/>';
        var scarf = variant === 0
            ? '<path d="M31 50 Q46 58 61 50 L61 57 Q46 63 31 57 Z" fill="#3a7bd5"/>' +
              '<path d="M55 55 L62 74 L54 72 L52 56 Z" fill="#3a7bd5"/>'
            : '<path d="M32 50 Q46 58 60 50 L60 57 Q46 63 32 57 Z" fill="#2fae6b"/>' +
              '<path d="M36 55 L30 74 L38 72 L40 56 Z" fill="#2fae6b"/>';
        return '' +
            '<svg viewBox="0 0 92 108" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg" overflow="visible">' +
              '<ellipse cx="46" cy="104" rx="34" ry="6" fill="rgba(10,20,48,.45)"/>' +
              // тело (нижний и средний снежок)
              '<circle cx="46" cy="82" r="26" fill="#f4f7ff"/>' +
              '<circle cx="46" cy="52" r="20" fill="#f6f9ff"/>' +
              // пуговицы
              '<circle cx="46" cy="76" r="2.3" fill="#2a2a33"/>' +
              '<circle cx="46" cy="86" r="2.3" fill="#2a2a33"/>' +
              '<circle cx="46" cy="96" r="2.3" fill="#2a2a33"/>' +
              // руки-веточки
              '<path d="M28 52 L10 44 M16 44 L10 44 L12 38" stroke="#7a4a1e" stroke-width="2.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>' +
              '<path d="M64 52 L82 44 M76 44 L82 44 L80 38" stroke="#7a4a1e" stroke-width="2.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>' +
              // голова
              '<circle cx="46" cy="26" r="15" fill="#f8fbff"/>' +
              scarf +
              // глаза, нос-морковка, улыбка из угольков
              '<circle cx="41" cy="23" r="1.9" fill="#2a2a33"/>' +
              '<circle cx="51" cy="23" r="1.9" fill="#2a2a33"/>' +
              '<path d="M46 27 L62 30 L46 31 Z" fill="#ff8a1e"/>' +
              '<circle cx="40" cy="31" r="1" fill="#2a2a33"/>' +
              '<circle cx="44" cy="33" r="1" fill="#2a2a33"/>' +
              '<circle cx="48" cy="33" r="1" fill="#2a2a33"/>' +
              '<circle cx="52" cy="31" r="1" fill="#2a2a33"/>' +
              hat +
            '</svg>';
    }

    function driftSvg() {
        return '<svg class="ny-drift" viewBox="0 0 1200 48" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">' +
            '<path d="M0 22 C 120 6, 240 10, 360 20 C 500 32, 640 4, 780 16 C 920 28, 1040 8, 1200 18 L1200 48 L0 48 Z" fill="#eef4ff"/>' +
            '<path d="M0 30 C 160 18, 320 24, 480 28 C 680 34, 860 20, 1200 28 L1200 48 L0 48 Z" fill="#ffffff"/>' +
        '</svg>';
    }

    var scene = null;
    function buildScene() {
        if (scene) return;
        scene = document.createElement('div');
        scene.className = 'ny-scene';
        scene.setAttribute('aria-hidden', 'true');
        scene.innerHTML =
            driftSvg() +
            '<div class="ny-snowman ny-snowman--l">' + snowmanSvg(0) + '</div>' +
            '<div class="ny-snowman ny-snowman--r">' + snowmanSvg(1) + '</div>';
        document.body.appendChild(scene);
    }

    // ---------- Падающий снег на канве ----------
    var canvas, ctx, flakes = [], raf = 0, W = 0, H = 0, dpr = 1, running = false;

    function resize() {
        if (!canvas) return;
        dpr = Math.min(window.devicePixelRatio || 1, 2);
        W = window.innerWidth; H = window.innerHeight;
        canvas.width = W * dpr; canvas.height = H * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        var target = Math.round(Math.min(150, (W * H) / 11000));
        while (flakes.length < target) flakes.push(newFlake(true));
        if (flakes.length > target) flakes.length = target;
    }

    function newFlake(spread) {
        var r = Math.random() * 2.4 + 1.1;
        return {
            x: Math.random() * W,
            y: spread ? Math.random() * H : -8,
            r: r,
            sp: r * 0.35 + 0.35,            // скорость падения зависит от размера
            sw: Math.random() * Math.PI * 2, // фаза покачивания
            sa: Math.random() * 0.012 + 0.006,
            amp: Math.random() * 0.7 + 0.3,
            o: Math.random() * 0.5 + 0.5
        };
    }

    function frame() {
        if (!running) return;
        ctx.clearRect(0, 0, W, H);
        for (var i = 0; i < flakes.length; i++) {
            var f = flakes[i];
            f.sw += f.sa;
            f.y += f.sp;
            f.x += Math.sin(f.sw) * f.amp;
            if (f.y - f.r > H) { flakes[i] = newFlake(false); continue; }
            ctx.globalAlpha = f.o;
            ctx.beginPath();
            ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
            ctx.fillStyle = '#ffffff';
            ctx.fill();
        }
        ctx.globalAlpha = 1;
        raf = requestAnimationFrame(frame);
    }

    function startSnow() {
        if (running || reducedMotion()) return;
        if (!canvas) {
            canvas = document.createElement('canvas');
            canvas.id = 'ny-snow';
            canvas.setAttribute('aria-hidden', 'true');
            document.body.appendChild(canvas);
            ctx = canvas.getContext('2d');
            window.addEventListener('resize', function () { if (running) resize(); });
        }
        canvas.style.display = 'block';
        running = true;
        resize();
        raf = requestAnimationFrame(frame);
    }

    function stopSnow() {
        running = false;
        if (raf) cancelAnimationFrame(raf);
        if (canvas) { canvas.style.display = 'none'; ctx && ctx.clearRect(0, 0, canvas.width, canvas.height); }
    }

    function sync() {
        if (active()) { buildScene(); startSnow(); }
        else { stopSnow(); }
    }

    function start() {
        sync();
        document.addEventListener('themechange', sync);
        // не крутить снег на скрытой вкладке
        document.addEventListener('visibilitychange', function () {
            if (!active()) return;
            if (document.hidden) stopSnow(); else startSnow();
        });
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();
