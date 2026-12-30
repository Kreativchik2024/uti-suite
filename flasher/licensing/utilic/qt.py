"""Окно «Лицензия» для флешеров (PySide6) — в общем тёмном оформлении программ УТИ.

Экран 1 — ввод: код этого компьютера (скопировать и отправить владельцу), поле ключа, понятные ошибки.
Экран 2 — ключ принят: разрешённые разделы, срок, номер ключа, кнопка «Продолжить».
station — необязательно: блок «Ключ станции» (сайт учёта) на экране 1; объект с hint() и check_and_save(key).

    from utilic.qt import ensure_license
    if not ensure_license(parent, "manet"):   # нет ключа / не тот раздел — окно ввода ключа
        sys.exit(1)
"""

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from .core import MODULES, LicenseError, check, current, install_key, machine_code, module_title

# Свои цвета — для отдельных программ; во флешере окно берёт цвета выбранной темы (use_theme)
C = {"bg": "#0a0f1e", "card": "#111a2e", "card2": "#0d1526", "border": "#1c2742", "text": "#e6ebf5",
     "muted": "#7c8aa8", "cyan": "#22d3ee", "green": "#22c55e", "red": "#ef4444", "amber": "#f59e0b",
     "log_bg": "#000000", "hover": "#1c2742", "hover_border": "#3d4a66", "pressed": "#0b1220", "disabled": "#3d4a66",
     "disabled_border": "#172038", "on_accent": "#04131a", "accent_hover": "#67e8f9", "accent_pressed": "#06b6d4",
     "focus_ring": "#a5f3fc", "start_dis_bg": "#164e5a", "start_dis_text": "#5b8a96"}


def use_theme():
    """Цвета темы флешера, если окно открыто из него (модуль uti.theme уже загружен)."""
    theme = sys.modules.get("uti.theme")
    if theme is not None:
        C.update({k: theme.C[k] for k in C if k in theme.C})


ICONS = {"camera": "📷", "manet": "📡", "minipc": "🖥"}


def build_qss():
    return f"""
QDialog#lic {{ background: {C['bg']}; }}
QDialog#lic QWidget {{ color: {C['text']}; font-family: 'Segoe UI'; font-size: 10pt; }}
QDialog#lic QLabel {{ background: transparent; }}
QDialog#lic QFrame#card {{ background: {C['card']}; border: 1px solid {C['border']}; border-radius: 14px; }}
QDialog#lic QLabel#title {{ font-size: 15pt; font-weight: 700; }}
QDialog#lic QLabel#caption {{ color: {C['muted']}; font-size: 7.5pt; font-weight: 600; letter-spacing: 1px; }}
QDialog#lic QLabel#muted {{ color: {C['muted']}; }}
QDialog#lic QLabel#code {{ font-family: 'Consolas'; font-size: 20pt; font-weight: 700; color: {C['cyan']};
               letter-spacing: 2px; }}
QDialog#lic QLabel#big {{ font-size: 18pt; font-weight: 700; color: {C['green']}; }}
QDialog#lic QLabel#check {{ font-size: 34pt; font-weight: 700; color: {C['green']}; background: rgba(34,197,94,.12);
                border: 2px solid {C['green']}; border-radius: 40px; min-width: 76px; max-width: 76px;
                min-height: 76px; max-height: 76px; qproperty-alignment: AlignCenter; }}
QDialog#lic QLabel#chip {{ background: {C['card2']}; border: 1px solid {C['border']}; border-radius: 10px; padding: 6px 12px;
               font-weight: 600; }}
QDialog#lic QLabel#chipOff {{ background: transparent; border: 1px dashed {C['border']}; border-radius: 10px; padding: 6px 12px;
                  color: {C['disabled']}; }}
QDialog#lic QPlainTextEdit {{ background: {C['log_bg']}; border: 1px solid {C['border']}; border-radius: 10px; padding: 8px;
                  font-family: 'Consolas'; font-size: 10.5pt; color: {C['text']}; }}
QDialog#lic QPlainTextEdit:focus {{ border-color: {C['cyan']}; }}
QDialog#lic QLineEdit {{ background: {C['log_bg']}; border: 1px solid {C['border']}; border-radius: 9px; padding: 7px 9px;
                  font-family: 'Consolas'; color: {C['text']}; }}
QDialog#lic QLineEdit:focus {{ border-color: {C['cyan']}; }}
QDialog#lic QPushButton {{ background: {C['card2']}; border: 1px solid {C['border']}; border-radius: 9px; padding: 8px 14px;
               color: {C['text']}; }}
QDialog#lic QPushButton:hover {{ background: {C['hover']}; border-color: {C['hover_border']}; }}
QDialog#lic QPushButton:focus {{ border-color: {C['cyan']}; }}
QDialog#lic QPushButton:pressed {{ background: {C['pressed']}; border-color: {C['cyan']}; }}
QDialog#lic QPushButton:disabled {{ color: {C['disabled']}; border-color: {C['disabled_border']}; }}
QDialog#lic QPushButton#primary {{ background: {C['cyan']}; color: {C['on_accent']}; border: 2px solid transparent; font-weight: 700;
                       font-size: 11pt; padding: 8px 20px; }}
QDialog#lic QPushButton#primary:hover {{ background: {C['accent_hover']}; }}
QDialog#lic QPushButton#primary:focus {{ border-color: {C['focus_ring']}; }}
QDialog#lic QPushButton#primary:pressed {{ background: {C['accent_pressed']}; }}
QDialog#lic QPushButton#primary:disabled {{ background: {C['start_dis_bg']}; color: {C['start_dis_text']}; border-color: transparent; }}
QDialog#lic QPushButton#ghost {{ background: {C['card2']}; color: {C['muted']}; }}
QDialog#lic QPushButton#ghost:hover {{ color: {C['text']}; background: {C['hover']}; }}
QDialog#lic QLineEdit:hover:!focus, QDialog#lic QPlainTextEdit:hover:!focus {{ border-color: {C['hover_border']}; }}
"""


def _card():
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(10)
    return f, lay


def _label(text, name=None, wrap=False):
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


class LicenseDialog(QDialog):
    """module — раздел, ради которого спрашиваем ключ (None — просто ввод/обновление ключа)."""

    def __init__(self, module=None, reason="", parent=None, station=None):
        super().__init__(parent)
        self.module = module
        self.station = station
        self.lic = None
        self.setObjectName("lic")
        use_theme()
        self.setStyleSheet(build_qss())
        self.setWindowTitle("Лицензия")
        self.setMinimumWidth(680)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        self.pages = QStackedWidget()
        root.addWidget(self.pages)
        self.pages.addWidget(self._build_input(reason))
        self.pages.addWidget(self._build_done())

    # ---------- экран 1: ввод ключа ----------
    def _build_input(self, reason):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        head = QHBoxLayout()
        icon = _label("🔑")
        icon.setStyleSheet("font-size: 26pt;")
        head.addWidget(icon)
        ht = QVBoxLayout()
        title = (f"Раздел «{module_title(self.module)}» — нужна лицензия" if self.module else "Лицензия программы")
        ht.addWidget(_label(title, "title"))
        sub = _label(self._reason_text(reason), "muted", wrap=True)
        sub.setStyleSheet(f"color: {C['amber']};" if reason else "")
        ht.addWidget(sub)
        head.addLayout(ht, 1)
        v.addLayout(head)

        c, lay = _card()
        lay.addWidget(_label("ШАГ 1 · КОД ЭТОГО КОМПЬЮТЕРА", "caption"))
        row = QHBoxLayout()
        self.code = _label(machine_code(), "code")
        self.code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row.addWidget(self.code, 1)
        self.btn_copy = QPushButton("Копировать код ПК")
        self.btn_copy.clicked.connect(self._copy_code)
        row.addWidget(self.btn_copy)
        lay.addLayout(row)
        lay.addWidget(_label("Отправьте этот код владельцу программы — он выдаст ключ для этого компьютера.",
                             "muted", wrap=True))
        v.addWidget(c)

        c, lay = _card()
        lay.addWidget(_label("ШАГ 2 · КЛЮЧ", "caption"))
        self.key = QPlainTextEdit()
        self.key.setPlaceholderText("Вставьте ключ: XXXXX-XXXXX-XXXXX-…  (135 знаков, группы по 5)")
        self.key.setFixedHeight(96)
        self.key.textChanged.connect(self._key_changed)
        lay.addWidget(self.key)
        kr = QHBoxLayout()
        paste = QPushButton("Вставить из буфера")
        paste.clicked.connect(lambda: self.key.setPlainText(QGuiApplication.clipboard().text().strip()))
        kr.addWidget(paste)
        self.counter = _label("", "muted")
        kr.addWidget(self.counter, 1, Qt.AlignRight)
        lay.addLayout(kr)
        self.msg = _label("", wrap=True)
        self.msg.hide()
        lay.addWidget(self.msg)
        v.addWidget(c)
        if self.station is not None:
            v.addWidget(self._build_station())

        bb = QHBoxLayout()
        cancel = QPushButton("Закрыть")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        bb.addWidget(cancel)
        bb.addStretch(1)
        self.btn_ok = QPushButton("Активировать")
        self.btn_ok.setObjectName("primary")
        self.btn_ok.setDefault(True)
        self.btn_ok.setEnabled(False)
        self.btn_ok.clicked.connect(self.activate)
        bb.addWidget(self.btn_ok)
        v.addLayout(bb)
        return w

    def _build_station(self):
        """Ключ станции: выдаётся на сайте («Станции»), один на компьютер — для всех разделов."""
        c, lay = _card()
        lay.addWidget(_label("КЛЮЧ СТАНЦИИ · САЙТ УЧЁТА", "caption"))
        self.st_state = _label("", "muted", wrap=True)
        lay.addWidget(self.st_state)
        row = QHBoxLayout()
        self.st_key = QLineEdit()
        self.st_key.setEchoMode(QLineEdit.Password)
        self.st_key.setPlaceholderText("ключ с сайта: Администрирование → «Станции» → «Выдать ключ»")
        row.addWidget(self.st_key, 1)
        self.st_btn = QPushButton("Сохранить ключ станции")
        self.st_btn.clicked.connect(self._save_station)
        row.addWidget(self.st_btn)
        lay.addLayout(row)
        self.st_msg = _label("", wrap=True)
        self.st_msg.hide()
        lay.addWidget(self.st_msg)
        self._station_state()
        return c

    def _station_state(self):
        try:
            h = self.station.hint()
        except Exception:                                   # noqa: BLE001
            h = ""
        self.st_state.setText(f"Сейчас задан ключ …{h} (камера и модуль связи)" if h else
                              "Ключ станции не задан — без него разделы не получают данные с сайта")

    def _save_station(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            text, ok = self.station.check_and_save(self.st_key.text()), True
        except Exception as e:                              # noqa: BLE001 — показываем любую ошибку
            text, ok = str(e), False
        finally:
            QApplication.restoreOverrideCursor()
        color = C['green'] if ok else C['red']
        self.st_msg.setText(("✔  " if ok else "✘  ") + text[:1].upper() + text[1:])
        self.st_msg.setStyleSheet(f"color: {color}; border: 1px solid {color}; border-radius: 9px; padding: 8px 10px;")
        self.st_msg.show()
        if ok:
            self.st_key.clear()
            self._station_state()

    def _reason_text(self, reason):
        if reason:
            return reason[:1].upper() + reason[1:]
        try:
            return "Сейчас: " + current().describe()
        except LicenseError as e:
            return str(e)[:1].upper() + str(e)[1:]

    def _copy_code(self):
        QGuiApplication.clipboard().setText(self.code.text())
        self.btn_copy.setText("✔ Скопировано")
        QTimer.singleShot(1500, lambda: self.btn_copy.setText("Копировать код ПК"))

    def _key_changed(self):
        n = sum(ch.isalnum() for ch in self.key.toPlainText())
        self.counter.setText(f"{n} / 135 знаков" if n else "")
        self.counter.setStyleSheet(f"color: {C['green'] if n == 135 else C['muted']};")
        self.btn_ok.setEnabled(n > 0)
        self.msg.hide()

    def _error(self, text):
        self.msg.setText("✘  " + text[:1].upper() + text[1:])
        self.msg.setStyleSheet(f"color: {C['red']}; background: rgba(239,68,68,.10); border: 1px solid "
                               f"rgba(239,68,68,.45); border-radius: 9px; padding: 8px 10px;")
        self.msg.show()

    # ---------- экран 2: ключ принят ----------
    def _build_done(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(14)
        mark = _label("✔", "check")
        v.addWidget(mark, 0, Qt.AlignHCenter)
        v.addWidget(_label("Лицензия активирована", "big"), 0, Qt.AlignHCenter)
        self.done_sub = _label("", "muted")
        v.addWidget(self.done_sub, 0, Qt.AlignHCenter)
        c, lay = _card()
        lay.addWidget(_label("РАЗРЕШЕНО НА ЭТОМ КОМПЬЮТЕРЕ", "caption"))
        self.chips = QHBoxLayout()
        self.chips.setSpacing(8)
        lay.addLayout(self.chips)
        self.done_info = _label("", wrap=True)
        lay.addWidget(self.done_info)
        v.addWidget(c)
        v.addStretch(1)
        bb = QHBoxLayout()
        bb.addStretch(1)
        go = QPushButton("Продолжить")
        go.setObjectName("primary")
        go.clicked.connect(self.accept)
        bb.addWidget(go)
        v.addLayout(bb)
        self.btn_go = go
        return w

    def _show_done(self, lic):
        for m in MODULES:
            on = m in lic.modules
            chip = _label(f"{ICONS.get(m, '')}  {module_title(m)}", "chip" if on else "chipOff")
            if on:
                chip.setStyleSheet(f"color: {C['green']};")
            self.chips.addWidget(chip)
        self.chips.addStretch(1)
        left = lic.days_left()
        self.done_sub.setText(f"Компьютер {lic.machine}")
        self.done_info.setText(f"Действует до <b>{lic.until:%d.%m.%Y}</b> — осталось {left} дн.")
        self.pages.setCurrentIndex(1)
        self.btn_go.setFocus()

    def activate(self):
        key = self.key.toPlainText().strip()
        if not key:
            self._error("вставьте ключ")
            return
        try:
            lic = install_key(key)
            self.lic = check(self.module) if self.module else lic
        except LicenseError as e:
            self._error(str(e))
            return
        except OSError as e:
            self._error(f"ключ верный, но не сохранился: {e}")
            return
        self._show_done(self.lic)


def ensure_license(parent, module):
    """License, если раздел разрешён (при необходимости — через окно ввода ключа), иначе None."""
    try:
        return check(module)
    except LicenseError as e:
        reason = str(e)
    d = LicenseDialog(module, reason, parent)
    d.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    return d.lic if d.exec() == QDialog.Accepted else None
