"""Окно раздела «Роутер» (PySide6): статус, этапы, устройство, журнал. Логика — core.Engine в потоке.

Окно без прокрутки: всё помещается от 1280×680 (ноутбук 14" с масштабом 150 %) и больше. Настройки —
в отдельном окне «Настройки…», в главном — короткая сводка. На низком экране (< 780 px) — компактная
раскладка (меньше отступы и кнопки, без подзаголовка), на узком (< 1180 px) — уже левая колонка.
"""

import os
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton, QSizePolicy,
                               QSpinBox, QVBoxLayout, QWidget)

try:
    from uti import theme                       # общая тема (uti_flasher/uti/theme.py)
except ImportError:                             # раздел запущен отдельно: подключаем uti из соседней папки
    import sys as _sys
    _sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                                     "uti_flasher"))
    from uti import theme
from uti import widgets as uw                     # noqa: E402 — общие компоненты (путь к uti подключён выше)
from . import __version__, core, site


class _Silent:
    """Заглушка модуля uti (старая оболочка без sound/taskbar): любой вызов ничего не делает."""

    def __getattr__(self, _name):
        return lambda *a, **k: None


try:
    from uti import sound, taskbar                # звуки потока и прогресс на панели задач (общие)
except ImportError:
    sound, taskbar = None, _Silent()             # звук — свои тоны (play_sound), панель задач — без прогресса
set_tone = getattr(theme, "set_tone", lambda *a, **k: None)
notify = getattr(theme, "notify", lambda *a, **k: None)
bind_keys = getattr(theme, "bind_keys", lambda *a, **k: (None, []))
ask_stop = getattr(theme, "ask_stop", lambda *a, **k: True)
_LABELS = getattr(theme, "LABELS", {})            # общие подписи; старая оболочка без них — свои слова


def label(key, default):
    return _LABELS.get(key, default)


NEXT_HINT = "Отключите роутер и подключите следующий"
# что делать при ошибке этапа — одна строка под причиной
WHAT_TO_DO = {
    "identify": "Проверьте кабель LAN и питание, затем нажмите «Повторить этап».",
    "upload": "Проверьте кабель и архив в «Настройки…», затем повторите только заливку архива.",
    "restore": "Проверьте кабель и архив в «Настройки…», затем повторите только восстановление.",
    "reboot": "Дождитесь загрузки роутера и проверьте кабель; при необходимости увеличьте ожидание в «Настройки…».",
    "verify": "Проверьте пароль root и архив в «Настройки…», затем повторите только проверку.",
}
WHAT_TO_DO_DEFAULT = "Проверьте кабель и питание, затем нажмите «Повторить этап»."

C = theme.C
card, caption = theme.card, theme.caption
COMPACT_H = 780          # ниже — компактная раскладка по высоте
NARROW_W = 1180          # уже — узкая левая колонка


def fmt_hms(sec):
    sec = int(sec or 0)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


class Bridge(QObject, core.Reporter):
    """События потока → окно (сигналы Qt доставляются в поток окна)."""
    sig_log = Signal(str, str)
    sig_stage = Signal(str, str)
    sig_status = Signal(str, str)
    sig_progress = Signal(int)
    sig_dev_start = Signal(int)
    sig_dev_done = Signal(int, bool, float, dict)
    sig_retry = Signal(int, str, str)            # номер устройства, этап, текст ошибки
    sig_online = Signal(bool, bool)
    sig_sound = Signal(str)
    sig_site = Signal(object, list)              # итог отправки на сайт, строки журнала

    def __init__(self):
        super().__init__()
        self._decided = threading.Event()

    def ask_after_error(self, number, step, error, stop):
        """Из рабочего потока: показать кнопку повтора и ждать решения оператора."""
        self._decided.clear()
        self.sig_retry.emit(number, step or "", error)
        while not self._decided.wait(0.2):
            if stop.is_set():
                return False
        return True

    def decide_retry(self):
        self._decided.set()

    def log(self, msg, kind="info"):
        self.sig_log.emit(str(msg), kind)

    def stage(self, step, state):
        self.sig_stage.emit(step, state)

    def status(self, text, kind="info"):
        self.sig_status.emit(text, kind)

    def progress(self, pct):
        self.sig_progress.emit(int(pct))

    def device_started(self, number):
        self.sig_dev_start.emit(number)

    def device_finished(self, number, ok, seconds, info):
        self.sig_dev_done.emit(number, ok, float(seconds), dict(info))

    def online(self, flash, done):
        self.sig_online.emit(bool(flash), bool(done))

    def sound(self, event):
        self.sig_sound.emit(event)


def play_sound(event):
    """Звук события: общий модуль uti/sound.py (флажок «Звук» в стартовом окне); без uti — свои тоны."""
    if sound is not None:
        sound.play(event)
        return
    try:
        import winsound
        tones = {"connected": [(1000, 150)], "attention": [(988, 160), (0, 90), (988, 160)],
                 "ok": [(800, 200), (1200, 400)], "error": [(400, 500)]}[event]
        threading.Thread(target=lambda: [winsound.Beep(f, d) for f, d in tones], daemon=True).start()
    except Exception:                                    # noqa: BLE001 — без звука
        pass


def _count(key, seconds=None, ok=True, serial=None):
    """Общий счётчик операций УТИ Флешера и учёт дня (ok=False — ошибка, только в учёт дня)."""
    try:
        from uti import counters
        if ok:
            counters.add(key, seconds=seconds, serial=serial)
        else:
            counters.fail(key, seconds=seconds, serial=serial)
    except Exception:                                    # noqa: BLE001
        pass


def _busy(on):
    try:
        from uti import busy
        busy.enter() if on else busy.leave()
    except Exception:                                    # noqa: BLE001
        pass


def ask_password(parent):
    """Спросить и запомнить пароль root настроенного роутера. True — сохранён."""
    pwd, ok = QInputDialog.getText(parent, "Пароль root",
                                   "Пароль root настроенного роутера (тот, что в архиве настроек).\n"
                                   "Запомнится на этом компьютере в зашифрованном виде:", QLineEdit.Password)
    if not ok or not pwd:
        return False
    try:
        core.save_password(pwd)
    except OSError as e:
        QMessageBox.warning(parent, "Пароль root", f"Пароль не сохранён:\n{e}")
        return False
    return True


class SettingsDialog(QDialog):
    """Настройки раздела: адреса, архив, версия прошивки, ожидание, поток, пароль root."""

    def __init__(self, s, parent=None):
        super().__init__(parent)
        self.s = s
        self.setWindowTitle("Настройки — Роутер")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        form = QFormLayout()
        form.setSpacing(8)
        self.f_flash = QLineEdit(s.flash_ip)
        self.f_flash.setToolTip("Адрес LAN нового (заводского) роутера: на нём ssh root без пароля")
        self.f_done = QLineEdit(s.done_ip)
        self.f_done.setToolTip("Адрес WAN роутера после заливки настроек из архива")
        brow = QHBoxLayout()
        self.f_backup = QLineEdit(s.backup)
        self.f_backup.setReadOnly(True)
        b = QPushButton("Выбрать…")
        b.setObjectName("small")
        b.setToolTip("Архив настроек: backup.tar.gz (sysupgrade -b или LuCI «Резервная копия»)")
        b.clicked.connect(self._pick)
        brow.addWidget(self.f_backup, 1)
        brow.addWidget(b)
        self.f_fw = QLineEdit(s.expected_fw)
        self.f_fw.setPlaceholderText("не сверять")
        self.f_fw.setToolTip("Часть строки версии прошивки (например 23.05.5). Другая версия — роутер не "
                             "настраивается.\nПусто — версия только пишется в журнал.")
        self.f_timeout = QSpinBox()
        self.f_timeout.setRange(60, 900)
        self.f_timeout.setSuffix(" с")
        self.f_timeout.setValue(int(s.reboot_timeout))
        self.f_reminder = QSpinBox()
        self.f_reminder.setRange(1, 300)
        self.f_reminder.setSuffix(" с")
        self.f_reminder.setValue(int(s.reminder_interval))
        self.f_reminder.setToolTip("Как часто повторять звук и подсказку, пока роутер не появился на рабочем адресе")
        self.f_cont = QCheckBox("На поток: после роутера ждать следующий")
        self.f_cont.setChecked(bool(s.continuous))
        self.btn_pwd = QPushButton()
        self.btn_pwd.setObjectName("small")
        self.btn_pwd.clicked.connect(lambda: ask_password(self) and self._show_pwd())
        self._show_pwd()
        form.addRow("Заводской адрес", self.f_flash)
        form.addRow("Рабочий адрес", self.f_done)
        form.addRow("Архив настроек", brow)
        form.addRow("Версия прошивки", self.f_fw)
        form.addRow("Ждать после перезагрузки", self.f_timeout)
        form.addRow("Напоминание о кабеле", self.f_reminder)
        form.addRow("Пароль root", self.btn_pwd)
        lay.addLayout(form)
        lay.addWidget(self.f_cont)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self._show_archive()
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setText("Сохранить")
        bb.button(QDialogButtonBox.Cancel).setText("Отмена")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _show_pwd(self):
        has = bool(core.load_password())
        self.btn_pwd.setText("Задан — сменить…" if has else "Не задан — задать…")
        theme.set_state(self.btn_pwd, "tone", "" if has else "warn")

    def _pick(self):
        start = os.path.dirname(self.f_backup.text()) or os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "Архив настроек роутера", start,
                                              "Архив (*.tar.gz *.tgz);;Все файлы (*)")
        if path:
            self.f_backup.setText(os.path.normpath(path))
            self._show_archive()

    def _show_archive(self):
        try:
            b = core.load_backup(self.f_backup.text().strip())
            self.info.setText(f"Архив: {b.files} файлов, сверяются {len(b.configs)} файлов /etc/config"
                              + (f"; {b.junk} временных .uci-* не будут залиты" if b.junk else ""))
            theme.set_state(self.info, "tone", "muted")
        except core.StepError as e:
            self.info.setText(str(e))
            theme.set_state(self.info, "tone", "err")

    def accept(self):
        s = self.s
        s.flash_ip, s.done_ip = self.f_flash.text().strip(), self.f_done.text().strip()
        s.backup, s.expected_fw = self.f_backup.text().strip(), self.f_fw.text().strip()
        s.reboot_timeout, s.continuous = self.f_timeout.value(), self.f_cont.isChecked()
        s.reminder_interval = self.f_reminder.value()
        try:
            s.save()
        except OSError as e:
            QMessageBox.warning(self, "Настройки", f"Настройки не сохранены:\n{e}")
        super().accept()


class MainWindow(QWidget):
    LOG_HEADINGS = (("▶ ", "event"),
                    ("═══ ", "event"),
                    ("Роутер настроен и проверен", "ok"),
                    ("Роутер проверен:", "ok"),
                    ("Ошибка на этапе", "error"),
                    ("Можно переставить LAN-кабель", "warn"))

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{label('router', 'Роутер')} {__version__}")
        self.setMinimumSize(900, 560)
        self.s = core.Settings.load()
        self.stop = threading.Event()
        self.thread = self.engine = None
        self.bridge = Bridge()
        self.done = self.errors = 0
        self.times = []
        self.session_t0 = self.dev_t0 = None
        self._compact = None
        self._last_ok = None                      # итог последнего роутера (для панели задач)
        self._err_stage = None
        self._flushing = False
        self._build()
        self._wire()
        self._show_summary()
        self._online(False, False)
        self._status("Готов к работе")
        self._set_running(False)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(500)
        self._log(f"Данные раздела: {core.data_dir()}", "info")
        self.site_timer = QTimer(self)                    # очередь на сайт: нет связи или входа — повтор раз в минуту
        self.site_timer.timeout.connect(self.flush_site)
        self.site_timer.start(60000)
        self.flush_site()

    def _build(self):
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(16, 16, 16, 16)
        self.outer.setSpacing(12)
        head = QHBoxLayout()
        sub = f"версия {__version__} · OpenWrt: заливка настроек и проверка"
        self.brand = (theme.section_brand("router", sub) if hasattr(theme, "section_brand")
                      else theme.brand("Р", label("router", "Роутер"), sub))
        head.addWidget(self.brand, 1)
        self.head_status = uw.chip("○ нет роутера")          # статус — залитый чип, не кнопка
        head.addWidget(self.head_status)
        self.btn_settings = QPushButton(label("settings", "Настройки"))
        self.btn_settings.setObjectName("small")
        self.btn_settings.setToolTip("Адреса роутера, архив настроек, версия прошивки, пароль root")
        head.addWidget(self.btn_settings)
        self.outer.addLayout(head)

        body = QHBoxLayout()
        self.body = body
        body.setSpacing(12)
        self.left = QWidget()
        left = QVBoxLayout(self.left)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(12)
        self.left_lay = left
        self.cards = []

        c, lay = card()
        self.cards.append(lay)
        self.status = QLabel()
        self.status.setObjectName("chip")                    # состояние линии — крупный залитый чип (tone)
        self.status.setProperty("size", "lg")
        self.status.setWordWrap(True)
        self.status.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.status)
        self.lbl_flash, self.lbl_done = QLabel(), QLabel()
        lay.addWidget(self.lbl_flash)
        lay.addWidget(self.lbl_done)
        left.addWidget(c)

        c, lay = card()
        self.cards.append(lay)
        lay.addWidget(caption(label("stages", "Этапы")))
        self.stage_list = uw.StageList(core.STEPS, spacing=6)     # общий вид этапов (uti/widgets.StageList)
        self.step_rows = self.stage_list.rows
        lay.addWidget(self.stage_list)
        left.addWidget(c)

        c, lay = card()
        self.cards.append(lay)
        lay.addWidget(caption("Настройки"))
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.RichText)
        lay.addWidget(self.summary)
        left.addWidget(c)
        left.addStretch(1)
        body.addWidget(self.left)

        right = QVBoxLayout()
        right.setSpacing(12)
        self.right_lay = right
        c, lay = card()
        self.cards.append(lay)
        top = QHBoxLayout()
        box = QVBoxLayout()
        box.setSpacing(2)
        self.dev_title = QLabel(label("device_no", "Устройство №{n}").format(n=1))
        self.dev_title.setObjectName("title")
        box.addWidget(self.dev_title)
        self.stage_lbl = QLabel("Ожидание роутера")
        self.stage_lbl.setObjectName("stageBig")              # этап словами — основным шрифтом
        self.stage_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # длинный этап не раздвигает окно
        box.addWidget(self.stage_lbl)
        # после успеха — «отключите и подключите следующий»; ошибка — карточкой ниже (ErrorCard)
        self.next_lbl = QLabel()
        self.next_lbl.setObjectName("nextHint")
        self.next_lbl.setWordWrap(True)
        self.next_lbl.hide()
        box.addWidget(self.next_lbl)
        self.dev_info = QLabel("")
        self.dev_info.setObjectName("muted")
        self.dev_info.setWordWrap(True)
        self.dev_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.dev_info)
        top.addLayout(box, 1)
        self.strip = uw.SessionStrip(framed=False)            # общая полоса счётчиков сессии
        top.addWidget(self.strip, 0, Qt.AlignTop)
        lay.addLayout(top)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        lay.addWidget(self.progress)
        right.addWidget(c)
        # Поток встаёт на паузу; «Повторить этап» продолжает то же устройство с места ошибки.
        self.err_card = uw.ErrorCard("Ошибка — поток на паузе", "Повторить этап")
        right.addWidget(self.err_card)

        c, lay = card()
        self.cards.append(lay)
        hl = QHBoxLayout()
        hl.addWidget(caption(label("log", "Журнал")))
        hl.addStretch(1)
        self.btn_journal = QPushButton("Журнал роутеров")
        self.btn_journal = QPushButton("Журнал роутеров")
        self.btn_journal.setObjectName("pick")
        self.btn_journal.setToolTip("Открыть «Настроенные роутеры.txt» (MAC, модель, прошивка, результат)")
        hl.addWidget(self.btn_journal)
        self.only_events = QCheckBox(label("only_events", "Только события"))
        hl.addWidget(self.only_events)
        lay.addLayout(hl)
        self.log_view = uw.LogView("Журнал пуст. Подключите роутер и нажмите «Старт».", log_dir=core.data_dir,
                                   name="роутер", max_lines=1000, heading_size=15)
        self.log_view.bind_filter(self.only_events)
        self.log_view.setMinimumHeight(120)
        lay.addWidget(self.log_view, 1)
        right.addWidget(c, 1)

        btns = QHBoxLayout()
        self.btn_start = QPushButton(label("start", "Старт"))
        self.btn_start.setObjectName("start")
        self.btn_start.setToolTip("Ждать роутер: новый — настроить и проверить, уже настроенный — только проверить")
        bind_keys(self, self.btn_start)                   # F5 — «Старт»
        self.btn_check = QPushButton("Проверить роутер")
        self.btn_check.setObjectName("pick")
        self.btn_check.setToolTip("Только проверка роутера на рабочем адресе, без заливки")
        self.btn_stop = QPushButton("■  Стоп")
        self.btn_stop.setObjectName("stop")
        self.main_btns = (self.btn_start, self.btn_check, self.btn_stop)
        btns.addWidget(self.btn_start, 2)
        btns.addWidget(self.btn_check, 1)
        btns.addWidget(self.btn_stop, 1)
        # готовность перед стартом: архив и пароль root (обязательные), «Исправить» — окно настроек / пароль
        self.ready = uw.ReadyBar() if hasattr(uw, "ReadyBar") else None
        if self.ready is not None:
            right.addWidget(self.ready)
        right.addLayout(btns)
        body.addLayout(right, 1)
        self.outer.addLayout(body, 1)
        self._apply_compact(self.width(), self.height())
        if hasattr(uw, "FarView"):                        # F11 — режим «издалека»
            self.far = uw.FarView(self, self._far_state, self.btn_start, self.btn_stop, "router")
        uw.first_focus(self.btn_start)                    # рамка фокуса — у «Старт», а не у «Настройки»

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._apply_compact(self.width(), self.height())

    def _apply_compact(self, w, h):
        mode = (h < COMPACT_H, w < NARROW_W)
        if mode == self._compact:
            return
        self._compact = mode
        low, narrow = mode
        margin, spacing = (10, 8) if low else (16, 12)
        self.outer.setContentsMargins(margin, margin, margin, margin)
        for layout in (self.outer, self.body, self.left_lay, self.right_lay):
            layout.setSpacing(spacing)
        for card in self.cards:
            card.setContentsMargins(14, spacing, 14, spacing)
            card.setSpacing(4 if low else 8)
        self.stage_list.setSpacing(2 if low else 6)
        self.strip.set_compact(low)
        subtitle = getattr(self.brand, "subtitle", None)
        if subtitle is not None:
            subtitle.setVisible(not low)
        self.left.setFixedWidth(250 if narrow else 320)
        for button in self.main_btns:
            button.setMinimumHeight(36 if low else 42)
        self.status.setMinimumHeight(30 if low else 40)
        self.btn_check.setText("Проверить" if narrow else "Проверить роутер")

    def _wire(self):
        b = self.bridge
        b.sig_log.connect(self._log)
        b.sig_stage.connect(self._set_stage)
        b.sig_status.connect(self._status)
        b.sig_progress.connect(self._progress)
        b.sig_dev_start.connect(self._dev_start)
        b.sig_dev_done.connect(self._dev_done)
        b.sig_retry.connect(self._retry_error)
        b.sig_online.connect(self._online)
        b.sig_sound.connect(play_sound)
        b.sig_site.connect(self._site_flushed)
        self.btn_start.clicked.connect(lambda: self._start(False))
        self.btn_check.clicked.connect(lambda: self._start(True))
        self.btn_stop.clicked.connect(self._stop)
        self.err_card.primaryClicked.connect(self._retry)
        self.btn_settings.clicked.connect(self.open_settings)
        self.btn_journal.clicked.connect(self._open_journal)

    def open_settings(self):
        if SettingsDialog(self.s, self).exec():
            self._show_summary()
            self._online(False, False)
        self._refresh_ready()                    # пароль мог быть задан и при «Отмена»

    def _ready_items(self):
        try:
            core.load_backup(self.s.backup)
            arch_ok, arch_tip = True, f"Архив: {self.s.backup}"
        except core.StepError as e:
            arch_ok, arch_tip = False, str(e)
        items = [{"text": "Архив настроек", "ok": arch_ok, "fix": self.open_settings, "tip": arch_tip},
                 {"text": "Пароль root", "ok": bool(core.load_password()), "fix": self._fix_password,
                  "tip": "Пароль root настроенного роутера (хранится зашифрованным на этом ПК)"}]
        if site.enabled():
            team = site.team()
            items.append({"text": "Исполнитель", "ok": bool(team), "required": False, "fix": self.login,
                          "tip": "На сайт запишутся: " + ", ".join(n for n, _p in team) if team else
                                 "Исполнитель не вошёл — роутеры не запишутся на сайт"})
        return items

    def login(self):
        """Общий вход сотрудников (стартовое окно). True — есть кому записывать."""
        try:
            from uti import login
        except ImportError:
            return False
        team = login.ask(self, site.SHEET)
        self._refresh_ready()
        self.flush_site()
        return bool(team)

    def _to_site(self, info):
        """Настроенный роутер — в очередь на сайт. Только проверенный (без заливки) роутер не записывается."""
        if not info.get("fw") or not site.enabled():
            return
        team = site.team()
        if not info.get("mac") or not team:
            self._log("Сайт: роутер не записан — " + ("исполнитель не вошёл" if info.get("mac") else "MAC не определён"), "warn")
            return
        try:
            site.enqueue(site.make_item([n for n, _p in team], info))
        except OSError as e:
            self._log(f"Сайт: роутер {info['mac']} не поставлен в очередь: {e}", "error")
            return
        self.flush_site()

    def flush_site(self):
        if self._flushing or not site.pending():
            return
        self._flushing = True
        pins, msgs, done = dict(site.team()), [], self.bridge.sig_site

        def work():
            try:
                res = site.flush(pins, lambda m, k="info": msgs.append((m, k)))
            except Exception as e:                       # noqa: BLE001 — сайт не должен мешать настройке
                res = (0, 0, f"{type(e).__name__}: {e}")
            try:
                done.emit(res, msgs)
            except RuntimeError:                         # окно уже закрыто
                pass
        threading.Thread(target=work, daemon=True).start()

    def _site_flushed(self, res, msgs):
        self._flushing = False
        for m, k in msgs:
            self._log(m, k)
        _sent, left, why = res
        if why and (left, why) != getattr(self, "_site_said", None):    # раз в минуту одно и то же не повторяем
            self._log(f"Сайт: в очереди {left} — {why}", "warn")
        self._site_said = (left, why)

    def _fix_password(self):
        if ask_password(self):
            self._show_summary()
        self._refresh_ready()

    def _refresh_ready(self):
        """Готовность: пересчёт пунктов; «Старт» и «Проверить» — только когда обязательные зелёные."""
        running = getattr(self, "_running", False)
        ok = True
        if self.ready is not None:
            ok = self.ready.set_items(self._ready_items())
            self.ready.setVisible(not running)
        self.btn_start.setEnabled(ok and not running)
        self.btn_check.setEnabled(ok and not running)
        return ok

    def _far_state(self):
        """Режим «издалека»: то же, что крупный этап и итог в окне."""
        text, tone = self.stage_lbl.text(), self.stage_lbl.property("tone")
        if tone == "ok":
            d = uw.far_state("ok", hint=NEXT_HINT)
        elif tone == "err":
            d = uw.far_state("err", reason=self.err_card.reason.text())
        elif tone == "busy" and self.dev_t0 is not None:
            d = uw.far_state("busy", text, self.progress.value())
        else:
            d = uw.far_state("wait", hint="" if self.btn_stop.isEnabled() else "Нажмите «Старт»")
        if self.ready is not None and not self.ready.ready:
            d["btn_hint"] = "Не готово: " + ", ".join(self.ready.missing())
        return d

    def _show_summary(self):
        s = self.s
        try:
            b = core.load_backup(s.backup)
            arch = f"{os.path.basename(s.backup)} · {b.files} файлов"
            arch_col = C["text"]
        except core.StepError as e:
            arch, arch_col = str(e), C["red"]
        has_pwd = bool(core.load_password())
        rows = [("Архив", arch, arch_col),
                ("Прошивка", s.expected_fw or "не сверяется", C["text"]),
                ("Пароль root", "задан" if has_pwd else "не задан", C["text"] if has_pwd else C["amber"]),
                ("Режим", "на поток" if s.continuous else "один роутер", C["text"])]
        esc = lambda t: str(t).replace("&", "&amp;").replace("<", "&lt;")      # noqa: E731
        self.summary.setText("<br>".join(f"<span style='color:{C['muted']}'>{k}:</span> "
                                         f"<span style='color:{col}'>{esc(v)}</span>" for k, v, col in rows))

    def _open_journal(self):
        path = os.path.join(core.data_dir(), "Настроенные роутеры.txt")
        if not os.path.exists(path):
            QMessageBox.information(self, "Журнал роутеров", "Журнал пока пуст — ни один роутер не настраивался.")
            return
        os.startfile(path)                                  # noqa: S606 — свой файл журнала

    def _start(self, check_only):
        if self.thread and self.thread.is_alive():
            return
        try:
            core.load_backup(self.s.backup)
        except core.StepError as e:
            QMessageBox.warning(self, "Роутер", f"{e}\n\nВыберите архив в окне настроек.")
            self.open_settings()                     # сразу окно настроек, а не только предупреждение
            return
        if not core.load_password():
            if not ask_password(self):
                return
            self._show_summary()
            self._refresh_ready()
        if site.enabled() and not site.team() and not check_only and not self.login():
            if QMessageBox.question(self, "Исполнитель", "Исполнитель не вошёл — роутеры НЕ будут записаны на сайт.\n"
                                    "Настраивать без записи на сайт?") != QMessageBox.Yes:
                return
        if hasattr(self, "station_guard") and not self.station_guard():
            return
        self.stop.clear()
        self._last_ok = None
        self.session_t0 = self.session_t0 or time.time()
        self.engine = eng = core.Engine(self.s, self.bridge, self.stop, password=core.load_password())
        self._set_running(True)

        def work():
            _busy(True)
            try:
                eng.run(check_only=check_only)
            finally:
                _busy(False)
                self.bridge.sig_status.emit("__finished__", "")

        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()

    def _stop(self):
        # роутер в середине этапа — подтверждение («Нет» по умолчанию); ждём роутер — сразу
        if not self.stop.is_set() and not ask_stop(
                self, self.dev_t0 is not None,
                "Роутер в середине настройки. Остановить сейчас?\nНастройки могут остаться залитыми не полностью."):
            return
        self.stop.set()
        self._status("Остановка…")

    def _set_running(self, run):
        self.btn_start.setEnabled(not run)
        self.btn_check.setEnabled(not run)
        self.btn_stop.setEnabled(run)
        self.btn_settings.setEnabled(not run)
        self._running = run
        if not run:
            self._refresh_ready()
        elif self.ready is not None:
            self.ready.hide()

    def _status(self, text, kind="info"):
        if text == "__finished__":
            self._set_running(False)
            self.dev_t0 = None
            if self._last_ok is not False:          # последняя ошибка остаётся красной на панели задач
                taskbar.clear(self)
            return
        if text in ("Подключите роутер",) or text.startswith("Ожидание роутера"):
            taskbar.busy(self)                       # ждём роутер — бегущая полоса на панели задач
        self.status.setText(f"●  {text}")
        set_tone(self.status, {"ok": "ok", "error": "err"}.get(kind, "busy"))

    def _set_stage(self, key, state):
        if key not in self.step_rows:
            return
        self.stage_list.set(key, state)
        if state == "active":
            self.stage_lbl.setText(core.STEP_TITLES[key])
            set_tone(self.stage_lbl, "idle" if key == "wait" else "busy")
            if key == "wait":                          # новый цикл: итог прошлого роутера убрать
                self.err_card.hide()
                self.next_lbl.hide()
        elif state == "error":
            self._err_stage = key
            self.stage_lbl.setText("Ошибка")              # крупно и коротко; этап и причина — строкой ниже
            set_tone(self.stage_lbl, "err")

    def _progress(self, pct):
        self.progress.setValue(pct)
        if self.dev_t0 is not None and pct > 0:
            taskbar.progress(self, pct)

    def _online(self, flash, done):
        def show(lbl, on, ip, what):
            lbl.setText(f"● {ip} — {what}" + (" — на связи" if on else ""))
            set_tone(lbl, "ok" if on else "muted")
        show(self.lbl_flash, flash, self.s.flash_ip, "новый")
        show(self.lbl_done, done, self.s.done_ip, "настроенный")
        on = flash or done
        self.head_status.setText("● роутер на связи" if on else "○ нет роутера")
        set_tone(self.head_status, "ok" if on else "")

    def _dev_start(self, number):
        self.dev_t0 = time.time()
        self.dev_title.setText(label("device_no", "Устройство №{n}").format(n=self.done + self.errors + 1))
        self.dev_info.setText("")
        self.progress.setValue(0)
        self._log(f"═══ Устройство №{number}", "event")
        self._err_stage = None
        self.err_card.hide()
        self.next_lbl.hide()
        set_tone(self.stage_lbl, "busy")
        taskbar.progress(self, 0)

    def _retry_error(self, number, step, error):
        """Ошибка не завершает устройство: ждём исправления и повтора того же этапа."""
        self._err_stage = step
        self.stage_lbl.setText("Пауза — повтор этапа")
        set_tone(self.stage_lbl, "err")
        where = core.STEP_TITLES.get(step, step)
        todo = WHAT_TO_DO.get(step, WHAT_TO_DO_DEFAULT)
        self.err_card.show_error(f"Этап «{where}»: {error}", f"Что делать: {todo}")
        self.btn_settings.setEnabled(True)
        taskbar.error(self)
        notify(self, False, sound_on=False)

    def _retry(self):
        if self.engine is None:
            return
        try:
            self.engine.backup = core.load_backup(self.s.backup)
            self.engine.password = core.load_password()
        except core.StepError as e:
            self.err_card.show_error(str(e), "Выберите читаемый архив и повторите этап.")
            return
        self.err_card.hide()
        self.btn_settings.setEnabled(False)
        self.stage_lbl.setText(core.STEP_TITLES.get(self._err_stage, "Повтор этапа"))
        set_tone(self.stage_lbl, "busy")
        self._status("Повтор этапа…")
        self.bridge.decide_retry()

    def _dev_done(self, number, ok, seconds, info):
        self.dev_t0 = None
        self.times.append(seconds)
        self._last_ok = ok
        if ok:
            self.done += 1
            self.stage_lbl.setText("Готово")
            set_tone(self.stage_lbl, "ok")
            self.err_card.hide()
            self.next_lbl.setText(NEXT_HINT)
            self.next_lbl.show()
            taskbar.progress(self, 100)
            _count("router_flash", seconds, serial=info.get("mac"))
            self._to_site(info)
        else:
            self.errors += 1
            self.stage_lbl.setText("Ошибка")
            set_tone(self.stage_lbl, "err")
            where = core.STEP_TITLES.get(self._err_stage) if self._err_stage else ""
            todo = WHAT_TO_DO.get(getattr(self, "_err_stage", None), WHAT_TO_DO_DEFAULT)
            self.next_lbl.hide()
            self.err_card.show_error((f"Этап «{where}»: " if where else "")
                                     + (info.get("error") or "причина не указана — см. журнал"),
                                     f"Что делать: {todo}")
            taskbar.error(self)
            _count("router_flash", seconds, ok=False, serial=info.get("mac"))
        notify(self, ok, sound_on=False)                 # звук итога — от потока (sig_sound), здесь мигание
        self.strip.set_counts(self.done, self.errors)
        self.strip.set_time("device", seconds)
        self.dev_info.setText(" · ".join(x for x in (info.get("model"), info.get("mac") and f"MAC {info['mac']}",
                                                     info.get("fw")) if x))

    def _tick(self):
        now = time.time()
        if self.session_t0:
            self.strip.set_time("session", now - self.session_t0)
        if self.dev_t0:
            self.strip.set_time("device", now - self.dev_t0)
        self.strip.set_time("avg", sum(self.times) / len(self.times) if self.times else None)

    def _log(self, text, kind="info"):
        """Строка журнала: этапы и итоги — крупными цветными заголовками, подробности — обычным текстом."""
        ts = datetime.now().strftime("%H:%M:%S")
        head = next((h for h in self.LOG_HEADINGS if text.startswith(h[0])), None)
        if head:
            kind = head[1]
        self.log_view.add(text, kind, ts=ts, heading=head is not None)
        try:
            with open(os.path.join(core.data_dir(), f"router_{datetime.now():%Y-%m-%d}.log"), "a",
                      encoding="utf-8") as f:
                f.write(f"{ts} [{kind}] {text}\n")
        except OSError:
            pass

    def closeEvent(self, ev):
        if self.thread and self.thread.is_alive():
            if QMessageBox.question(self, "Выход", "Идёт настройка роутера. Остановить и выйти?") != QMessageBox.Yes:
                ev.ignore()
                return
            self.stop.set()
        self.timer.stop()
        self.site_timer.stop()
        taskbar.clear(self)
        ev.accept()


def run():
    """Отдельный запуск раздела без оболочки: python -m routerflash.gui (тема и курсоры — общие, uti/theme.py)."""
    import sys
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    theme.apply(app)
    w = MainWindow()
    w.resize(1280, 760)
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run())
