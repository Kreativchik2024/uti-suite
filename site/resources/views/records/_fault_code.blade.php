{{--
    Поле «Код неисправности»: вписать код или описать неисправность словами.
    Подсказки — только коды этой вкладки. Пустое поле — выбор по дереву: блок → подблок → коды
    (уровень с одним вариантом проходится сам). Вписали текст — поиск по всем кодам вкладки.
    В списке — одни коды; описание, разъяснение и раздел выделенного кода — рядом в отдельном окошке
    (если описание есть). Выбранный код — карточка с расшифровкой.
    Новой неисправности при сохранении присваивается код автоматически (App\Services\FaultCodes::resolve).
    Кодов может быть несколько: выбранные — карточками над полем (× — убрать), в поле — следующий.
    На сервер уходят одной строкой через «; » (скрытое поле fault_code, разбор — FaultCodes::resolveMany).
--}}
<div class="relative" x-data="faultCode(@js($options), @js((string) $value), @js(route('records.faultCodes', $sheet)))"
     @click.outside="open = false" @keydown.escape="open = false">
    {{-- fault-code-changed — форма ставит «Неисправен» (record-form.js, 'fault_sets') --}}
    <input type="hidden" name="fault_code" :value="joined()" x-effect="$dispatch('fault-code-changed', { value: joined() })" @if($isTimeLocked) disabled @endif>

    {{-- Уже выбранные коды --}}
    <div x-show="codes.length" x-cloak class="ui-fc-chips">
        <template x-for="(c, i) in codes" :key="'chip' + i + c">
            <div class="ui-fc-chip">
                <span class="ui-fc-chip__code" x-text="isText(c) ? 'Новая' : c"></span>
                <span class="ui-fc-chip__desc" x-text="isText(c) ? '«' + c + '» — код подберётся при сохранении' : (describe(c) || '')"></span>
                @unless($isTimeLocked)
                    <button type="button" class="ui-fc-chip__del" title="Убрать код" aria-label="Убрать код" @click="codes.splice(i, 1)">×</button>
                @endunless
            </div>
        </template>
    </div>

    <input type="text" x-ref="input" x-model="value" autocomplete="off"
           @focus="open = true; search()" @click="if (!open) { open = true; search() }" @input="absorb(true); open = true; search()" @blur="absorb(false)"
           @keydown.arrow-down.prevent="open = true; move(1)" @keydown.arrow-up.prevent="move(-1)"
           @keydown.arrow-right="if (open && browsing() && current() && current().isGroup) { $event.preventDefault(); pick(current()); }"
           @keydown.arrow-left="if (open && browsing() && trail.length > autoDepth()) { $event.preventDefault(); up(); }"
           @keydown.backspace="if (open && browsing() && trail.length) { $event.preventDefault(); up(); } else if (value === '' && codes.length) { $event.preventDefault(); codes.pop(); }"
           @keydown.enter="if (open && list().length) { $event.preventDefault(); pick(list()[active]); }"
           @if($isReq) :required="!codes.length" @endif @if($isTimeLocked) disabled @endif
           :placeholder="codes.length ? 'Добавить ещё код' : 'Код или опишите неисправность словами'"
           :class="value && !/\s/.test(value) ? 'font-mono' : ''"
           class="{{ $baseInput }} @error('fault_code') !border-red-400 !ring-red-500/15 @enderror" @error('fault_code') aria-invalid="true" @enderror>

    {{-- Выбор кода: панель постоянного размера — путь сверху, список уровня слева, описание справа.
         Размер и место панели не зависят от того, что выделено, поэтому ничего не прыгает --}}
    <div x-show="open && list().length" x-cloak x-ref="pop" class="fcx">
        <div class="fcx__head">
            <nav class="fcx__crumbs" x-show="browsing() && remote === null" aria-label="Путь по справочнику">
                <button type="button" class="fcx__crumb" :class="trail.length <= autoDepth() && 'is-here'" @mousedown.prevent="back(autoDepth())">Все блоки</button>
                <template x-for="cr in crumbs()" :key="'t' + cr.d + cr.name">
                    <span class="fcx__crumbwrap">
                        <span class="fcx__sep" aria-hidden="true">›</span>
                        <button type="button" class="fcx__crumb" :class="cr.d === trail.length - 1 && 'is-here'" @mousedown.prevent="back(cr.d + 1)" x-text="cr.name"></button>
                    </span>
                </template>
            </nav>
            <div class="fcx__found" x-show="!browsing() || remote !== null">
                Найдено: <b x-text="list().filter(x => !x.isNew).length"></b>
            </div>
            <span class="fcx__keys" aria-hidden="true">↑↓ · Enter · ← назад</span>
        </div>
        <div class="fcx__body">
            <div class="fcx__list" role="listbox" x-ref="list">
                <div x-effect="trail.join('›'); remote; slide($el)">
                    <template x-for="(it, i) in list()" :key="it.key">
                        <button type="button" class="fcx__item" :class="{ 'is-active': i === active, 'is-group': it.isGroup, 'is-new': it.isNew }"
                                @mousedown.prevent="pick(it)" @mousemove="active !== i && (active = i)" role="option" :aria-selected="i === active">
                            <template x-if="it.isGroup">
                                <span class="fcx__row">
                                    <svg class="fcx__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V7z"/></svg>
                                    <span class="fcx__name" x-text="it.name"></span>
                                    <span class="fcx__count" x-text="it.count"></span>
                                    <span class="fcx__chev" aria-hidden="true">›</span>
                                </span>
                            </template>
                            <template x-if="!it.isGroup && !it.isNew">
                                <span class="fcx__row">
                                    <span class="fcx__code" x-text="it.code"></span>
                                    <span class="fcx__desc" x-text="it.description || ''"></span>
                                </span>
                            </template>
                            <template x-if="it.isNew">
                                <span class="fcx__row"><span class="fcx__plus">+</span><span class="fcx__name">Новая неисправность</span></span>
                            </template>
                        </button>
                    </template>
                </div>
            </div>
            <aside class="fcx__detail" aria-live="polite">
                <template x-if="current() && current().isGroup">
                    <div>
                        <div class="fcx__dlabel">Блок</div>
                        <div class="fcx__dtitle" x-text="current().name"></div>
                        <div class="fcx__dtext"><span x-text="current().count"></span> код(ов) внутри. Клик, Enter или → — открыть.</div>
                    </div>
                </template>
                <template x-if="current() && !current().isGroup && !current().isNew">
                    <div>
                        <div class="fcx__dcode" x-text="current().code"></div>
                        <div class="fcx__dtitle" x-text="current().description || 'Без описания'"></div>
                        <div x-show="current().hint" class="fcx__dtext" x-text="current().hint"></div>
                        <div x-show="current().group" class="fcx__dgroup" x-text="current().group"></div>
                    </div>
                </template>
                <template x-if="current() && current().isNew">
                    <div>
                        <div class="fcx__dlabel">Новая неисправность</div>
                        <div class="fcx__dtitle">«<span x-text="current().description"></span>»</div>
                        <div class="fcx__dtext">При сохранении получит код <b x-text="current().code"></b>, администратор проверит.</div>
                        <div class="fcx__dgroup" x-text="current().group"></div>
                    </div>
                </template>
            </aside>
        </div>
    </div>

    {{-- Расшифровка выбранного кода — отдельной карточкой, только если описание есть --}}
    <div x-show="!open && known() && known().description" x-cloak class="ui-fc-card">
        <div class="ui-fc-detail__desc" x-text="known() && known().description"></div>
        <div x-show="known() && known().hint" class="ui-fc-detail__hint" x-text="known() && known().hint"></div>
        <div x-show="known() && known().group" class="ui-fc-detail__group" x-text="known() && known().group"></div>
    </div>
    {{-- Что будет при сохранении, если вписан текст, а не код --}}
    <p class="mt-1.5 text-xs ui-fc-note" x-show="!open && note()" x-html="note()"></p>
    {{-- Подсказка по тексту причины (если поле кода ещё пустое) --}}
    <p x-show="hint && !value && !codes.length" x-cloak class="mt-1.5 text-xs" style="color: var(--ui-accent-text)">
        По описанию причины похоже на <b x-text="hint && hint.code"></b> — <span x-text="hint && hint.description"></span>
        <button type="button" class="underline font-semibold ml-1" @click="pick(hint)">подставить</button>
    </p>
</div>

@once
<script>
document.addEventListener('alpine:init', () => {
    Alpine.data('faultCode', (options, initial, url) => {
    // Запомненный список пунктов: шаблон спрашивает его десятки раз за отрисовку (current(), счётчики),
    // пересчёт — только когда изменились ввод, путь, выбранные коды или ответ поиска. Вне реактивных данных.
    let memo = null;
    return {
        value: '', codes: [], open: false, active: 0, remote: null, newItem: null, hint: null, timer: null, pendingNew: null,
        trail: [], dir: 1,
        local: options.map(o => ({ key: 'c' + o.code, path: [], ...o })),
        // «A; B» → ['A', 'B'] без пустых и повторов
        splitCodes(s) {
            const out = [];
            for (const p of String(s || '').split(';').map(x => x.trim())) if (p && !out.some(x => x.toLowerCase() === p.toLowerCase())) out.push(p);
            return out;
        },
        joined() {
            const all = this.codes.slice();
            const v = String(this.value).trim();
            if (v && !all.some(x => x.toLowerCase() === v.toLowerCase())) all.push(v);
            return all.join('; ');
        },
        isText(c) { return /\s/.test(c) && !this.find(c); },
        find(c) { return this.local.find(x => x.code.toLowerCase() === String(c).trim().toLowerCase()); },
        describe(c) { const k = this.find(c); return k ? k.description : ''; },
        // Вписали несколько кодов в поле — разложить по карточкам: «A; B» всегда, «A, B» / «A B» — если это известные коды.
        // typing — во время ввода ждём разделителя в конце, чтобы не разбирать недописанное
        absorb(typing) {
            const v = String(this.value);
            if (typing && !/[;,\s]$/.test(v)) return;
            let parts = this.splitCodes(v);
            if (parts.length === 1) {
                const t = parts[0].split(/[\s,]+/).filter(Boolean);
                if (t.length > 1 && t.every(x => this.find(x))) parts = t;
                else if (!(v.includes(';') || (t.length === 1 && this.find(t[0]) && /[,\s]$/.test(v)))) return;
            }
            for (const p of parts) {
                const k = this.find(p);
                const c = k ? k.code : p;
                if (!this.codes.some(x => x.toLowerCase() === c.toLowerCase())) this.codes.push(c);
            }
            this.value = ''; this.remote = null; this.newItem = null;
        },
        init() {
            this.codes = this.splitCodes(initial);
            // Причина неисправности (ПГП): по её тексту подсказываем код
            const reason = this.$el.closest('form')?.querySelector('[name="defect_reason"]');
            if (reason) {
                let t = null;
                reason.addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => this.hintFrom(reason.value), 500); });
                if (reason.value && !this.value && !this.codes.length) this.hintFrom(reason.value);
            }
            // Панель привязана к окну браузера (fixed): карточка формы обрезает края (overflow: hidden).
            // Место и размер считаются только при открытии, прокрутке и смене размера окна — не на каждое
            // движение мыши, поэтому панель не прыгает.
            const refit = () => this.$nextTick(() => this.fit());
            this.$watch('open', refit);
            this.$watch('codes', refit);   // карточки выбранных кодов сдвигают поле вниз
            window.addEventListener('resize', refit);
            window.addEventListener('scroll', () => { if (this.open) this.fit(); }, true);
        },
        fit() {
            const pop = this.$refs.pop;
            const input = this.$refs.input;
            if (!pop || !input || !this.open || !pop.getClientRects().length) return;
            const r = input.getBoundingClientRect();
            const vw = document.documentElement.clientWidth, vh = window.innerHeight;
            const w = Math.min(vw - 16, Math.max(r.width, 704));
            const below = vh - r.bottom - 12, above = r.top - 12;
            const up = below < 300 && above > below;
            // высота списка — сколько есть места (от 180 до 340px), дальше она не меняется
            const head = 46, extra = vw <= 640 ? 120 : 0;
            pop.style.setProperty('--fcx-h', Math.max(180, Math.min(340, (up ? above : below) - head - extra)) + 'px');
            Object.assign(pop.style, { position: 'fixed', width: w + 'px', left: Math.max(8, Math.min(r.left, vw - 8 - w)) + 'px' });
            const h = pop.getBoundingClientRect().height;
            pop.style.top = (up ? Math.max(8, r.top - 4 - h) : r.bottom + 4) + 'px';
            pop.classList.toggle('is-up', up);
        },
        esc(s) { return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); },
        known() { return this.local.find(x => x.code.toLowerCase() === String(this.value).trim().toLowerCase()); },
        current() { return this.list()[this.active] || null; },
        // Пустое поле — выбор по дереву
        browsing() { return String(this.value).trim() === ''; },
        under(trail) { return this.local.filter(x => trail.every((n, i) => x.path[i] === n)); },
        level(trail) {
            const codes = this.under(trail);
            const groups = new Map();
            const here = [];
            for (const x of codes) {
                if (x.used) continue;   // старые значения из записей, которых нет в справочнике, — только в поиске
                const n = x.path[trail.length];
                if (n === undefined) here.push(x);
                else groups.set(n, (groups.get(n) || 0) + 1);
            }
            return { groups: [...groups].map(([name, count]) => ({ key: 'g' + name, isGroup: true, name, count })), here };
        },
        // Уровень с единственным подблоком и без своих кодов проходится сам
        settle() {
            for (let guard = 0; guard < 10; guard++) {
                const l = this.level(this.trail);
                if (l.groups.length === 1 && !l.here.length) this.trail.push(l.groups[0].name); else break;
            }
        },
        up() {
            this.dir = -1;
            this.trail.pop();
            // поднимаемся и через уровни, пройденные автоматически
            while (this.trail.length) {
                const l = this.level(this.trail);
                if (l.groups.length === 1 && !l.here.length) this.trail.pop(); else break;
            }
            this.active = 0;
        },
        // Путь для «крошек» без уровней, пройденных автоматически
        crumbs() { return this.trail.map((name, d) => ({ name, d })).slice(this.autoDepth()); },
        // Клик по «крошке»: вернуться к выбору на том уровне
        back(depth) {
            if (depth >= this.trail.length) return;
            this.dir = -1;
            this.trail = this.trail.slice(0, depth);
            this.active = 0;
        },
        // Смена уровня: список мягко въезжает с той стороны, куда идём (панель при этом стоит на месте)
        slide(el) {
            if (!el.animate || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
            el.animate([{ opacity: 0, transform: 'translateX(' + (this.dir * 14) + 'px)' }, { opacity: 1, transform: 'none' }],
                { duration: 160, easing: 'cubic-bezier(.2,.7,.3,1)' });
        },
        list() {
            const v = this.value, t = this.trail.join(''), c = this.codes.join(''), r = this.remote, n = this.newItem;
            if (memo && memo.v === v && memo.t === t && memo.c === c && memo.r === r && memo.n === n) return memo.items;
            const items = this.buildList();
            // путь мог пройти уровни сам (settle) — запоминаем уже итоговый
            memo = { v, t: this.trail.join(''), c, r, n, items };
            return items;
        },
        buildList() {
            if (this.browsing() && this.remote === null) {
                if (!this.trail.length) this.settle();
                const l = this.level(this.trail);
                // «Назад» не нужен: пройденные уровни видны ступеньками слева (Backspace — на уровень выше)
                const here = l.here.filter(x => !this.codes.some(c => c.toLowerCase() === String(x.code).toLowerCase()));
                return [...l.groups, ...here];
            }
            const q = String(this.value).trim().toLowerCase();
            let items = this.remote !== null ? this.remote
                : this.local.filter(x => !q || x.code.toLowerCase().startsWith(q) || (x.description || '').toLowerCase().includes(q)).slice(0, 30);
            if (this.known()) items = items.filter(x => x.code !== this.known().code || q !== x.code.toLowerCase());
            // Уже выбранные коды второй раз не предлагаем
            items = items.filter(x => !this.codes.some(c => c.toLowerCase() === String(x.code).toLowerCase()));
            return this.newItem ? [...items, this.newItem] : items;
        },
        search() {
            this.active = 0;
            clearTimeout(this.timer);
            const q = String(this.value).trim();
            if (q.length < 2) { this.remote = null; this.newItem = null; if (!q) this.trail = []; return; }
            this.timer = setTimeout(async () => {
                // общая обёртка запросов — public/js/interaction.js (фоновый поиск: без курсора ожидания)
                const res = await Uti.request(url + '?q=' + encodeURIComponent(q), { quiet: true });
                const d = res.data;
                if (!res.ok || !d || !d.items || String(this.value).trim() !== q) return;
                this.remote = d.items.map(x => ({ ...x, key: 'r' + x.code }));
                this.newItem = d.new ? { ...d.new, key: 'new', isNew: true } : null;
            }, 220);
        },
        async hintFrom(text) {
            if (String(text).trim().length < 4 || this.value || this.codes.length) { this.hint = null; return; }
            const res = await Uti.request(url + '?q=' + encodeURIComponent(text), { quiet: true });
            if (!res.ok || !res.data || !res.data.items) return;
            this.hint = res.data.items.find(x => x.score >= 0.5) || null;
        },
        // Сколько уровней пройдено автоматически от корня (туда «Назад» не ведёт)
        autoDepth() {
            const t = [];
            for (let guard = 0; guard < 10; guard++) {
                const l = this.level(t);
                if (l.groups.length === 1 && !l.here.length) t.push(l.groups[0].name); else break;
            }
            return t.length;
        },
        pick(it) {
            if (!it) return;
            if (it.isGroup) { this.dir = 1; this.trail.push(it.name); this.settle(); this.active = 0; return; }
            if (it.isBack) { this.up(); return; }
            // Выбранный код — в карточки над полем, поле очищается под следующий код
            const c = it.isNew ? it.description : it.code;
            if (!this.codes.some(x => x.toLowerCase() === String(c).toLowerCase())) this.codes.push(c);
            this.value = '';
            this.pendingNew = null;
            this.open = false; this.remote = null; this.newItem = null; this.hint = null;
            this.trail = [];
        },
        // Стрелки: выделенный пункт — в видимой части списка (при наведении мышью список не прокручиваем)
        move(d) {
            const n = this.list().length;
            if (!n) return;
            this.active = (this.active + d + n) % n;
            this.$nextTick(() => this.$refs.list?.querySelector('.is-active')?.scrollIntoView({ block: 'nearest' }));
        },
        note() {
            if (this.known()) return '';
            if (this.pendingNew && this.pendingNew.description === this.value)
                return 'Новая неисправность: при сохранении получит код <b>' + this.esc(this.pendingNew.code) + '</b> («' + this.esc(this.pendingNew.group) + '»)';
            if (String(this.value).trim().length >= 4 && /\s/.test(this.value))
                return 'При сохранении подберётся код похожей неисправности или будет добавлен новый';
            return '';
        },
    };
    });
});
</script>
@endonce
