"""Иконки (assets/icons/*.svg): разделы — одним цветом темы, темы в меню — цветные.

Logo — квадрат-логотип раздела: вид квадрата и цвет значка задаёт QSS темы (QLabel#logo). Нет файла или QtSvg — останется
буква («К», «МС»).
"""

import os

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QLabel

from .paths import asset

try:
    from PySide6.QtSvg import QSvgRenderer
except ImportError:                                  # урезанная сборка
    QSvgRenderer = None

_cache = {}


def renderer(name, color="#000000"):
    """QSvgRenderer для assets/icons/<name>.svg, currentColor → color. Нет иконки — None."""
    key = (name, color)
    if key not in _cache:
        r, path = None, asset("icons", f"{name}.svg")
        if QSvgRenderer is not None and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                r = QSvgRenderer(f.read().replace("currentColor", color).encode("utf-8"))
            r = r if r.isValid() else None
        _cache[key] = r
    return _cache[key]


def icon(name, size=24):
    """Цветная иконка для меню (1x и 2x); нет файла — пустая."""
    out, r = QIcon(), renderer(name)
    if r is not None:
        for k in (1, 2):
            pm = QPixmap(size * k, size * k)
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            r.render(p)
            p.end()
            pm.setDevicePixelRatio(k)
            out.addPixmap(pm)
    return out


class Logo(QLabel):
    """Логотип раздела. text — монограмма (запасной вид), name — иконка."""

    def __init__(self, text, name=None, size=40):
        super().__init__(text)
        self.name = name
        self.setObjectName("logo")
        if len(text) > 1:                            # «МС», «ПК» — кегль меньше, чтобы влезть в квадрат
            self.setProperty("len", "2")
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)

    def paintEvent(self, ev):
        r = renderer(self.name, self.palette().color(self.foregroundRole()).name()) if self.name else None
        if r is None:
            super().paintEvent(ev)
            return
        p = QPainter(self)
        self.drawFrame(p)
        k = round(min(self.width(), self.height()) * 0.64)
        r.render(p, QRectF((self.width() - k) / 2, (self.height() - k) / 2, k, k))
        p.end()
