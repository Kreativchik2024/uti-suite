# -*- mode: python ; coding: utf-8 -*-
# УТИ Флешер — один exe: Камера (camera/flasher), Модуль связи (MANET/manet), Мини-ПК (minipc/minipc),
# лицензии (licensing/utilic). Сборка: powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1
import os
import importlib.util
import sys

release = "--release" in sys.argv
app_name = "UTIFlasher" if release else "UTI-Station-Beta"

HOME = os.path.dirname(os.path.abspath(SPECPATH))
for required in ("zstandard", "zstandard.backend_c", "dissect.extfs", "dissect.fat", "dissect.util.stream"):
    if importlib.util.find_spec(required) is None:
        raise SystemExit(f"Нет зависимости Mini-PC: {required}. Проверьте PYTHONPATH.")
CAM, MANET, MINI, LIC, ROUTER = (os.path.join(HOME, p) for p in ("camera", "MANET", "minipc", "licensing", "router"))
MPING = os.path.join(HOME, "MassPing v2")      # масс-пингер: отдельное окно (tkinter)

a = Analysis(
    ["main.py"],
    runtime_hooks=["release_hook.py"] if release else [],
    pathex=[CAM, MANET, MINI, LIC, ROUTER, MPING],
    binaries=[],
    datas=[
        ("assets/icon.ico", "assets"),
        (os.path.join(MINI, "minipc", "golden.json.gz"), "minipc"),
        (os.path.join(MPING, "assets", "massping.ico"), "assets"),
        *[(os.path.join("assets", "fonts", f), "assets/fonts")
          for f in os.listdir(os.path.join(os.path.abspath(SPECPATH), "assets", "fonts")) if f.endswith((".ttf", ".txt"))],   # шрифты интерфейса (OFL)
        *[(os.path.join("assets", "icons", f), "assets/icons")
          for f in os.listdir(os.path.join(os.path.abspath(SPECPATH), "assets", "icons")) if f.endswith(".svg")],            # иконки разделов и тем
        *[(os.path.join("assets", "skins", d, f), f"assets/skins/{d}")
          for d in os.listdir(os.path.join(os.path.abspath(SPECPATH), "assets", "skins"))
          for f in os.listdir(os.path.join(os.path.abspath(SPECPATH), "assets", "skins", d)) if f.endswith((".jpg", ".png"))],                       # фоны тем
        (os.path.join(CAM, "assets", "models", "mobilenetv2-12.onnx"), "assets/models"),   # нейросеть тепловизора
        (os.path.join(CAM, "assets", "certs", "uti_root_ca.pem"), "assets/certs"),         # сертификат сайта учёта
    ],
    hiddenimports=["serial.tools.list_ports", "paramiko", "pyte", "win32crypt", "minipc.lan",
                   "minipc.prepared", "zstandard", "zstandard.backend_c",
                   "flasher.gui", "flasher.reader", "flasher.settings", "flasher.profile",
                   *[f"uti.skins.{f[:-3]}" for f in os.listdir(os.path.join(os.path.abspath(SPECPATH), "uti", "skins")) if f.endswith(".py") and f != "__init__.py"],   # темы грузятся по имени
                   "uti.net", "uti.diag", "uti.hourchart", "uti.cleanup", "uti.shortcuts", "manet.gui", "manet.netscan", "manet.verdict", "manet.gui.batch", "manet.label", "manet.usbprint", "manet.licstore", "manet.profile", "manet.site",
                   "minipc.gui", "minipc.core", "routerflash.gui", "routerflash.core", "routerflash.site", "utilic.qt", "MassPing"],
    # utilic.issue — выдача ключей (нужен секретный ключ) — во флешер НЕ включается
    excludes=["preview", "demo_sections", "flasher._sync_secret", "utilic.issue", "uti.pinger", "keygen", "matplotlib", "selenium", "webdriver_manager", "pytest",
              "IPython", "OpenSSL", "scipy", "pandas", "flet",
              "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtSql",
              "PySide6.QtTest", "PySide6.QtWebEngineCore", "PySide6.QtMultimedia", "PySide6.Qt3DCore"],
    noarchive=False,
)
DROP = ("opencv_videoio_ffmpeg", "opengl32sw.dll", "_avif", "Qt6Pdf", "Qt6Network", "Qt6Qml", "Qt6Quick")
a.binaries = [b for b in a.binaries if not any(x in b[0] for x in DROP)]
a.datas = [d for d in a.datas if "translations" not in d[0]]
# русский перевод стандартных кнопок Qt (Да/Нет/Отмена, меню полей): из всех переводов — только qtbase_ru.qm,
# туда же, где его ищет QLibraryInfo в сборке (uti/theme.install_translator)
import PySide6 as _pyside6
_QM = os.path.join(os.path.dirname(_pyside6.__file__), "translations", "qtbase_ru.qm")
if os.path.isfile(_QM):
    a.datas += [(os.path.join("PySide6", "translations", "qtbase_ru.qm"), _QM, "DATA")]
assert not any("private_key" in d[0] or "keygen_private" in d[0] for d in a.datas), "секретный ключ попал в сборку"
assert not any("sync_secret" in d[0] for d in a.pure), "встроенный доступ к обучению запрещён"
assert not any(d[0].lower().endswith((".key", ".known_hosts", ".img", ".part", "secret.json",
                                     "settings.json", "license.online", "online.json", ".env"))
               for d in a.datas), "локальные файлы станции попали в сборку"
assert not any(d[0].lower().endswith(".csv") or d[1].lower().endswith(".csv") for d in a.datas), \
    "журнал выдачи (*.csv) попал в сборку"
assert not any("keygen_private" in d[0] or "keygen_private" in d[1] for d in a.datas), "папка ключей попала в сборку"

# Свойства exe (Проводник → Свойства → Подробно): версия — из uti/__init__.py, чтобы не расходилась
import re as _re
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)


def _app_version():
    with open(os.path.join(os.path.abspath(SPECPATH), "uti", "__init__.py"), encoding="utf-8-sig") as f:
        m = _re.search(r'^__version__\s*=\s*"([^"]+)"', f.read(), _re.M)
    return m.group(1) if m else "0.0.0"


def version_info(ver):
    """VSVersionInfo для EXE(version=...): 0.7.3 → 0,7,3,0; строки — по-русски (кодовая страница 1200, Unicode)."""
    nums = (([int(x) for x in _re.findall(r"\d+", ver)] + [0, 0, 0, 0])[:4])
    text = ".".join(str(n) for n in nums)
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=tuple(nums), prodvers=tuple(nums), mask=0x3F, flags=0x0, OS=0x40004,
                          fileType=0x1, subtype=0x0, date=(0, 0)),
        kids=[StringFileInfo([StringTable("041904B0", [
                  StringStruct("CompanyName", "УТИ"),
                  StringStruct("FileDescription", "УТИ Флешер" if release else "УТИ Флешер 2.0 Beta · стенд"),
                  StringStruct("FileVersion", text),
                  StringStruct("InternalName", app_name),
                  StringStruct("LegalCopyright", "© УТИ"),
                  StringStruct("OriginalFilename", app_name + ".exe"),
                  StringStruct("ProductName", "УТИ Флешер"),
                  StringStruct("ProductVersion", text)])]),
              VarFileInfo([VarStruct("Translation", [0x0419, 1200])])])


pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=app_name, icon="assets/icon.ico",
          console=False, upx=False, version=version_info(_app_version()))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=app_name)
