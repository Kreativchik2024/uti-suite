"""Настройки оболочки (shell.json: тема, звук).

Хранение — как у счётчиков: %LOCALAPPDATA%\\UTIFlasher2, а если туда писать нельзя (антивирус не даёт неподписанному
exe — из-за этого до 1.3.2 тема сбрасывалась после выхода), то data рядом с программой. Читается самый свежий файл.
"""

import json
import os
import sys

NAME = "shell.json"


def _dirs():
    exe_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
        else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return [os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "UTIFlasher2"),
            os.path.join(exe_dir, "data")]


def load():
    best, best_at = {}, -1
    for d in _dirs():
        path = os.path.join(d, NAME)
        try:
            at = os.stat(path).st_mtime_ns
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and at > best_at:
            best, best_at = data, at
    return best


def save(data):
    """Записать в первую доступную папку и проверить чтением. Никуда не вышло — OSError."""
    error = None
    for d in _dirs():
        path = os.path.join(d, NAME)
        try:
            os.makedirs(d, exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(path + ".tmp", path)
        except OSError as e:
            error = e
            continue
        if load() == data:
            return path
        error = OSError(f"файл {path} записан, но читается прежним")
    raise error
