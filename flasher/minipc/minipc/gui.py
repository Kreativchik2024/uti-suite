"""Окно прошивальщика мини-ПК (PySide6): то же, что было во flasher2.1 на Flet — статус, этапы, проверки
носителя, прогресс записи, время, счётчики, журнал. Логика — core.Engine (без изменений), окно опрашивает
её состояние по таймеру, как делал Flet-интерфейс.
"""

import queue
import time

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QMessageBox,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

try:
    from uti import theme                       # общая тема (uti_flasher/uti/theme.py)
except ImportError:                             # раздел запущен отдельно: подключаем uti из соседней папки
    import os as _os, sys as _sys
    _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "uti_flasher"))
    from uti import theme
from uti import widgets as uw                     # noqa: E402 — общие компоненты (путь к uti подключён выше)
from . import __version__
from . import core, site
from .options import Options, SettingsDialog
from .core import BOOT_VIEW, HOST, SRC_VIEW, STEPS

C = theme.C
QSS = theme.QSS                       # общая тема: uti/theme.py


class _Silent:
    """Заглушка модуля uti (старая оболочка без sound/taskbar): любой вызов ничего не делает."""

    def __getattr__(self, _name):
        return lambda *a, **k: None


try:
    from uti import sound, taskbar                # звуки потока и прогресс на панели задач (общие)
except ImportError:
    sound, taskbar = None, _Silent()             # звук — свои тоны движка, панель задач — без прогресса
set_tone = getattr(theme, "set_tone", lambda *a, **k: None)
notify = getattr(theme, "notify", lambda *a, **k: None)
bind_keys = getattr(theme, "bind_keys", lambda *a, **k: (None, []))
ask_stop = getattr(theme, "ask_stop", lambda *a, **k: True)
_LABELS = getattr(theme, "LABELS", {})            # общие подписи; старая оболочка без них — свои слова


def label(key, default):
    return _LABELS.get(key, default)


# уровни журнала движка → уровни общего журнала (uti/widgets.LogView): «normal» скрывает «Только события»
LOG_KIND = {"normal": ("info", False), "info": ("info", False), "warn": ("warn", False), "error": ("error", True),
            "highlight": ("event", False), "select": ("ok", False), "timer": ("event", False),
            "section": ("event", True), "success": ("ok", True)}
STATUS_TONE = {"idle": "", "wait": "warn", "busy": "busy", "ok": "ok", "err": "err"}
NEXT_HINT = "Отключите мини-ПК и подключите следующий (с SD-картой)"
STOP_TIP = "Остановить после текущего действия"
STOP_LOCKED_TIP = "Нельзя прервать запись на eMMC: дождитесь окончания (образ испортится)"
# что делать при ошибке этапа (по номеру этапа core.STEPS) — одна строка под причиной
WHAT_TO_DO = {
    core.S_CONNECT: f"Проверьте кабель, питание и SD-карту с образом; мини-ПК должен ответить на {HOST}.",
    core.S_SRC: "Плата должна загружаться с SD-карты: вставьте карту с образом и включите заново.",
    core.S_WRITE: "Переподключите плату и запустите снова; при повторе — замените SD-карту или плату.",
    core.S_OFF: "Выключите питание платы вручную и подключите её снова.",
    core.S_BOOT: "Плата не загрузилась с eMMC — прошейте её заново; при повторе — в брак.",
}
WHAT_TO_DO_DEFAULT = "Отключите мини-ПК, проверьте кабель и SD-карту, подключите снова."

CHECK_COLORS = {"idle": "muted", "busy": "cyan", "good": "green", "bad": "red", "warn": "amber"}      # ключи C: тему могут сменить


card, caption = theme.card, theme.caption          # карточки и подписи — общие (uti/theme.py)


class MainWindow(QWidget):
    reflash_requested = Signal(object, str, object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{label('minipc', 'Мини-ПК')} {__version__}")
        self.options = Options.load()
        self.eng = core.Engine(self.options if self.options.lan else None)
        self.reflash_requested.connect(self._ask_reflash, Qt.QueuedConnection)
        self.eng.confirm_reflash = self._confirm_reflash
        self._view = {}
        self._counted = self.eng.done_count           # сколько «Готово» уже засчитано в общий счётчик
        self._counted_err = self.eng.error_count      # сколько ошибок уже засчитано в учёт дня
        if sound is not None:                     # сигналы движка — общий модуль звука (флажок «Звук»)
            self.eng.beep_success, self.eng.beep_error = sound.ok, sound.error
            self.eng.beep_next, self.eng.beep_wait = sound.connected, sound.attention
        self._build()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._render)
        self.timer.start(int(core.UI_TICK * 1000))

    # ---------- построение ----------
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(12)
        self._outer, self._cards = outer, []
        # шапка: название, версия, статус связи с мини-ПК (как в Камере и Модуле связи)
        head = QHBoxLayout()
        sub = f"версия {__version__} · Orange Pi: SD / LAN → eMMC"
        self._brand = (theme.section_brand("minipc", sub) if hasattr(theme, "section_brand")
                       else theme.brand("ПК", label("minipc", "Мини-ПК"), sub))
        head.addWidget(self._brand, 1)
        self.head_status = uw.chip("○ нет связи")            # статус — залитый чип, не кнопка
        self.settings_button = QPushButton()
        self.settings_button.clicked.connect(self._settings)
        head.addWidget(self.settings_button)
        head.addWidget(self.head_status)
        outer.addLayout(head)
        root = QHBoxLayout()
        root.setSpacing(12)
        self._root = root

        left = QVBoxLayout()
        left.setSpacing(12)
        self._left = left
        c, lay = card()
        self._cards.append(lay)
        self.status = QLabel()
        self.status.setObjectName("chip")                    # состояние — крупный залитый чип (tone)
        self.status.setProperty("size", "lg")
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(40)
        self.status.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.status)
        self.ip = QLabel()
        lay.addWidget(self.ip)
        self.power_warn = QLabel("Внимание: Идёт запись на eMMC — НЕ отключайте питание!")
        self.power_warn.setWordWrap(True)
        self.power_warn.setObjectName("errText")
        self.power_warn.hide()
        lay.addWidget(self.power_warn)
        left.addWidget(c)

        c, lay = card()
        self._cards.append(lay)
        lay.addWidget(caption(label("stages", "Этапы")))
        self.stage_list = uw.StageList([(i, title) for i, (title, _icon) in enumerate(STEPS)], spacing=4)
        lay.addWidget(self.stage_list)
        left.addWidget(c)

        c, lay = card()
        self._cards.append(lay)
        lay.addWidget(caption("Проверки носителя"))
        self.src_lbl = QLabel()
        self.boot_lbl = QLabel()
        for w in (self.src_lbl, self.boot_lbl):
            w.setWordWrap(True)
            lay.addWidget(w)
        left.addWidget(c)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMinimumWidth(240)                       # ширина гибкая: на узком экране колонки делят место
        root.addWidget(lw, 2)

        right = QVBoxLayout()
        right.setSpacing(12)
        self._right = right
        c, lay = card()
        self._cards.append(lay)
        top = QHBoxLayout()
        box = QVBoxLayout()
        self.dev_title = QLabel(label("device_no", "Устройство №{n}").format(n=1))
        self.dev_title.setObjectName("title")
        box.addWidget(self.dev_title)
        top.addLayout(box, 1)
        self.strip = uw.SessionStrip(framed=False)            # общая полоса счётчиков сессии
        top.addWidget(self.strip, 0, Qt.AlignTop)
        lay.addLayout(top)
        # этап — во всю ширину карточки (крупно, издалека), под ним причина ошибки и «что делать»
        self.stage = QLabel("Ожидание устройства")
        self.stage.setObjectName("stageBig")                  # этап словами — основным шрифтом
        self.stage.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # длинный этап не раздвигает окно
        lay.addWidget(self.stage)
        # после успеха — «отключите и подключите следующий»; ошибка — карточкой ниже (ErrorCard)
        self.next_lbl = QLabel()
        self.next_lbl.setObjectName("nextHint")
        self.next_lbl.setWordWrap(True)
        self.next_lbl.hide()
        lay.addWidget(self.next_lbl)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        lay.addWidget(self.progress)
        right.addWidget(c)
        # ошибка этапа — общая карточка: причина и «что делать». Движок не ждёт ответа — только «Скрыть»
        self.err_card = uw.ErrorCard("Ошибка")
        right.addWidget(self.err_card)

        c, lay = card()
        self._cards.append(lay)
        hl = QHBoxLayout()
        hl.addWidget(caption(label("log", "Журнал")))
        hl.addStretch(1)
        self.only_events = QCheckBox(label("only_events", "Только события"))
        hl.addWidget(self.only_events)
        lay.addLayout(hl)
        self.log_view = uw.LogView("Журнал пуст. Подключите мини-ПК и нажмите «Старт».", name="мини-пк",
                                   log_dir=core.BASE_DIR,
                                   max_lines=core.LOG_UI_MAX, heading_size=15)
        self.log_view.bind_filter(self.only_events)
        self.log_view.setMinimumHeight(80)
        lay.addWidget(self.log_view, 1)
        right.addWidget(c, 1)

        btns = QHBoxLayout()
        self.btn_start = QPushButton(label("start", "Старт"))
        self.btn_start.setObjectName("start")
        self.btn_prepare = QPushButton("Подготовить IMG")
        self.btn_prepare.setToolTip("Сжать и проверить образ один раз для партии. Плата не требуется.")
        self.btn_prepare.clicked.connect(self._prepare)
        self.btn_check = QPushButton("Проверить плату")
        self.btn_check.setToolTip("Без записи: загрузка с eMMC, MBR и SHA-256 файлов. Автоподбор эталона с сайта и из локальных копий.")
        self.btn_check.clicked.connect(self._check_board)
        self.btn_stop = QPushButton("■  Стоп")
        self.btn_stop.setObjectName("stop")
        for b in (self.btn_prepare, self.btn_check, self.btn_start, self.btn_stop):
            b.setMinimumHeight(42)
        self.btn_start.setToolTip("Ждать мини-ПК с SD-картой и прошить на eMMC")
        self.btn_stop.setToolTip(STOP_TIP)
        self.btn_start.clicked.connect(self._start)
        self.btn_stop.clicked.connect(self._stop)
        bind_keys(self, self.btn_start)               # F5 — «Старт»
        btns.addWidget(self.btn_prepare)
        btns.addWidget(self.btn_check)
        btns.addWidget(self.btn_start, 2)
        btns.addWidget(self.btn_stop, 1)
        # готовность перед стартом: пароль мини-ПК (обязательный), «Исправить» — ввод пароля
        self.ready = uw.ReadyBar() if hasattr(uw, "ReadyBar") else None
        if self.ready is not None:
            right.addWidget(self.ready)
        right.addLayout(btns)
        root.addLayout(right, 4)
        inner = QWidget()                             # ниже — прокрутка, а не сжатые блоки
        inner.setLayout(root)
        inner.setMinimumHeight(480)
        self._low = None
        scr = QGuiApplication.primaryScreen()
        if scr is not None:                           # низкий экран — компактно сразу, до показа окна
            self._apply_low(scr.availableGeometry().height() < self.LOW_H)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setWidget(inner)
        outer.addWidget(area, 1)
        self._refresh_ready()
        if hasattr(uw, "FarView"):                    # F11 — режим «издалека»
            self.far = uw.FarView(self, self._far_state, self.btn_start, self.btn_stop, "minipc")
        uw.first_focus(self.btn_start)                # рамка фокуса — у «Старт»

    # ---------- низкий экран (ноутбук 14": 672–728 px) — компактно, без прокрутки ----------
    LOW_H = 800

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._apply_low(self.height() < self.LOW_H)

    def _apply_low(self, low):
        if low == getattr(self, "_low", None) or not hasattr(self, "_cards"):
            return
        self._low = low
        m, sp = (10, 8) if low else (16, 12)
        self._outer.setContentsMargins(m, m, m, m)
        for lay in (self._outer, self._root, self._left, self._right):
            lay.setSpacing(sp)
        for lay in self._cards:
            lay.setContentsMargins(14, 8 if low else 12, 14, 8 if low else 12)
            lay.setSpacing(4 if low else theme.S["md"])
        sub = getattr(self._brand, "subtitle", None)
        if sub is not None:
            sub.setVisible(not low)
        for b in (self.btn_prepare, self.btn_check, self.btn_start, self.btn_stop):
            b.setMinimumHeight(36 if low else 42)
        self.status.setMinimumHeight(30 if low else 40)
        self.strip.set_compact(low)

    # ---------- отрисовка состояния движка ----------
    def _chg(self, key, value):
        if self._view.get(key, object()) == value:
            return False
        self._view[key] = value
        return True

    def _render(self):
        e = self.eng
        now = time.time()
        if self._chg("status", e._status):
            text, kind = e._status
            self.status.setText(f"●  {text}")
            set_tone(self.status, STATUS_TONE.get(kind, ""))
        if self._chg("crit", bool(e.critical)):
            self.power_warn.setVisible(bool(e.critical))
        if self._chg("ip", e.ip_online):
            if e.ip_online:
                tone, suffix, status = "ok", " — на связи", "● на связи"
            elif e.ip_online is False:
                tone, suffix, status = "err", " — нет связи", "○ нет связи"
            else:
                tone, suffix, status = "muted", "", "○ проверка…"
            self.ip.setText(f"● {HOST}{suffix}")
            set_tone(self.ip, tone)
            self.head_status.setText(status)
            set_tone(self.head_status, "ok" if e.ip_online else "")

        pct = max(0, min(100, int(e.target_percent)))
        if self._chg("pct", pct):
            self.progress.setValue(pct)
            if e.dev_start is not None and pct > 0:
                taskbar.progress(self, pct)

        steps = tuple(e.steps)
        if e.board_result:
            stage = e.board_result
        elif "active" in steps:
            stage = STEPS[steps.index("active")][0]
        elif all(state == "done" for state in steps):
            stage = "Готово"
        elif "error" in steps:
            stage = "Ошибка"
        else:
            stage = "Ожидание устройства"
        if self._chg("stage", stage):
            self.stage.setText(stage)
            self._show_result(stage)
        devno = e.done_count + e.error_count + 1
        if self._chg("devno", devno):
            self.dev_title.setText(label("device_no", "Устройство №{n}").format(n=devno))

        dev = (now - e.dev_start) if e.dev_start is not None else e.last_dev_sec
        sess = e.session_accum + ((now - e.session_start) if e.session_start else 0.0)
        n = len(e.device_times)
        if self._chg("tm", (int(dev), int(sess), n)):
            self.strip.set_time("session", sess)
            self.strip.set_time("device", dev)
            self.strip.set_time("avg", e.total_time / n if n else None)
        if e.done_count < self._counted:                        # сессию сбросили — считаем заново от нуля
            self._counted = e.done_count
        if e.done_count > self._counted:                        # общий счётчик флешера — по приросту «Готово»
            _count("minipc_flash", getattr(e, "last_dev_sec", None), serial=e.last_serial or None)
            self._counted += 1
        if e.error_count < self._counted_err:
            self._counted_err = e.error_count
        if e.error_count > self._counted_err:                   # ошибки — только в учёт дня
            _count("minipc_flash", ok=False)
            self._counted_err += 1
        if self._chg("cnt", (e.done_count, e.error_count)):
            self.strip.set_counts(e.done_count, e.error_count)

        if self._chg("steps", steps):
            for i, st in enumerate(steps):
                self.stage_list.set(i, st)
        if self._chg("src", e.src_check):
            title = "Источник — IMG" if self.options.lan else "Источник — SD-карта"
            self._apply_check(self.src_lbl, title, SRC_VIEW, *e.src_check)
        if self._chg("boot", e.boot_check):
            self._apply_check(self.boot_lbl, "Загрузка с eMMC", BOOT_VIEW, *e.boot_check)

        run = e.running
        crit = bool(e.critical)
        if self._chg("run", (run, crit)):
            self.settings_button.setEnabled(not run)
            self.btn_prepare.setEnabled(not run)
            self.btn_check.setEnabled(not run)
            self.btn_start.setEnabled(not run and (self.ready is None or self.ready.ready))
            if self.ready is not None:
                self.ready.setVisible(not run)
            # запись на eMMC прерывать нельзя: «Стоп» недоступен, причина — в подсказке
            self.btn_stop.setEnabled(run and not crit)
            self.btn_stop.setToolTip(STOP_LOCKED_TIP if crit else STOP_TIP)
            if not run and self._view.get("stage") != "Ошибка":
                taskbar.clear(self)
        if self._chg("waiting", run and e.dev_start is None and self._view.get("stage") == "Ожидание устройства"):
            if self._view["waiting"]:
                taskbar.busy(self)                     # ждём мини-ПК — бегущая полоса на панели задач

        for _ in range(50):
            try:
                ts, text, tag = e._log_q.get_nowait()
            except queue.Empty:
                break
            if tag == "__clear__":
                self.log_view.clear_log()
            else:
                kind, heading = LOG_KIND.get(tag, ("info", False))
                self.log_view.add(text, kind, ts=ts, heading=heading)

    @staticmethod
    def _apply_check(label, title, view, state, detail):
        _icon, _col, badge, text, kind = view.get(state, view["idle"])
        col = C[CHECK_COLORS.get(kind, "muted")]
        badge = badge[:1] + badge[1:].lower()          # «ОЖИДАНИЕ» → «Ожидание»: без капса, как в других разделах
        label.setText(f"<b>{title}</b>: <span style='color:{col}'>{badge}</span> — {detail or text}")

    def _show_result(self, stage):
        """Итог крупно и цветом, причина ошибки и что делать; мигание кнопки на панели задач."""
        e = self.eng
        if e.board_result:
            self.next_lbl.hide()
            self.err_card.hide()
            set_tone(self.stage, STATUS_TONE.get(e._status[1], ""))
            return
        tone = {"Готово": "ok", "Ошибка": "err", "Ожидание устройства": "idle"}.get(stage, "busy")
        set_tone(self.stage, tone)
        if tone == "ok":
            self.err_card.hide()
            self.next_lbl.setText(self._next_hint())
            self.next_lbl.show()
            taskbar.progress(self, 100)
            notify(self, True, sound_on=False)         # звук — от движка (beep_success)
        elif tone == "err":
            failed = next((i for i, s in enumerate(e.steps) if s == "error"), None)
            where = f"Этап «{STEPS[failed][0]}»: " if failed is not None else ""
            self.next_lbl.hide()
            hint = ("Проверьте журнал LAN. При неполной записи не выключайте питание."
                    if self.options.lan else WHAT_TO_DO.get(failed, WHAT_TO_DO_DEFAULT))
            self.err_card.show_error(where + (e.last_error or "причина — в журнале"), hint)
            taskbar.error(self)
            notify(self, False, sound_on=False)
        else:                                          # следующее устройство: прошлый итог убрать
            self.err_card.hide()
            self.next_lbl.hide()

    def _stop(self):
        e = self.eng
        if e.critical:                               # кнопка и так недоступна — на всякий случай
            return
        if not ask_stop(self, e.dev_start is not None,
                        "Мини-ПК в середине прошивки. Остановить после текущего действия?"):
            return
        e.request_stop()

    def _next_hint(self):
        return "Отключите мини-ПК и подключите следующий без SD. Завершить — «Стоп»." if self.options.lan else NEXT_HINT

    def _settings(self):
        if self.eng.running:
            return
        dialog = SettingsDialog(self, self.options)
        if dialog.exec():
            self.options = dialog.result_options
            self.eng.lan_source = None
            self.eng.lan_options = self.options if self.options.lan else None
            self.eng.ip_online = None
            self._view.pop("src", None)
            self.eng.reset_steps()
            self.eng.board_result = ""
            self._refresh_ready()

    def _refresh_ready(self):
        """Готовность перед стартом; «Старт» — только когда пароль задан."""
        missing = self.options.missing()
        mode = "LAN" if self.options.lan else "SD"
        self.settings_button.setText(f"Настройки · {mode}")
        self.btn_prepare.setVisible(self.options.lan)
        self.btn_check.setVisible(self.options.lan)
        self.btn_prepare.setText("Проверить Golden" if self.options.image.lower().endswith(".o1")
                                 else "Подготовить IMG")
        self.btn_start.setToolTip(self.options.image if self.options.lan else "Установка с SD-карты")
        ok = not missing
        if self.ready is not None:
            self.ready.set_items([{"text": ", ".join(missing) or mode, "ok": ok,
                                   "fix": self._settings, "tip": "Настройки мини-ПК"}])
        run = self.eng.running
        self.btn_start.setEnabled(ok and not run)
        if self.ready is not None:
            self.ready.setVisible(not run)
        return ok

    def _far_state(self):
        """Режим «издалека»: то же, что крупный этап и итог в окне."""
        stage, tone = self.stage.text(), self.stage.property("tone")
        e = self.eng
        if e.board_result and tone in ("ok", "err"):
            d = (uw.far_state("ok", hint=e._status[0]) if tone == "ok"
                 else uw.far_state("err", reason=e._status[0]))
        elif tone == "ok":
            d = uw.far_state("ok", hint=self._next_hint())
        elif tone == "err":
            d = uw.far_state("err", reason=self.err_card.reason.text())
        elif tone == "busy":
            d = uw.far_state("busy", stage, self.progress.value(),
                             hint="Идёт запись на eMMC — НЕ отключайте питание!" if e.critical else "")
        else:
            d = uw.far_state("wait", hint="" if e.running else "Нажмите «Старт»")
        if self.ready is not None and not self.ready.ready:
            d["btn_hint"] = "Не готово: " + ", ".join(self.ready.missing())
        elif e.critical:
            d["btn_hint"] = "Идёт запись — дождитесь"
        return d

    def _confirm_reflash(self, device, image: str) -> bool:
        """Рабочий поток ждёт только ответ на текущий запрос."""
        reply = queue.Queue(maxsize=1)
        self.reflash_requested.emit(device, image, reply)
        while True:
            self.eng.check_abort()
            try:
                return reply.get(timeout=0.2) is True
            except queue.Empty:
                continue

    @Slot(object, str, object)
    def _ask_reflash(self, device, image, reply):
        accepted = False
        try:
            if self.eng.stop_event.is_set() or not self.eng.running:
                return
            serial, cid = device
            message = QMessageBox(self)
            message.setIcon(QMessageBox.Warning)
            message.setWindowTitle("Повторная прошивка мини-ПК")
            message.setTextFormat(Qt.PlainText)
            message.setText("Этот мини-ПК уже прошит. Вы точно хотите прошить его повторно?")
            message.setInformativeText(
                (f"Номер платы: {serial}\n" if serial else "") +
                f"CID eMMC: {cid}\nОбраз: {image}\n\nТекущая система и данные на eMMC будут перезаписаны."
            )
            message.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
            message.button(QMessageBox.Yes).setText("Да, прошить")
            message.button(QMessageBox.No).setText("Нет")
            message.setDefaultButton(QMessageBox.No)
            message.setEscapeButton(QMessageBox.No)
            accepted = message.exec() == QMessageBox.Yes
        finally:
            reply.put(accepted)

    def _check_board(self):
        if hasattr(self, "station_guard") and not self.station_guard():
            return
        if self.eng.running or not self.options.lan:
            return
        if not self.options.keys or not self.options.password:
            QMessageBox.warning(self, "Проверка платы", "Укажите ключи платы и пароль мини-ПК в настройках LAN.")
            return
        self.eng.start_check(self.options)
        self._render()

    def _prepare(self):
        if self.eng.running or not self.options.lan:
            return
        if not all((self.options.image, self.options.work, self.options.kit)):
            QMessageBox.warning(self, "Подготовка IMG", "Укажите IMG, комплект O1 и рабочую папку.")
            return
        if hasattr(self, "station_guard") and not self.station_guard(exclusive=True):
            return
        self.eng.start_preparation(self.options)
        self._render()

    def _start(self):
        """Пароль мини-ПК в коде не хранится: при первом запуске на станции — спросить и запомнить (DPAPI)."""
        if self.eng.running or not self._refresh_ready():
            return
        if self.options.lan and QMessageBox.question(
            self, "Запись eMMC · Orange Pi O1",
            f"Образ: {self.options.image}\nПодключите одну плату напрямую к Ethernet без SD и включите питание.\n"
            "Каждая подключённая заводская плата будет перезаписана автоматически до нажатия «Стоп».\n"
            "Первую плату ждём до 10 минут. Следующие — без ограничения времени. "
            "Уже прошитые платы в партии будут пропущены.\nНачать поиск?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) != QMessageBox.Yes:
            self.eng.log("Поиск отменён. Запись не запускалась.", "info")
            return
        if self.options.lan:
            self.eng.board_result = ""
            self.eng.set_status("Проверка входа перед поиском", "wait")
            self._render()
        self.eng.on_verified = None
        if site.enabled():
            from uti import login
            if not login.ask(self, site.SHEET):
                self.eng.set_status("Вход не подтверждён", "wait")
                self.eng.log("Поиск не запущен: требуется вход сотрудника с доступом к «Мини ПК».", "warn")
                return
            self.eng.on_verified = self._register
        if hasattr(self, "station_guard") and not self.station_guard():
            self.eng.set_status("Запуск отменён", "wait")
            return
        core.PASSWORD = self.options.password
        self.eng.lan_options = self.options if self.options.lan else None
        if self.options.lan:
            self.eng.set_status("Ожидание мини-ПК · до 10 минут", "wait")
        self.eng.start_process()
        if self.eng.on_verified:
            site.retry(self.eng.log)

    def _register(self, serial: str, source: str) -> None:
        if self.eng.lan_options:
            site.record(serial, source, self.eng.log, self.eng.previous_cid, self.eng.flash_reference)
        else:
            site.record(serial, source, self.eng.log)

    def closeEvent(self, ev):
        if self.eng.running and self.eng.lan_options:
            ev.ignore()
            if self.eng.critical:
                QMessageBox.warning(self, "Запись eMMC", "Дождитесь проверки записи. Не выключайте питание.")
            else:
                self._stop()
            return
        if self.eng.critical:
            if QMessageBox.question(self, "Идёт запись на eMMC",
                                    "Прерывание сейчас может испортить образ.\nВсё равно выйти?") != QMessageBox.Yes:
                ev.ignore()
                return
        elif self.eng.running:
            if QMessageBox.question(self, "Выход", "Идёт прошивка. Остановить и выйти?") != QMessageBox.Yes:
                ev.ignore()
                return
        self.eng.shutdown()
        self.timer.stop()
        taskbar.clear(self)
        ev.accept()


def _count(key, seconds=None, ok=True, serial=None):
    """Общий счётчик операций УТИ Флешера и учёт дня (ok=False — ошибка, только в учёт дня)."""
    try:
        from uti import counters
        if ok:
            counters.add(key, seconds=seconds, serial=serial)
        else:
            counters.fail(key, seconds=seconds, serial=serial)
    except Exception:                                    # noqa: BLE001 — нет пакета uti / ошибка записи
        pass
