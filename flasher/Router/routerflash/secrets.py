"""Шифрование пароля роутера (secret.json) через Windows DPAPI (ctypes, без внешних пакетов). Копия camera/flasher/secrets.py.

Ключ DPAPI привязан к учётной записи Windows: файл, скопированный на другой компьютер или к другому
пользователю, не расшифруется (поля придётся ввести заново). Вне Windows значения сохраняются как есть.
Зашифрованное значение начинается с PREFIX; значение без префикса считается открытым текстом (старый файл).
"""

import base64
import ctypes
import sys
from ctypes import wintypes

PREFIX = "dpapi:"
_UI_FORBIDDEN = 0x1          # без всплывающих окон Windows


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def available():
    return sys.platform == "win32"


def _call(name, data):
    crypt32 = ctypes.windll.crypt32
    buf = ctypes.create_string_buffer(data, len(data))
    inp = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = _Blob()
    fn = getattr(crypt32, name)
    if not fn(ctypes.byref(inp), None, None, None, None, _UI_FORBIDDEN, ctypes.byref(out)):
        raise OSError(f"{name}: ошибка {ctypes.GetLastError()}")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


class SecretError(OSError):
    """Шифрование не удалось — секрет НЕ сохраняется открытым текстом (вызывающий показывает ошибку)."""


def protect(text):
    """Зашифровать строку для записи в файл. Пустая строка или не Windows (разработка) — как есть.
    Сбой DPAPI — SecretError: открытым текстом не пишем."""
    if not text or not available():
        return text
    try:
        return PREFIX + base64.b64encode(_call("CryptProtectData", text.encode("utf-8"))).decode("ascii")
    except OSError as e:
        raise SecretError(f"не удалось зашифровать данные (Windows DPAPI): {e} — открытым текстом не сохраняю") from e


def unprotect(value):
    """(значение, был_открытым_текстом). Открытый текст возвращается как есть — его пересохранят зашифрованным."""
    if not value:
        return "", False
    if not isinstance(value, str):
        return "", False
    if not value.startswith(PREFIX):
        return value, True
    if not available():
        return "", False
    try:
        raw = base64.b64decode(value[len(PREFIX):])
        return _call("CryptUnprotectData", raw).decode("utf-8"), False
    except (OSError, ValueError):
        return "", False
