"""Главное окно MANET и запуск приложения."""

import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from ..line import load_settings
from .common import label, taskbar, theme
from .window_check import CheckMixin
from .window_label import LabelMixin
from .window_layout import LayoutMixin
from .window_license import LicenseMixin
from .window_run import RunMixin
from .window_settings import SettingsMixin
from .window_site import SiteMixin
from .workers import Bridge, _shared_login


class MainWindow(LayoutMixin, SettingsMixin, RunMixin, CheckMixin, LicenseMixin, SiteMixin, LabelMixin, QWidget):
    def __init__(self):
        super().__init__()
        self.t, self.gui = load_settings()
        self.bridge = Bridge()
        self.worker = None
        self.stop = None
        self.t_start = None
        self.t_module = None
        self.ok_count = self.err_count = 0
        self.durations = []                       # время прошитых модулей — для «Среднее время»
        self.cur_ip = None
        self.last_sn = ""
        self._label_worker = None
        self.setWindowTitle(f"{label('manet', 'Модуль связи')} {theme.APP_VERSION}")
        self._build()
        self._wire()
        self.refresh_next()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        self.ping_timer = QTimer(self)
        self.ping_timer.timeout.connect(self._ping)
        self.ping_timer.start(2500)
        self._pinger = None
        self.pins = {}                            # {ФИО: ПИН} вошедших — только в памяти
        self.operator = ""
        if _shared_login():                       # общий вход из стартового окна «УТИ Флешер»
            _shared_login()[1].subscribe(self._shared_changed)
            QTimer.singleShot(0, self, self._shared_changed)
        self._site_threads = []
        self.site_timer = QTimer(self)
        self.site_timer.timeout.connect(lambda: self.flush_site(quiet=True))
        self.site_timer.start(60000)
        self.refresh_site_info()
        self._show_license()
        self.refresh_summary()
        self._refresh_ready()

    # ---- профиль прошивки с сайта ----
    PROFILE_WIDGETS = ("prefix", "factory", "blocked", "topo_wait", "topo_reboots", "topo_first", "power_hold", "ms_row")

    # ---- журнал / таймеры ----
    # строки журнала, которые выделяются заголовком (жирно, с отступом сверху): (начало строки, уровень)
    LOG_HEADINGS = (("▶ ", "event"),          # этап
                    ("═══ ", "warn"),         # новый модуль
                    ("[OK] node", "ok"),      # модуль прошит
                    ("[ошибка] node", "error"))   # модуль с ошибкой

    STATE_LOOK = {   # тон чипа (общий QSS QLabel#chip[tone]), значок
        "ready": ("busy", "●  "),
        "detected": ("ok", "●  "),
        "busy": ("warn", "●  "),
        "done": ("ok", ""),
        "unplug": ("warn", "●  "),
        "error": ("err", ""),
        "present": ("ok", "●  "),
        "idle": ("", "○  "),
    }

    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            if QMessageBox.question(self, "Выход", "Идёт прошивка. Остановить и выйти?") != QMessageBox.Yes:
                e.ignore()
                return
            self.stop.set()                        # выход уже подтверждён — без второго вопроса
            self.bridge.answer("stop")
            self.worker.wait(15000)
        taskbar.clear(self)
        self.collect()
        e.accept()


def run():
    app = QApplication.instance() or QApplication(sys.argv)
    theme.apply(app)                              # общая тема (uti/theme.py)
    from ..lic import MODULE
    from utilic.qt import ensure_license
    if not ensure_license(None, MODULE):          # без ключа на этот компьютер программа не открывается
        return 1
    w = MainWindow()
    scr = app.primaryScreen().availableGeometry()  # окно в пределах экрана (ноутбук 1280×672)
    w.resize(min(1280, scr.width() - 24), min(820, scr.height() - 16))
    w.show()
    return app.exec()
