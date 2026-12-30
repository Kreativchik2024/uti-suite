"""Главное окно Камеры и запуск приложения."""

import os
import random
import sys
import threading
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from .. import version_string
from ..settings import Settings, app_dir
from .common import available_geometry, dark_titlebar, label, taskbar, theme
from .site_threads import shared_login
from .window_files import FilesMixin
from .window_layout import LayoutMixin
from .window_run import RunMixin
from .window_site import SiteMixin
from .window_tools import ToolsMixin
from .window_view import ViewMixin
from .workers import Bridge


# ------------------------------------------------------------------ окно
class MainWindow(LayoutMixin, SiteMixin, FilesMixin, ToolsMixin, RunMixin, ViewMixin, QWidget):
    def __init__(self, settings=None):
        super().__init__()
        self.s = settings or Settings.load()      # из считывателя — общие настройки
        from .. import profile as cam_profile
        self._profile = cam_profile
        cam_profile.apply(self.s)                 # профиль камер с сайта — последняя копия (работает и без связи)
        self.reader = None
        self.setWindowTitle(f"{label('camera', 'Камера')} {version_string()}")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)   # без белого заголовка Windows
        self.setObjectName("main")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        # под экран: на небольшом (ноутбук 1366×768, 1280×720, 1024×600) — сразу развёрнуто
        scr = available_geometry()
        self.small_screen = scr.width() < 1240 or scr.height() < 800
        self.resize(min(1180, scr.width() - 40), min(760, scr.height() - 40))
        self._compact = None
        self.setMinimumSize(720, 480)
        self.stop = threading.Event()
        self.worker = None
        self.session_t0 = None
        self.device_t0 = None
        self.durations, self.ok_count, self.err_count = [], 0, 0
        self.bridge = Bridge()
        self._build()
        self._wire()
        self.timer = QTimer(self, interval=1000, timeout=self._tick)
        self.timer.start()
        self.ping_timer = QTimer(self, interval=2000, timeout=self._ping)
        self.ping_timer.start()
        self.pinger = None
        self._flashed_sn = ""
        self._flashed_misses = 0
        self._next_serial_probe = 0.0
        self.cur_ip = ""  # адрес, на котором камера была последний раз
        self.review_dlg = None
        self._ping()
        # Смещение сохраняется и при периодическом обмене после массового запуска ПК.
        self.syncer = None
        self.sync_failed = False
        self.sync_timer = QTimer(self, interval=max(60, int(self.s.sync_interval or 600)) * 1000,
                                 timeout=self.start_sync)
        self.first_sync = QTimer(self, singleShot=True, timeout=self._first_sync)
        self.first_sync.start(random.randint(5000, 45000))
        # профиль камер с сайта (прошивки, конфигурация, параметры): при запуске и раз в 10 минут
        self.profiler = None
        self.profile_failed = False
        self.profile_pending = None              # пришёл во время прошивки — применить после неё
        self.profile_timer = QTimer(self, interval=600_000, timeout=self.start_profile)
        self.profile_timer.start()
        QTimer.singleShot(2000, self, self.start_profile)
        if self._profile.describe(self.s):
            QTimer.singleShot(500, self, lambda: self._log(self._profile.describe(self.s), "event"))
        # сайт учёта: оператор (ФИО + ПИН в памяти), очередь отправки — раз в минуту
        self.operator = None
        self.site_pins = {}
        self.site_thread = None
        if shared_login():                   # общий вход из стартового окна — сразу и при смене
            shared_login()[1].subscribe(self._shared_changed)
            QTimer.singleShot(0, self, self._shared_changed)
        self.lookups = []                    # проверки «камера уже на сайте?» в фоне
        self.cam_signs = {}                  # признаки «уже прошита», прочитанные с камеры, — до ответа сайта
        self.site_timer = QTimer(self, interval=60_000, timeout=self.flush_site)
        self.site_timer.start()
        self._show_operator()
        # справочник кодов неисправностей (для окна брака) — заранее, в фоне
        self.flash_codes = []
        self._refresh_codes()
        self._archive_stop = threading.Event()
        self._archive_thread = None
        self._archive_after = 0.0
        self._archive_timer = QTimer(self, interval=60_000, timeout=self._archive_idle)
        if self.s.archive_days:
            self._archive_timer.start()

    def _first_sync(self):
        self.sync_timer.start()
        self.start_sync()

    def _archive_idle(self):
        if (not self.s.archive_days or time.monotonic() < self._archive_after
                or self.viewing or (self.worker and self.worker.isRunning())
                or (self._archive_thread and self._archive_thread.is_alive())):
            return
        from ..journals import archive_old
        root, days = self.s.logs_dir(), self.s.archive_days
        self._archive_stop.clear()

        def run():
            try:
                count, saved, errors = archive_old(root, days, self._archive_stop)
                if not self._archive_stop.is_set():
                    self._archive_after = time.monotonic() + 86400
                if count or errors:
                    self.bridge.log(f"Журналы: архивов {count}, сэкономлено {saved / 1024:.0f} КБ, ошибок {errors}",
                                    "warn" if errors else "ok")
            except OSError as exc:
                self.bridge.log(f"Не удалось архивировать журналы: {exc}", "warn")

        self._archive_thread = threading.Thread(target=run, daemon=True)
        self._archive_thread.start()

    # ---------- окно без рамки ----------
    GRIP = 6

    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            box = QMessageBox(QMessageBox.Question, "Выход", "Идёт прошивка. Остановить и выйти?\n"
                              "Текущая запись прошивки будет доведена до конца.",
                              QMessageBox.Yes | QMessageBox.No, self)
            dark_titlebar(box)
            if box.exec() != QMessageBox.Yes:
                e.ignore()
                return
            self.stop.set()
            self.worker.wait(120000)
        self._archive_stop.set()
        taskbar.clear(self)
        self._save()
        e.accept()


def show_main(w):
    """Показать окно флешера (из запуска программы или из считывателя)."""
    if w.isVisible():
        if w.isMinimized():
            w.showNormal()
    elif w.small_screen:                                 # ноутбук / маленький монитор — сразу на весь экран
        w.showMaximized()
        w.btn_max.setText("❐")
    else:
        w.show()
    w.raise_()
    w.activateWindow()


def make_app():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CameraFlasher")
        except Exception:
            pass
    app = QApplication.instance() or QApplication(sys.argv)
    theme.apply(app)                              # общая тема (uti/theme.py)
    icon = os.path.join(getattr(sys, "_MEIPASS", app_dir()), "assets", "icon.ico")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    return app


def run(reader=None):
    """Одна программа: флешер и считыватель — окна одного exe, переход кнопками в шапке.
    reader=None — какое окно открыть первым, по настройке «start_mode» (меняется в настройках считывателя)."""
    app = make_app()
    s = Settings.load()
    if reader is None:
        reader = s.start_mode == "reader"
    if reader:
        from ..reader import ReaderWindow
        from .common import fit_on_screen
        w = ReaderWindow(s)
        dark_titlebar(w)
        fit_on_screen(w, None, 1060, 780)
        w.show()
        fit_on_screen(w, None, 1060, 780)
    else:
        w = MainWindow(s)
        show_main(w)
    return app.exec()
