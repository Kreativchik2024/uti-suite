"""Рисунок фона окон оформленной темы (uti/skins): под всеми элементами окна, один на все разделы.

Общий фильтр приложения рисует фон при перерисовке окна верхнего уровня; сами элементы прозрачные (QSS в theme.py).
Картинка готовится один раз на размер окна — повторные перерисовки (таймеры, журнал) только копируют её.
"""

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QMessageBox, QWidget

_WINDOW_TYPES = (Qt.Window, Qt.Dialog, Qt.Sheet)
CACHE = 4                                            # окон разного размера одновременно — единицы


def render(skin, colors, w, h, dpr=1.0, start=False):
    """Фон темы картинкой w×h логических пикселей. start — стартовое окно: в его шапке есть место для рисунка header()."""
    pm = QPixmap(max(1, round(w * dpr)), max(1, round(h * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(QColor(colors["bg"]))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    try:
        skin.backdrop(p, w, h, colors)
        if start and hasattr(skin, "header"):
            skin.header(p, w, h, colors)
    except Exception:                                # noqa: BLE001 — рисунок не должен мешать работе: останется цвет
        pass
    finally:
        p.end()
    return pm


class _Filter(QObject):
    def __init__(self, parent):
        super().__init__(parent)
        self.skin, self.colors, self.cache = None, {}, {}

    def eventFilter(self, obj, ev):
        if (self.skin is not None and ev.type() == QEvent.Paint and isinstance(obj, QWidget) and obj.isWindow()
                and obj.windowType() in _WINDOW_TYPES
                and not isinstance(obj, QMessageBox)):       # вопрос читают мгновенно: ровный фон из QSS
            key = (obj.width(), obj.height(), obj.devicePixelRatioF(), obj.objectName() == "start")
            pm = self.cache.get(key)
            if pm is None:
                while len(self.cache) >= CACHE:
                    self.cache.pop(next(iter(self.cache)))
                pm = self.cache[key] = render(self.skin, self.colors, *key)
            p = QPainter(obj)
            p.setClipRegion(ev.region())
            p.drawPixmap(0, 0, pm)
            p.end()
        return False                                 # дальше окно рисуется как обычно, поверх фона


_filter = None


def install(app, skin, colors):
    """skin — модуль темы с backdrop() или None (однотонный фон)."""
    global _filter
    if _filter is None:
        if skin is None:
            return
        _filter = _Filter(app)
        app.installEventFilter(_filter)
    _filter.skin, _filter.colors, _filter.cache = skin, dict(colors), {}
    for w in app.topLevelWidgets():
        w.update()
