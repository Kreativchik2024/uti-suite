"""Системный заголовок окон Windows в цвет темы: тёмный/светлый режим (DWM 20, на старых Win10 — 19),
на Windows 11 — цвет заголовка (35), рамки (34) и текста (36) из палитры. Win10 атрибуты 34–36 игнорирует.

install(app) — фильтр на событие Show: любое новое окно верхнего уровня (в т.ч. QMessageBox, QInputDialog,
QFileDialog в режиме Qt) красится до появления на экране. refresh(app) — перекрасить открытые после смены темы.
Окна без рамки (свой заголовок) пропускаются. Вне Windows ничего не делает.
"""

import sys

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QWidget

DWMWA_USE_IMMERSIVE_DARK_MODE = (20, 19)     # 20 — Win10 2004+/Win11, 19 — Win10 1809–1909
DWMWA_BORDER_COLOR, DWMWA_CAPTION_COLOR, DWMWA_TEXT_COLOR = 34, 35, 36
_WINDOW_TYPES = (Qt.Window, Qt.Dialog, Qt.Sheet)


def colorref(hex_color):
    """'#RRGGBB' → COLORREF 0x00BBGGRR (формат DWM)."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (b << 16) | (g << 8) | r


def _colors():
    from . import theme
    c = theme.C
    return theme.is_dark(), c["bg"], c["border"], c["text"]


def paint(widget, dark=None):
    """Покрасить заголовок окна widget. dark=None — по текущей теме. True — атрибут принят системой."""
    if sys.platform != "win32" or widget is None:
        return False
    try:
        import ctypes
        is_dark, bg, border, text = _colors()
        if dark is not None:
            is_dark = bool(dark)
        hwnd = ctypes.c_void_p(int(widget.winId()))
        set_attr = ctypes.windll.dwmapi.DwmSetWindowAttribute
        val = ctypes.c_int(1 if is_dark else 0)
        ok = False
        for attr in DWMWA_USE_IMMERSIVE_DARK_MODE:
            if set_attr(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                ok = True
                break
        for attr, col in ((DWMWA_CAPTION_COLOR, bg), (DWMWA_BORDER_COLOR, border), (DWMWA_TEXT_COLOR, text)):
            ref = ctypes.c_uint32(colorref(col))
            set_attr(hwnd, attr, ctypes.byref(ref), ctypes.sizeof(ref))   # Win10: E_INVALIDARG — это нормально
        return ok
    except Exception:                                    # noqa: BLE001 — нет dwmapi / окно уже закрыто
        return False


def wanted(w):
    """Окно верхнего уровня с системной рамкой (не меню, не подсказка, не окно без рамки)."""
    try:
        return (isinstance(w, QWidget) and w.isWindow() and w.windowType() in _WINDOW_TYPES
                and not (w.windowFlags() & Qt.FramelessWindowHint))
    except RuntimeError:                                 # объект C++ уже удалён
        return False


class _Filter(QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Show and wanted(obj):
            paint(obj)
        return False


_filter = None


def install(app):
    """Красить заголовки всех окон приложения. Повторный вызов только перекрашивает открытые окна."""
    global _filter
    if sys.platform != "win32":
        return None
    if _filter is None:
        _filter = _Filter(app)
        app.installEventFilter(_filter)
    refresh(app)
    return _filter


def refresh(app):
    """После смены темы: перекрасить уже открытые окна."""
    for w in app.topLevelWidgets():
        if wanted(w) and w.isVisible():
            paint(w)
