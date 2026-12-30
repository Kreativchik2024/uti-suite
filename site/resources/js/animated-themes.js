const registry = {
    'cosmos-flight': () => import('./themes/cosmos-flight/mount.jsx'),
};

let stopCurrent = null;
let activeKey = '';
let generation = 0;
let motion;

function supportsWebGL() {
    try {
        const canvas = document.createElement('canvas');
        return Boolean(canvas.getContext('webgl2'));
    } catch {
        return false;
    }
}

export function startAnimatedThemes() {
    motion = window.matchMedia('(prefers-reduced-motion: reduce)');

    function sync() {
        const mode = window.getThemeMode?.() || 'default';
        const key = `${mode}:${motion.matches ? 'reduced' : 'motion'}`;
        if (key === activeKey) return;
        activeKey = key;
        const version = ++generation;

        stopCurrent?.();
        stopCurrent = null;
        document.querySelectorAll('.animated-theme-host').forEach((node) => node.remove());

        if (!registry[mode] || motion.matches || !supportsWebGL()) return;

        registry[mode]().then(({ mount }) => {
            if (version !== generation || motion.matches || window.getThemeMode?.() !== mode) return;
            const host = document.createElement('div');
            host.className = `animated-theme-host animated-theme-host--${mode}`;
            host.setAttribute('aria-hidden', 'true');
            document.body.prepend(host);
            stopCurrent = mount(host);
        }).catch((error) => {
            if (version === generation && import.meta.env.DEV) console.error(`Animated theme ${mode} failed to mount`, error);
        });
    }

    document.addEventListener('themechange', sync);
    motion.addEventListener('change', sync);
    sync();

    return () => {
        generation++;
        activeKey = '';
        stopCurrent?.();
        stopCurrent = null;
        document.removeEventListener('themechange', sync);
        motion.removeEventListener('change', sync);
        document.querySelectorAll('.animated-theme-host').forEach((node) => node.remove());
    };
}
