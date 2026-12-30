"""Локальное хранилище лицензии и токена пользователя Windows."""

import base64
import os
import tempfile
from pathlib import Path

PREFIX = "dpapi:"


def protect(value: str) -> str:
    if not value or os.name != "nt":
        return value
    try:
        import win32crypt
        blob = win32crypt.CryptProtectData(value.encode(), None, None, None, None, 1)
    except Exception as exc:
        raise OSError("Не удалось защитить данные лицензии через DPAPI.") from exc
    return PREFIX + base64.b64encode(blob).decode("ascii")


def reveal(value: str) -> str:
    if not isinstance(value, str):
        return ""
    if not value.startswith(PREFIX):
        return value
    try:
        import win32crypt
        blob = base64.b64decode(value[len(PREFIX):], validate=True)
        return win32crypt.CryptUnprotectData(blob, None, None, None, 1)[1].decode()
    except Exception:
        return ""


def write(path: str, text: str) -> None:
    target = Path(path)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        name = tmp.name
    try:
        Path(name).write_text(text, encoding="utf-8")
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)
