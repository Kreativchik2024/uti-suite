"""Оформленные темы — те же, что на сайте УТИ (exellaravel/public/css/themes/*.css, переключатель тем сайта).

Тема — файл uti/skins/<ключ>.py, ключ тот же, что на сайте:
  TITLE   — название в меню, как на сайте
  DARK    — True, если основа тёмная (цвет системных заголовков и схема Qt)
  COLORS  — палитра: ВСЕ ключи, что у theme.PALETTES["dark"], значения «#rrggbb»
  FONT    — необязательно: шрифт интерфейса темы (файл — в assets/fonts и theme._FONT_FILES)
  qss(c)             — необязательно: правила поверх общего QSS (углы, рамки, шрифт заголовков)
  backdrop(p, w, h, c) — необязательно: рисунок фона окна (QPainter, логические пиксели). Вызывается редко:
                       результат хранится картинкой, пока не изменится размер окна или тема.
Картинки темы — assets/skins/<ключ>/. Нет файла или тема с ошибкой — её просто нет в меню, программа работает.
"""

import importlib
import os

from ..paths import asset

# порядок — как в переключателе сайта
ORDER = ("peaky", "blueprint", "darkknight", "minions", "pcb", "terminal", "bunker", "cartoon", "anime", "newyear",
         "raccoon")                                  # «Еноты» — своя тема флешера, на сайте её нет


def _load():
    out = {}
    for key in ORDER:
        try:
            m = importlib.import_module(f"{__name__}.{key}")
            if m.TITLE and isinstance(m.DARK, bool) and m.COLORS:
                out[key] = m
        except Exception:                            # noqa: BLE001 — без темы программа работает, с ошибкой — нет
            continue
    return out


def photo(p, key, name, w, h, pos=(0.5, 0.5)):
    """Картинка assets/skins/<ключ>/<name> на весь фон с обрезкой (background-size: cover); pos — что не обрезать,
    доли 0…1 по ширине и высоте. Нет файла — False."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    path = asset("skins", key, name)
    img = QImage(path) if os.path.exists(path) else QImage()
    if img.isNull():
        return False
    k = min(img.width() / w, img.height() / h)
    sw, sh = w * k, h * k
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    src = QRectF((img.width() - sw) * pos[0], (img.height() - sh) * pos[1], sw, sh)
    if k > 1.5:                                      # сильное уменьшение (диалоги): без сглаживания картинка рябит
        img = img.copy(src.toRect()).scaled(round(w), round(h), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        src = QRectF(img.rect())
    p.drawImage(QRectF(0, 0, w, h), img, src)
    return True


def veil(p, w, h, stops, horizontal=False):
    """Вуаль поверх картинки, чтобы текст читался: [(0…1, «#rrggbb», прозрачность 0…255)]."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QLinearGradient
    g = QLinearGradient(0, 0, w if horizontal else 0, 0 if horizontal else h)
    for at, color, alpha in stops:
        q = QColor(color)
        q.setAlpha(alpha)
        g.setColorAt(at, q)
    p.fillRect(QRectF(0, 0, w, h), g)


def scanlines(painter, width, height, alpha):
    """Шаг и толщина строк должны попадать в целые пиксели при любом масштабе Windows."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor

    scale = painter.device().devicePixelRatioF()
    step = max(3, round(3 * scale)) / scale
    thickness = max(1, round(scale)) / scale
    color = QColor(0, 0, 0, alpha)
    painter.setRenderHint(painter.RenderHint.Antialiasing, False)
    for row in range(int(height / step) + 1):
        painter.fillRect(QRectF(0, row * step, width, thickness), color)
    painter.setRenderHint(painter.RenderHint.Antialiasing, True)


def tube_glow(painter, width, height, stops):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QRadialGradient

    painter.save()
    painter.translate(width / 2, height * 0.45)
    painter.scale(width / 2 * 1.3, height / 2 * 1.3)
    gradient = QRadialGradient(0, 0, 1)
    for position, color in stops:
        gradient.setColorAt(position, QColor(color))
    painter.fillRect(QRectF(-2, -2, 4, 4), gradient)
    painter.restore()


def glow(painter, x, y, radius, color, alpha):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QRadialGradient

    gradient = QRadialGradient(x, y, radius)
    tint = QColor(color)
    tint.setAlpha(alpha)
    gradient.setColorAt(0, tint)
    tint.setAlpha(0)
    gradient.setColorAt(1, tint)
    painter.setPen(Qt.NoPen)
    painter.setBrush(gradient)
    painter.drawEllipse(QPointF(x, y), radius, radius)


SKINS = _load()                                      # последним: файлам тем нужны функции выше
