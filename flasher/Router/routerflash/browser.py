"""Окно «Роутер в браузере»: живая картинка веб-интерфейса роутера и ошибки страницы (сам браузер — webview.py)."""

import os
from datetime import datetime

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from uti import theme
from . import core, webview

set_tone = getattr(theme, "set_tone", lambda *a, **k: None)


def shots_dir():
    return os.path.join(core.data_dir(), "browser")


class _Bus(QObject):
    frame = Signal(bytes)
    error = Signal(str)
    state = Signal(str, str)


class BrowserWindow(QWidget):
    closed = Signal()

    def __init__(self, s, viewer=webview.Viewer):
        super().__init__(None, Qt.Window)
        self.setWindowTitle("Роутер в браузере")
        self.setObjectName("main")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.resize(900, 720)
        self.setMinimumSize(480, 400)
        self.pix, self._place = None, None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        top = QHBoxLayout()
        self.state = QLabel("Запуск браузера…")
        self.state.setObjectName("rowTitle")
        self.state.setWordWrap(True)
        top.addWidget(self.state, 1)
        for text, tip, fn in (("Обновить", "Открыть страницу роутера заново", lambda: self.viewer.reload()),
                              ("Сохранить снимок", "Последние кадры и ошибки страницы — в папку", self._save),
                              ("Папка снимков", "Снимки при ошибках настройки сохраняются сами", self._open)):
            b = QPushButton(text)
            b.setObjectName("small")
            b.setToolTip(tip)
            b.clicked.connect(fn)
            top.addWidget(b)
        lay.addLayout(top)
        self.view = QLabel("Здесь появится веб-интерфейс роутера")
        self.view.setObjectName("muted")
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)      # картинка не раздвигает окно
        lay.addWidget(self.view, 1)
        self.cap = QLabel("Ошибки страницы: нет")
        self.cap.setObjectName("rowTitle")
        self.cap.hide()
        lay.addWidget(self.cap)
        self.list = QListWidget()
        self.list.setMaximumHeight(130)
        self.list.setWordWrap(True)
        lay.addWidget(self.list)
        self.bus = _Bus()
        self.bus.frame.connect(self._frame)
        self.bus.error.connect(self._error)
        self.bus.state.connect(self._state)
        self.viewer = viewer([s.flash_ip, s.done_ip], self.bus.frame.emit, self.bus.error.emit, self.bus.state.emit)
        self.viewer.start()

    # ---- из главного окна ----
    def show_router(self, ip, passwords=()):
        self.viewer.show(ip, passwords)

    def new_device(self):
        self.viewer.new_device()
        self.list.clear()
        self.cap.setText("Ошибки страницы: нет")
        self.cap.hide()
        set_tone(self.cap, "")

    def save_shots(self, name, text):
        """Снимки последнего роутера на диск. Папка или None (кадров нет, диск закрыт)."""
        try:
            return self.viewer.save(shots_dir(), name, text)
        except OSError:
            return None

    # ---- события ----
    def _frame(self, jpg):
        p = QPixmap()
        if p.loadFromData(jpg, "JPG"):
            self.pix = p
            self._fit()

    def _fit(self):
        if self.pix is not None:
            k = self.devicePixelRatioF()
            p = self.pix.scaled(self.view.size() * k, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            p.setDevicePixelRatio(k)
            self.view.setPixmap(p)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._fit()

    def _error(self, text):
        self.list.addItem(f"{datetime.now():%H:%M:%S}  {text}")
        self.list.scrollToBottom()
        self.cap.setText(f"Ошибки страницы: {self.list.count()}")
        self.cap.show()
        set_tone(self.cap, "err")

    def _state(self, text, tone):
        if text != self.state.text():
            self.state.setText(text)
            set_tone(self.state, tone)

    def _save(self):
        d = self.save_shots("snimok", "Сохранено вручную")
        self._state(f"Сохранено: {d}" if d else "Сохранять пока нечего", "ok" if d else "warn")

    @staticmethod
    def _open():
        os.makedirs(shots_dir(), exist_ok=True)
        os.startfile(shots_dir())                           # noqa: S606 — своя папка

    def closeEvent(self, ev):
        self.viewer.stop()
        self.closed.emit()
        ev.accept()
