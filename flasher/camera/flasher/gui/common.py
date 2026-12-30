"""Общее для окон Камеры: тема, мелкие помощники, базовый диалог."""

import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QVBoxLayout, QWidget


try:
    from uti import theme                       # общая тема (uti_flasher/uti/theme.py)
except ImportError:                             # раздел запущен отдельно: подключаем uti из соседней папки
    import os as _os, sys as _sys
    _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))), "uti_flasher"))
    from uti import theme


C = theme.C

QSS = theme.QSS                       # общая тема: uti/theme.py (палитра не дублируется)

KIND_COLORS = {"info": C["info"], "event": C["cyan"], "ok": C["green"], "warn": C["amber"], "error": C["red"]}

card, caption = theme.card, theme.caption          # карточки и подписи — общие (uti/theme.py)
busy_while = getattr(theme, "busy_while", lambda *_: None)   # индикатор занятости окна (uti/cursors.py)


class _Silent:
    """Заглушка модуля uti (старая оболочка без sound/taskbar): любой вызов ничего не делает."""

    def __getattr__(self, _name):
        return lambda *a, **k: None


try:
    from uti import taskbar                       # прогресс на кнопке панели задач (общий)
except ImportError:
    taskbar = _Silent()
set_tone = getattr(theme, "set_tone", lambda *a, **k: None)
notify = getattr(theme, "notify", lambda *a, **k: None)
bind_keys = getattr(theme, "bind_keys", lambda *a, **k: (None, []))
ask_stop = getattr(theme, "ask_stop", lambda *a, **k: True)

# общие подписи (uti/theme.LABELS); старая оболочка без них — свои слова
_LABELS = getattr(theme, "LABELS", {})


def label(key, default):
    return _LABELS.get(key, default)


from uti import widgets as uw  # noqa: E402, F401 — реэкспорт для модулей интерфейса


# ------------------------------------------------------------------ маленькие экраны
def available_geometry(widget=None):
    """Рабочая область экрана, на котором окно (без панели задач)."""
    scr = (widget.screen() if widget is not None and widget.screen() else QApplication.primaryScreen())
    return scr.availableGeometry()


def fit_on_screen(w, ref=None, max_w=None, max_h=None):
    """Окно целиком в рабочей области экрана (без панели задач): размер не больше экрана,
    положение — по центру экрана окна ref (или своего). Без этого Windows ставит новое окно
    со сдвигом, и на ноутбуке низ окна уходит за экран."""
    scr = available_geometry(ref if ref is not None else w)
    fw = w.frameGeometry().width() - w.width() if w.isVisible() else 16      # рамка и заголовок Windows
    fh = w.frameGeometry().height() - w.height() if w.isVisible() else 40
    width = min(max_w or w.width(), scr.width() - fw - 8)
    height = min(max_h or w.height(), scr.height() - fh - 8)
    w.resize(max(width, w.minimumWidth()), max(height, w.minimumHeight()))
    x = scr.x() + max(0, (scr.width() - w.width() - fw) // 2)
    y = scr.y() + max(0, (scr.height() - w.height() - fh) // 2)
    w.move(x, y)


def scrollable(owner):
    """Содержимое окна — в прокручиваемой области: на маленьком экране ничего не обрезается.
    Возвращает внутренний виджет, на который ставится свой layout."""
    from PySide6.QtWidgets import QScrollArea
    outer = QVBoxLayout(owner)
    outer.setContentsMargins(0, 0, 0, 0)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)   # только вертикальная прокрутка
    inner = QWidget()
    area.setWidget(inner)
    outer.addWidget(area)
    owner._scroll_inner = inner
    return inner


class FitDialog(QDialog):
    """Окно, которое при открытии не больше экрана: по содержимому, но не выше 92% и не шире 95%
    рабочей области (остальное — прокруткой, см. scrollable)."""

    def showEvent(self, ev):
        super().showEvent(ev)
        if getattr(self, "_fitted", False):
            return
        self._fitted = True
        inner = getattr(self, "_scroll_inner", None)
        want = (inner.sizeHint() if inner is not None else self.sizeHint()) + QSize(28, 24)
        want = want.expandedTo(self.minimumSize())
        scr = available_geometry(self)
        w = min(want.width(), int(scr.width() * 0.95))
        h = min(want.height(), int(scr.height() * 0.92))
        self.resize(w, h)
        g = self.frameGeometry()
        g.moveCenter(scr.center())
        self.move(g.topLeft())


def fmt_time(sec):
    if sec is None:
        return "--:--:--"
    sec = int(sec)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def dark_titlebar(widget):
    """Совместимая обёртка: системный заголовок окна в цвет темы. Теперь все окна красит общий фильтр
    (uti/winframe.py, ставится в theme.apply) — вызов оставлен, чтобы не трогать места вызова."""
    painter = getattr(theme, "titlebar", None)
    if painter is not None:
        painter(widget)
        return
    if sys.platform != "win32":                  # старая оболочка: только тёмный/светлый режим заголовка
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        val = ctypes.c_int(1 if getattr(theme, "MODE", "dark") == "dark" else 0)
        for attr in (20, 19):            # DWMWA_USE_IMMERSIVE_DARK_MODE (новые и старые сборки Windows)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), 4) == 0:
                break
    except Exception:
        pass
