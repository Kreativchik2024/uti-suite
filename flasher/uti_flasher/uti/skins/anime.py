"""«Аниме»: пастельный закат с полосатым солнцем, ветка сакуры, стеклянные карточки. Светлая.

Розовый сайта — в заливке и рамках; акцент текста — сиреневый, чтобы «идёт» не путалось с красной ошибкой.
"""

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QPolygonF, QRadialGradient

from . import photo, veil

TITLE, DARK = "Аниме", False
FONT = "M PLUS Rounded 1c"                           # как на сайте
COLORS = {
    "bg": "#ffe6f2", "card": "#fffafd", "card2": "#fff1f8", "border": "#efc4dc",
    "text": "#3b2850", "muted": "#5a4374", "caption": "#523a6c",
    "cyan": "#8536b8", "violet": "#6b4fd0",
    "green": "#0f6b48", "red": "#bd1640", "amber": "#944300",
    "on_accent": "#ffffff", "on_status": "#ffffff",
    "btn_ok": "#17805a", "btn_bad": "#cb2850",
    "stop_text": "#b3163d", "stop_border": "#eb92ab", "stop_dis_text": "#cfa8ba", "stop_dis_border": "#f0d9e4",
    "start_dis_bg": "#ecd9ee", "start_dis_text": "#866f97",
    "disabled": "#ab98bb", "disabled_border": "#f0dbe8",
    "track": "#e3c8e4", "ring_track": "#f6e0ee", "idle": "#a08fb3", "info": "#574272",
    "chip_ok_bg": "#d3f3e3", "chip_err_bg": "#ffd6e0", "chip_off_bg": "#f5e6f2", "chip_warn_bg": "#ffe6bd",
    "err_card_bg": "#fff0f3", "proc_bg": "#efe1ff",
    "selection": "#f8cfe6", "hover": "#ffe0ef",
    "log_bg": "#fffbfd", "log_ts": "#75608c",
    "bg_cyan": "#ecdcff", "bg_green": "#cdf2df", "bg_amber": "#ffe2b3", "bg_red": "#ffd0dc", "bg_blue": "#e3deff",
    "ring_from": "#a27bf0", "ring_to": "#ff6fae",
    "accent_hover": "#9a48ce", "accent_pressed": "#682591", "stop_hover": "#ffe0e8",
    "chip_text_ok": "#0d5a3c", "chip_text_warn": "#743700", "chip_text_err": "#97133a",
    "pressed": "#fbc9e2", "hover_border": "#ff8cc6",
    "ok_hover": "#1c966b", "ok_pressed": "#106345", "bad_hover": "#dd3c64", "bad_pressed": "#a01b3d",
    "stop_pressed": "#ffcbd8", "focus_ring": "#4b1d72",
    "field_border": "#a5789f",
}


def qss(c):
    # заливка темнее, чем на сайте: белый текст на ней должен читаться
    sakura = "qlineargradient(x1:0, y1:0, x2:1, y2:0.6, stop:0 #d0347f, stop:1 #8a50d4)"
    sakura_hot = "qlineargradient(x1:0, y1:0, x2:1, y2:0.6, stop:0 #dc3c8a, stop:1 #965ddc)"
    glass = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(255, 255, 255, 226), stop:0.5 rgba(255, 250, 253, 196)," \
            " stop:1 rgba(255, 244, 251, 206))"
    main = "QPushButton#start{0}, QPushButton#resBtn[main=\"true\"]{0}, QPushButton#farBtn{0}"
    return f"""
/* стеклянные карточки: сквозь них виден закат, кромка белая */
QFrame#card, QFrame#strip, QFrame#readyBar[framed="true"] {{ background: {glass}; border: 2px solid rgba(255, 255, 255, 235);
    border-radius: 20px; }}
QFrame#row {{ background: rgba(255, 245, 251, 225); border-radius: 14px; }}
QFrame#tile {{ background: {glass}; border: 2px solid #ffffff; border-radius: 24px; }}
QFrame#tile:hover {{ background: rgba(255, 238, 247, 240); border-color: #ff8cc6; }}
QFrame#tile:focus {{ border-color: {c['cyan']}; }}
QFrame#tile[locked="true"] {{ background: rgba(252, 243, 252, 190); border: 2px dashed #bb93dc; }}
QFrame#tile[locked="true"]:hover {{ border-color: {c['amber']}; }}
QFrame#tile[locked="true"]:focus {{ border: 2px solid {c['cyan']}; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border-color: {c['cyan']}; }}
QFrame#errCard {{ background: rgba(255, 240, 243, 240); border: 2px solid #ee7a98; border-radius: 20px; }}

/* логотип — розово-сиреневая конфета с белой каймой */
QLabel#logo {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #dd4a90, stop:1 #8f62dc); color: #ffffff;
    border: 2px solid #ffffff; border-radius: 15px; }}
QLabel#chip {{ border-radius: 10px; border: 1px solid #ffffff; padding: 2px 9px; }}
QLabel#chip[size="lg"] {{ padding: 5px 13px; border-radius: 16px; }}

QPushButton, QToolButton {{ background: rgba(255, 255, 255, 232); border-color: #eba9cd; border-radius: 16px; }}
{main.format('')} {{ background: {sakura}; color: #ffffff; border: 2px solid #ffffff; border-radius: 16px; }}
{main.format(':hover')} {{ background: {sakura_hot}; border-color: #ffd0e6; }}
{main.format(':pressed')} {{ background: #8c2f86; }}
{main.format(':focus')} {{ border-color: {c['focus_ring']}; }}
QPushButton#start:disabled, QPushButton#farBtn:disabled {{ background: {c['start_dis_bg']}; color: {c['start_dis_text']};
    border-color: #f7ebf7; }}
QPushButton#farBtn[stop="true"] {{ background: {c['btn_bad']}; }}
QPushButton#farBtn[stop="true"]:hover {{ background: {c['bad_hover']}; }}
QPushButton#farBtn[stop="true"]:pressed {{ background: {c['bad_pressed']}; }}
QPushButton#action {{ background: #f6eaff; border-color: #b67be0; border-radius: 16px; }}
QPushButton#stop {{ background: rgba(255, 255, 255, 215); border-radius: 16px; }}
QPushButton#good, QPushButton#bad {{ border-color: #ffffff; border-radius: 16px; }}
QPushButton#pick {{ border-radius: 13px; }}
QPushButton#pill, QToolButton#pill, QPushButton#small {{ border-radius: 16px; }}
QPushButton#resBtn {{ border-radius: 18px; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: rgba(255, 255, 255, 240); border-radius: 14px; }}
QTextEdit {{ background: rgba(255, 251, 253, 226); border: 2px solid #ffffff; border-radius: 20px; }}
QTableWidget {{ background: rgba(255, 241, 248, 225); border: 1px solid #ffffff; border-radius: 12px; }}
QHeaderView::section {{ background: #ffd3e8; }}
QProgressBar {{ background: rgba(255, 255, 255, 235); border: 1px solid #eba9cd; border-radius: 11px; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #cdb4ff, stop:1 #ff9ccb); border-radius: 10px; }}
QCheckBox::indicator:checked {{ background: #e0559a; border-color: #b93a7c; }}
QCheckBox::indicator:checked:hover {{ background: #ea6fac; }}
QScrollBar::handle {{ background: #ff9ccb; }}
"""


def _poly(pts, w, h):
    """Горы: точки в долях окна, низ — до края."""
    return QPolygonF([QPointF(0, h)] + [QPointF(x * w, y * h) for x, y in pts] + [QPointF(w, h)])


def _grad(h0, h1, top, low):
    g = QLinearGradient(0, h0, 0, h1)
    g.setColorAt(0, QColor(top))
    g.setColorAt(1, QColor(low))
    return g


def _scene(p, w, h):
    veil(p, w, h, [(0, "#d9ccff", 255), (0.16, "#e6cdfb", 255), (0.45, "#ffc9e4", 255), (0.8, "#ffe2d0", 255), (1, "#fff1e6", 255)])
    # солнце с полосами, как на заставках восьмидесятых
    r = min(w, h) * 0.27
    x, y = w * 0.64, h * 0.60
    halo = QRadialGradient(x, y, r * 2)
    halo.setColorAt(0, QColor(255, 250, 215, 210))
    halo.setColorAt(1, QColor(255, 246, 200, 0))
    p.fillRect(QRectF(0, 0, w, h), halo)
    disc = QPainterPath()
    disc.addEllipse(QPointF(x, y), r, r)
    for i in range(6):
        cut = QPainterPath()
        cut.addRect(QRectF(x - r, y + r * (0.05 + i * 0.16), 2 * r, r * (0.025 + i * 0.013)))
        disc = disc.subtracted(cut)
    p.setPen(Qt.NoPen)
    p.setBrush(_grad(y - r, y + r, "#fff2a0", "#ff9cc8"))
    p.drawPath(disc)
    # облака-перья
    for cx, cy, s, a in ((.20, .24, .13, 150), (.27, .215, .08, 170), (.80, .30, .14, 140), (.47, .085, .10, 165), (.40, .11, .06, 150)):
        p.setBrush(QColor(255, 255, 255, a // 2))
        p.drawEllipse(QPointF(cx * w, cy * h), s * w, s * h * 0.20)
        p.drawEllipse(QPointF((cx + .02) * w, (cy - .006) * h), s * w * .7, s * h * 0.15)
    p.setBrush(_grad(h * .55, h * .95, "#bdaef5", "#ecd0f4"))
    p.drawPolygon(_poly([(0, .76), (.10, .64), (.18, .70), (.29, .56), (.35, .61), (.40, .58), (.50, .70), (.61, .62), (.71, .72),
                         (.81, .60), (.91, .68), (1, .64)], w, h))
    p.setBrush(_grad(h * .74, h, "#e3b9ec", "#ffdfee"))
    p.drawPolygon(_poly([(0, .84), (.14, .76), (.26, .82), (.40, .74), (.54, .83), (.68, .77), (.83, .85), (1, .78)], w, h))
    veil(p, w, h, [(0, "#fff0f6", 0), (0.84, "#fff0f6", 0), (1, "#fff0f6", 235)])


def _flower(p, x, y, s, turn):
    p.save()
    p.translate(x, y)
    p.rotate(turn)
    p.setPen(QPen(QColor("#f58cbb"), max(0.6, s * 0.07)))
    p.setBrush(QColor("#ffd0e4"))
    for _ in range(5):
        p.drawEllipse(QPointF(0, -s * 0.62), s * 0.42, s * 0.56)
        p.rotate(72)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#e8508f"))
    p.drawEllipse(QPointF(0, 0), s * 0.2, s * 0.2)
    p.restore()


def _branch(p, w):
    """Ветка сакуры из правого верхнего угла до середины шапки."""
    p.setBrush(Qt.NoBrush)
    main = QPainterPath(QPointF(w + 10, 22))
    main.cubicTo(w - 140, 6, w - 260, 30, w - 400, 18)
    main.cubicTo(w - 500, 10, w - 560, 34, w - 690, 46)
    twigs = [main]
    for x0, y0, cx, cy, x1, y1 in ((w - 400, 18, w - 450, 46, w - 520, 66), (w - 560, 26, w - 610, 10, w - 655, 14),
                                   (w - 150, 15, w - 130, 50, w - 90, 84)):
        t = QPainterPath(QPointF(x0, y0))
        t.quadTo(cx, cy, x1, y1)
        twigs.append(t)
    for i, t in enumerate(twigs):
        p.setPen(QPen(QColor("#8a5a70"), 6.5 if i == 0 else 3.2, Qt.SolidLine, Qt.RoundCap))
        p.drawPath(t)
    rnd = random.Random(3)
    for t in twigs:
        n = 13 if t is main else 5
        for i in range(n):
            q = t.pointAtPercent(min(1, 0.08 + i / n + rnd.uniform(-.02, .02)))
            _flower(p, q.x() + rnd.uniform(-9, 9), q.y() + rnd.uniform(-9, 9), rnd.uniform(8, 13), rnd.uniform(0, 72))


def _petals(p, w, h):
    """Летящие лепестки и искорки — всегда на одних местах."""
    rnd = random.Random(11)
    p.setPen(Qt.NoPen)
    for _ in range(int(w * h / 26000)):
        x, y, s, t = rnd.random() * w, rnd.random() * h, rnd.uniform(4, 8), rnd.uniform(0, 360)
        p.save()
        p.translate(x, y)
        p.rotate(t)
        petal = QPainterPath(QPointF(0, -s))
        petal.cubicTo(s, -s * .6, s * .7, s * .7, 0, s)
        petal.cubicTo(-s * .7, s * .7, -s, -s * .6, 0, -s)
        p.setBrush(QColor(255, 143 + rnd.randrange(40), 195, 190))
        p.drawPath(petal)
        p.restore()
    p.setBrush(QColor(255, 255, 255, 235))
    for _ in range(int(w * h / 45000)):
        x, y, s = rnd.random() * w, rnd.random() * h * 0.7, rnd.uniform(4, 9)
        p.drawPolygon(QPolygonF([QPointF(x + (s if i % 2 == 0 else s * .22) * math.cos(i * math.pi / 4),
                                         y + (s if i % 2 == 0 else s * .22) * math.sin(i * math.pi / 4)) for i in range(8)]))


def backdrop(p, w, h, c):
    if photo(p, "anime", "bg.jpg", w, h):
        veil(p, w, h, [(0, "#fff0f8", 70), (1, "#fff0f8", 40)])
        return
    _scene(p, w, h)
    if w >= 900:
        _branch(p, w)
    _petals(p, w, h)
