"""Автономная проверка комплектации Beta. Не открывает стенд и устройства."""
import importlib
import importlib.util
import os
import sys
import tempfile
from pathlib import Path


def check_tabs(app, folder):
    """Создать все четыре раздела с временными профилями и отключёнными фоновыми службами."""
    import threading
    from contextlib import ExitStack
    from unittest.mock import patch
    from PySide6.QtCore import Qt
    from uti import counters, shell, updater
    from flasher.gui import MainWindow as Camera
    from manet.gui import MainWindow as Manet
    from routerflash.gui import MainWindow as Router
    from minipc.core import Engine

    with ExitStack() as stack:
        for cls, methods in ((Camera, ("_ping", "_refresh_codes", "start_sync", "start_profile", "_shared_changed")),
                             (Manet, ("_show_license", "_ping", "_shared_changed")),
                             (Router, ("flush_site",)), (Engine, ("_check_ip_status",)),
                             (threading.Thread, ("start",)), (updater, ("UpdateController",))):
            for name in methods:
                stack.enter_context(patch.object(cls, name))
        stack.enter_context(patch.object(counters, "_dirs", return_value=[folder]))
        stack.enter_context(patch.object(counters, "local_only", True))
        stack.enter_context(patch.object(shell, "load_shell", return_value={}))
        stack.enter_context(patch.object(shell, "save_shell"))
        window = shell.StartWindow()
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.resize(1280, 720)
        window.show()
        for key in counters.SECTION_TITLES:
            section = getattr(window, "_open_" + key)()
            window.modules[key] = section
            window.workspace.attach(key, section)
            app.processEvents()
            if section.window() is not window or not section.isVisible():
                raise RuntimeError(key)
        if window.workspace.count() != 5 or not window.workspace.close_all():
            raise RuntimeError("tabs")
        window.hide()
        window.deleteLater()


def check():
    def offline(event, args):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
            raise OSError("Offline check")

    sys.addaudithook(offline)
    root = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    phase = "init"
    try:
        with tempfile.TemporaryDirectory(dir=root) as folder:
            for variable in ("LOCALAPPDATA", "UTI_LICENSE_HOME", "CAMERA_FLASHER_HOME",
                             "MANET_FLASHER_HOME", "MINIPC_FLASHER_HOME", "ROUTER_FLASHER_HOME"):
                os.environ[variable] = folder
            from uti.paths import setup
            setup()
            from PySide6.QtCore import QEvent, Qt
            from PySide6.QtWidgets import QApplication, QWidget
            from uti import counters, history, theme
            from uti.dashboard import Dashboard
            from appearance import THEMES, register_station_themes

            app = QApplication.instance() or QApplication([])
            phase = "sections"
            for module in ("flasher.gui", "manet.gui", "minipc.gui", "routerflash.gui"):
                phase = module
                if not issubclass(importlib.import_module(module).MainWindow, QWidget):
                    raise TypeError(module)
            phase = "minipc-zstd"
            import zstandard
            from minipc import prepared
            sample = b"UTI offline check"
            encoded = zstandard.ZstdCompressor(write_checksum=True).compress(sample)
            if not callable(prepared.build) or zstandard.ZstdDecompressor().decompress(encoded) != sample:
                raise RuntimeError("codec")
            phase = "minipc-golden"
            from dissect.extfs import ExtFS
            from dissect.fat import FATFS
            from dissect.util.stream import RangeStream
            from minipc.integrity import reference
            if not all((ExtFS, FATFS, RangeStream, reference())):
                raise RuntimeError("Golden")
            phase = "assets"
            if getattr(sys, "frozen", False):
                from uti.paths import asset
                for resource in ("models/mobilenetv2-12.onnx", "certs/uti_root_ca.pem", "massping.ico"):
                    if not Path(asset(resource)).is_file():
                        raise RuntimeError(resource)
                for forbidden in ("flasher._sync_secret", "utilic.issue"):
                    if importlib.util.find_spec(forbidden) is not None:
                        raise RuntimeError(forbidden)
            phase = "dashboard"
            register_station_themes()
            view = Dashboard()
            view.setAttribute(Qt.WA_DontShowOnScreen)
            view.resize(1050, 460)
            view.show()
            events = []
            view.requested.connect(events.append)
            for key, btn in view.buttons.items():
                view.set_access(key, False)
                btn.click()
            if events != list(counters.SECTION_TITLES):
                raise RuntimeError("routing")
            phase = "sqlite"
            db = Path(folder) / "check.sqlite3"
            if not history.record(db, "camera_check", "ok") or history.health(db)[0] != "ok":
                raise RuntimeError("sqlite")
            if len(THEMES) != 21:
                raise RuntimeError("theme count")
            for key in THEMES:
                phase = key
                theme.set_mode(key)
                view.setStyleSheet(theme.QSS)
                app.processEvents()
                if view.grab().isNull():
                    raise RuntimeError("render")
            view.close()
            view.deleteLater()
            phase = "workspace"
            theme.set_mode("classic")
            try:
                check_tabs(app, folder)
            finally:
                # В самопроверке нет app.exec(): Qt не обработает deleteLater() до выхода Python.
                app.sendPostedEvents(None, QEvent.DeferredDelete)
        return 0
    except Exception as exc:
        (root / "beta-check-error.txt").write_text(f"{phase}: {type(exc).__name__}", encoding="utf-8")
        return 1
