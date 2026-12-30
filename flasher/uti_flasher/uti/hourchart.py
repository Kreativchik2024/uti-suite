"""График «По часам» стартового окна: сколько устройств готово и сколько с ошибкой за последние 12 часов.
Столбик часа: снизу готово (голубой), сверху ошибки (красный). Наведение — точные числа. Данные — uti/counters.hourly."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from . import theme

LEFT, BOTTOM, TOP = 30, 20, 24          # место под числа шкалы, часы и легенду
GAP = 2                                 # зазор между частями столбика


def scale_top(n):
    """Верх шкалы — круглое чётное число не меньше n (середина тоже целая)."""
    for step in (2, 4, 6, 10, 20, 30, 40, 60, 100, 200, 400, 600, 1000):
        if n <= step:
            return step
    return (n // 1000 + 1) * 1000


class HourChart(QWidget):
    def __init__(self):
        super().__init__()
        self.rows = []                                   # [(час «09», готово, ошибок)]
        self.setMouseTracking(True)
        self.setMinimumSize(300, 110)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._hover = None

    def set_rows(self, rows):
        self.rows = list(rows)
        ok, err = sum(r[1] for r in self.rows), sum(r[2] for r in self.rows)
        self.setAccessibleName(f"По часам за {len(self.rows)} часов: {ok} готово, {err} ошибок")
        self.update()

    def _plot(self):
        return QRectF(LEFT, TOP, max(1, self.width() - LEFT), max(1, self.height() - TOP - BOTTOM))

    def paintEvent(self, _ev):
        c = theme.C
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = p.font()
        f.setPointSize(9)
        p.setFont(f)
        area = self._plot()
        done, bad = QColor(c["ring_from"]), QColor(c["red"])
        x = self.width()                                 # легенда справа сверху: цвет — у метки, текст — обычный
        for text, color in (("Ошибки", bad), ("Готово", done)):
            w = p.fontMetrics().horizontalAdvance(text)
            x -= w
            p.setPen(QColor(c["caption"]))
            p.drawText(QRectF(x, 0, w + 2, 16), Qt.AlignVCenter, text)
            x -= 16
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(x, 3, 10, 10), 2, 2)
            x -= 14
        if not any(a or b for _h, a, b in self.rows):
            p.setPen(QColor(c["muted"]))
            p.drawText(area, Qt.AlignCenter | Qt.TextWordWrap, "Операций пока не было — график появится после первого устройства")
            return
        top = scale_top(max(a + b for _h, a, b in self.rows))
        for v in (0, top // 2, top):
            y = area.bottom() - area.height() * v / top
            p.setPen(QPen(QColor(c["border"]), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QColor(c["muted"]))
            p.drawText(QRectF(0, y - 8, LEFT - 8, 16), Qt.AlignRight | Qt.AlignVCenter, str(v))
        step = area.width() / len(self.rows)
        width = min(24.0, step * 0.6)
        for i, (hour, a, b) in enumerate(self.rows):
            cx = area.left() + step * (i + 0.5)
            if i == self._hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(c["hover"]))
                p.drawRoundedRect(QRectF(cx - step / 2, area.top(), step, area.height()), 4, 4)
            y = area.bottom()
            for value, color, last in ((a, done, not b), (b, bad, True)):
                if not value:
                    continue
                h = max(3.0, area.height() * value / top)
                self._bar(p, QRectF(cx - width / 2, y - h, width, h), color, last)
                y -= h + GAP
            p.setPen(QColor(c["text"] if i == len(self.rows) - 1 else c["muted"]))
            p.drawText(QRectF(cx - step, area.bottom() + 3, step * 2, 16), Qt.AlignCenter, hour)

    @staticmethod
    def _bar(p, r, color, rounded):
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        k = min(4.0, r.height(), r.width() / 2) if rounded else 0
        path = QPainterPath()
        path.moveTo(r.bottomLeft())
        path.lineTo(r.left(), r.top() + k)
        path.quadTo(r.topLeft(), QPointF(r.left() + k, r.top()))
        path.lineTo(r.right() - k, r.top())
        path.quadTo(r.topRight(), QPointF(r.right(), r.top() + k))
        path.lineTo(r.bottomRight())
        path.closeSubpath()
        p.drawPath(path)

    def mouseMoveEvent(self, ev):
        area = self._plot()
        i = int((ev.position().x() - area.left()) // (area.width() / len(self.rows))) if self.rows else -1
        hover = i if 0 <= i < len(self.rows) and ev.position().y() >= TOP else None
        if hover != self._hover:
            self._hover = hover
            self.update()
            if hover is None:
                QToolTip.hideText()
            else:
                h, a, b = self.rows[hover]
                QToolTip.showText(ev.globalPosition().toPoint(), f"{h}:00–{h}:59\nГотово: {a}\nОшибки: {b}", self)

    def leaveEvent(self, _ev):
        self._hover = None
        self.update()
