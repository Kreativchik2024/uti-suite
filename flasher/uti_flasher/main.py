"""УТИ Флешер Beta: прямой запуск стенда. --check-beta проверяет сборку без сети."""

import os
import sys


def request_admin():
    """Старые версии запускают обновление через CreateProcess без поддержки UAC."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    import ctypes
    from ctypes import wintypes

    shell = ctypes.windll.shell32
    if shell.IsUserAnAdmin():
        return
    launch = shell.ShellExecuteW
    launch.argtypes = (wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR,
                       wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_int)
    launch.restype = ctypes.c_ssize_t
    result = launch(None, "runas", sys.executable, "--admin-requested",
                    os.path.dirname(sys.executable), 1) if "--admin-requested" not in sys.argv else 0
    if result > 32:
        raise SystemExit(0)
    if result != 5:
        ctypes.windll.user32.MessageBoxW(None, f"Не удалось получить права администратора (код {result}).",
                                         "УТИ Флешер", 0x10)
    raise SystemExit(1)


def selftest():
    def offline(event, args):
        if event in ("socket.connect", "socket.sendto", "socket.getaddrinfo"):
            raise OSError("Самопроверка выполняется без сети")
    sys.addaudithook(offline)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from uti.paths import setup
    setup()
    lines, ok = [], True

    def check(name, fn):
        nonlocal ok
        try:
            lines.append(f"OK    {name}: {fn()}")
        except Exception as e:                    # noqa: BLE001
            ok = False
            lines.append(f"FAIL  {name}: {e!r}")

    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)

    def lic():
        from utilic import LicenseError, current, machine_code
        try:
            return f"{current().describe()} · ПК {machine_code()}"
        except LicenseError as e:
            return f"нет ({e}) · ПК {machine_code()}"

    def window(mod):
        def f():
            m = __import__(mod, fromlist=["MainWindow"])
            w = m.MainWindow() if mod != "flasher.gui" else m.MainWindow(
                __import__("flasher.settings", fromlist=["Settings"]).Settings.load())
            name = type(w).__module__
            if hasattr(w, "eng"):
                w.eng.shutdown()
            w.deleteLater()
            return name
        return f

    check("лицензия", lic)
    from uti.cleanup import check_subprocess
    check("отдельный процесс очистки", check_subprocess)
    from uti import updater
    updater.UpdateController.check_async = lambda self: None
    updater.UpdateController.share_async = lambda self: None
    check("стартовое окно", lambda: type(__import__("uti.shell", fromlist=["StartWindow"]).StartWindow()).__name__)
    check("масс-пингер", lambda: "MassPing " + __import__("MassPing").APP_VERSION)
    check("Модуль связи", window("manet.gui"))
    check("Мини-ПК", window("minipc.gui"))
    check("Версия Мини-ПК", lambda: __import__("minipc").__version__)
    check("LAN мини-ПК", lambda: __import__("minipc.lan", fromlist=["install"]).install.__name__)
    def codec():
        import zstandard
        from minipc import prepared
        data = zstandard.ZstdCompressor(write_checksum=True).compress(b"UTI")
        if zstandard.ZstdDecompressor().decompress(data) != b"UTI":
            raise RuntimeError("Ошибка проверки Zstd")
        return prepared.build.__name__
    check("Подготовка IMG и Zstd", codec)
    def golden_files():
        # Проверяем, что в сборку попали все три зависимости чтения образов.
        from dissect.extfs import ExtFS  # noqa: F401
        from dissect.fat import FATFS  # noqa: F401
        from dissect.util.stream import RangeStream  # noqa: F401
        from minipc.integrity import reference
        return f"SHA-256: {len(reference())}"
    check("Эталон файлов Golden", golden_files)
    if os.path.isfile(os.path.join(os.path.dirname(sys.executable), "O1", "Golden.o1")):
        def verify_portable():
            from pathlib import Path
            from minipc import lan, prepared
            root = Path(sys.executable).parent / "O1"
            plan = prepared.load(root / "Golden.o1", root, lambda: None)
            public = b"ssh-ed25519 " + lan.session_key().get_base64().encode()
            for golden in (False, True):
                lan.bundle(root / "kit", public, plan, golden=golden)
            return f"Golden: {len(plan.parts)}"
        check("Переносной комплект", verify_portable)
    check("Защита настроек Windows", lambda: __import__("win32crypt").__name__)
    check("Доступ к обучению", lambda: "локально" if not _has("flasher._sync_secret") else (_ for _ in ()).throw(
        RuntimeError("В сборке обнаружена учётная запись обучения")))
    check("Камера", window("flasher.gui"))
    check("утечка выдачи ключей", lambda: "нет" if not _has("utilic.issue") else (_ for _ in ()).throw(
        RuntimeError("utilic.issue в сборке")))
    app.processEvents()
    from uti import __version__
    from utilic.core import state_dir
    lines.append(f"Папка данных лицензии: {state_dir()}")
    text = f"УТИ Флешер {__version__}\n" + "\n".join(lines) + "\n" + ("ВСЁ В ПОРЯДКЕ" if ok else "ЕСТЬ ОШИБКИ") + "\n"
    for d in [state_dir(), os.path.dirname(sys.executable), os.environ.get("TEMP", ".")]:
        try:                                       # куда получится (антивирус может закрыть часть папок)
            with open(os.path.join(d, "selftest.txt"), "w", encoding="utf-8") as f:
                f.write(text)
            break
        except OSError:
            continue
    from uti.shell import hard_exit
    hard_exit(0 if ok else 1)                     # потоки разделов (нейросеть, пинг, обучение) не ждём


def _has(mod):
    import importlib.util
    return getattr(sys, "frozen", False) and importlib.util.find_spec(mod) is not None


def station():
    from uti.paths import setup
    setup()
    if sys.argv[1:2] == ["--massping"]:
        import MassPing
        if len(sys.argv) == 3 and sys.argv[2].isdigit():
            MassPing.main(int(sys.argv[2]))
        return 0
    request_admin()
    if sys.argv[1:] == ["--admin-requested"]:
        sys.argv.pop()
    from uti import RELEASE
    if RELEASE:
        from uti.cleanup import inherit_data
        try:
            inherit_data()
        except OSError:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "Не удалось перенести данные. Закройте старый флешер "
                                             "и повторите запуск. Старые копии сохранены.", "УТИ Флешер", 0x10)
            return 1
    from uti.paths import select_settings
    select_settings()
    from uti import counters, errorreport
    counters.local_only = not RELEASE
    errorreport.install()
    from uti.shell import run
    return run()


def launch():
    from uti import RELEASE
    if sys.argv[1:] == ["--check-release"]:
        if not RELEASE:
            return 2
        from uti.cleanup import _known_binary
        if not _known_binary(sys.executable):
            return 3
        from beta_check import check
        return check()
    if RELEASE and sys.argv[1:] == ["--cleanup-selftest"]:
        from uti.cleanup import isolated_check
        return isolated_check()
    if RELEASE and sys.argv[1:] == ["--cleanup-copies"]:
        from uti.cleanup import run_cleanup
        return run_cleanup()
    if sys.argv[1:] in (["--check-beta"], ["--selftest"]):
        from beta_check import check
        return check()
    if sys.argv[1:] in ([], ["--admin-requested"]) or sys.argv[1:2] == ["--massping"]:
        return station()
    return 2


if __name__ == "__main__":
    sys.exit(launch())
