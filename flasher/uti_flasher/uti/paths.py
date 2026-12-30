"""Где лежат разделы. Из исходников — соседние папки проектов; в сборке — всё внутри exe."""

import os
import sys
from pathlib import Path

HOME = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # C:/example\home
PROJECTS = {"camera": os.path.join(HOME, "camera"), "manet": os.path.join(HOME, "MANET"),
            "minipc": os.path.join(HOME, "minipc"), "router": os.path.join(HOME, "router"),
            "licensing": os.path.join(HOME, "licensing"),
            "massping": os.path.join(HOME, "MassPing v2")}


def select_settings():
    """Keep the saved module profiles when UAC opens additional writable directories."""
    if not getattr(sys, "frozen", False):
        return
    app = Path(sys.executable).parent
    data = app / "data"
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    docs = Path.home() / "Documents"
    for key, name, folder, files in (
        ("CAMERA_FLASHER_HOME", "CameraFlasher", data, ("settings.json",)),
        ("MANET_FLASHER_HOME", "ManetFlasher", data, ("manet_settings.json",)),
        ("MINIPC_FLASHER_HOME", "MiniPCFlasher", data / "minipc", ("secret.json",)),
        ("ROUTER_FLASHER_HOME", "RouterFlasher", data / "router", ("router.json", "secret.json")),
    ):
        inherited = os.environ.pop("_UTI_SELECTED_" + key, None)
        if inherited and os.environ.get(key) == inherited:
            os.environ.pop(key)
        if os.environ.get(key):
            continue
        if key == "MINIPC_FLASHER_HOME" and (app / "O1" / "Golden.o1").is_file():
            os.environ[key] = str(folder)
            os.environ["_UTI_SELECTED_" + key] = str(folder)
            continue
        best = -1
        for parent in (folder, local / name, docs / name):
            for filename in files:
                try:
                    info = (parent / filename).stat()
                except OSError:
                    continue
                if info.st_size and info.st_mtime_ns > best:
                    best = info.st_mtime_ns
                    os.environ[key] = str(parent)
                    os.environ["_UTI_SELECTED_" + key] = str(parent)


def setup():
    if getattr(sys, "frozen", False):
        return
    for p in PROJECTS.values():
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def asset(*parts):
    base = getattr(sys, "_MEIPASS", None) or app_dir()
    return os.path.join(base, "assets", *parts)
