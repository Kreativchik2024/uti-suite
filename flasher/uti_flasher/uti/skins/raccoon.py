"""«Еноты»: ночной лес под луной. Серо-синяя шерсть, тёмная маска, кремовые брови, тёплый свет фонаря.

Мотив — полосатый хвост: кромка окна, прогресс, шапка плиток. Логотип — маска: бровь, тёмная полоса со знаком, морда.
Акцент — бледный свет лампы, «внимание» — густо-оранжевое: рядом не путаются.
"""

import math
import os
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF

from . import glow, photo, veil
from ..paths import asset

TITLE, DARK = "Еноты", True
FUR, FAR, MASK, CREAM = "#9aa0b4", "#6a6f82", "#34323f", "#f0ebdf"      # окрас — как у енота масс-пингера
LAMP = "#ffc873"
COLORS = {
    "bg": "#12141c", "card": "#1d202b", "card2": "#252936", "border": "#434858",
    "text": "#f3eee3", "muted": "#adb1c0", "caption": "#cbc8c3",
    "cyan": "#fbdca8", "violet": "#b4a7d9",
    "green": "#7fd08c", "red": "#ff7d6e", "amber": "#ff9b3d",
    "on_accent": "#261a08", "on_status": "#ffffff",
    "btn_ok": "#2f7a44", "btn_bad": "#b93a30",
    "stop_text": "#ffbfb6", "stop_border": "#8f453f", "stop_dis_text": "#64505a", "stop_dis_border": "#3a3039",
    "start_dis_bg": "#4a4032", "start_dis_text": "#a39780",
    "disabled": "#666b7d", "disabled_border": "#2e323f",
    "track": "#50566a", "ring_track": "#2b2f3d", "idle": "#676d80", "info": "#c3c5cf",
    "chip_ok_bg": "#1e3628", "chip_err_bg": "#432321", "chip_off_bg": "#2a2e3b", "chip_warn_bg": "#492c12",
    "err_card_bg": "#2e1b1e", "proc_bg": "#3b3a41",
    "selection": "#4d4a55", "hover": "#353a4a",
    "log_bg": "#0d0f15", "log_ts": "#9ba0b2",
    "bg_cyan": "#3d3527", "bg_green": "#1f4029", "bg_amber": "#573210", "bg_red": "#55211d", "bg_blue": "#262b3a",
    "ring_from": "#8f98b8", "ring_to": "#ffc873",
    "accent_hover": "#ffedcf", "accent_pressed": "#e0b87a", "stop_hover": "#46262a",
    "chip_text_ok": "#b0e8b8", "chip_text_warn": "#ffc48c", "chip_text_err": "#ffbcb3",
    "pressed": "#191c26", "hover_border": "#9aa0b4",
    "ok_hover": "#398f51", "ok_pressed": "#235c33", "bad_hover": "#d0483d", "bad_pressed": "#8b2a22",
    "stop_pressed": "#572d30", "focus_ring": "#ffffff",
    "field_border": "#838aa0",
}


def qss(c):
    lamp = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffdb9c, stop:0.5 #ffc873, stop:1 #eda94b)"
    card = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(45, 49, 64, 230), stop:0.2 rgba(30, 33, 45, 222)," \
           " stop:1 rgba(23, 25, 35, 228))"
    # плитка: сверху кольца хвоста — тёмное, кремовое, тёмное, шерсть
    rings = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {0}, stop:0.014 {0}, stop:0.015 {2}, stop:0.024 {2}, stop:0.025 {1}," \
            " stop:0.034 {1}, stop:0.035 {2}, stop:0.043 {2}, stop:0.044 {3}, stop:1 {4})"
    main = "QPushButton#start{0}, QPushButton#resBtn[main=\"true\"]{0}, QPushButton#farBtn{0}"
    return f"""
QFrame#card, QFrame#strip, QFrame#readyBar[framed="true"] {{ background: {card}; border: 1px solid #4b5164;
    border-top-color: #7b8196; border-radius: 12px; }}
QFrame#row {{ background: rgba(40, 44, 58, 230); }}
QFrame#tile {{ background: {rings.format(CREAM, FUR, '#2a2832', 'rgba(48, 52, 69, 230)', 'rgba(24, 27, 37, 228)')};
    border: 1px solid #7b8196; border-radius: 14px; }}
QFrame#tile:hover {{ background: {rings.format('#fff6e2', LAMP, '#2a2832', 'rgba(64, 66, 82, 240)', 'rgba(38, 41, 54, 240)')};
    border-color: {LAMP}; }}
QFrame#tile:focus {{ border: 2px solid {LAMP}; }}
QFrame#tile[locked="true"] {{ background: {rings.format('#8d8c8e', '#5f6475', '#25242d', 'rgba(32, 35, 47, 215)', 'rgba(20, 22, 31, 212)')};
    border: 1px solid #4b5164; }}
QFrame#tile[locked="true"]:hover {{ border-color: {c['amber']}; }}
QFrame#tile[locked="true"]:focus {{ border: 2px solid {LAMP}; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border-color: {LAMP}; }}

/* логотип — морда: шерсть, кремовая бровь, тёмная маска со знаком, светлый подбородок */
QLabel#logo {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {FUR}, stop:0.13 {FUR}, stop:0.14 {CREAM}, stop:0.21 {CREAM},
    stop:0.22 {MASK}, stop:0.78 {MASK}, stop:0.79 {CREAM}, stop:1 #d9d3c6); color: {LAMP}; border-radius: 13px; font-size: 15pt; }}
QLabel#logo[len="2"] {{ font-size: 13pt; }}

QPushButton, QToolButton {{ background: rgba(50, 55, 71, 238); border-color: #656c82; }}
QPushButton:disabled, QToolButton:disabled {{ background: rgba(32, 35, 46, 225); }}
{main.format('')} {{ background: {lamp}; color: #261a08; border: 2px solid #ffe9c4; }}
{main.format(':hover')} {{ background: #ffdfa8; }}
{main.format(':pressed')} {{ background: #d9983e; }}
{main.format(':focus')} {{ border-color: {c['focus_ring']}; }}
QPushButton#start:disabled, QPushButton#farBtn:disabled {{ background: {c['start_dis_bg']}; color: {c['start_dis_text']};
    border-color: #5c503e; }}
QPushButton#farBtn[stop="true"] {{ background: {c['btn_bad']}; color: #ffffff; }}
QPushButton#farBtn[stop="true"]:hover {{ background: {c['bad_hover']}; }}
QPushButton#farBtn[stop="true"]:pressed {{ background: {c['bad_pressed']}; }}
QPushButton#action {{ border-color: #d9ad6a; }}
QPushButton#stop {{ background: rgba(70, 38, 42, 140); }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: #151821; }}
QTextEdit {{ background: rgba(13, 15, 21, 236); border: 1px solid #4b5164; border-top-color: #7b8196; border-radius: 12px; }}
QTableWidget {{ background: rgba(29, 32, 43, 235); }}
QHeaderView::section {{ background: #343949; }}
QHeaderView::section:horizontal {{ border-bottom: 2px solid {FUR}; }}
/* прогресс — хвост: кольца растут вместе с полосой */
QProgressBar {{ background: #151821; border: 1px solid #656c82; border-radius: 11px; }}
QProgressBar::chunk {{ background: qlineargradient(spread:repeat, x1:0, y1:0, x2:0.2, y2:0, stop:0 #6d748c, stop:0.48 #7a819a,
    stop:0.56 #33313d, stop:0.92 #33313d, stop:1 #6d748c); border-radius: 10px; }}
QCheckBox::indicator:checked {{ background: {LAMP}; border-color: #ffe9c4; }}
QCheckBox::indicator:checked:hover {{ background: #ffdfa8; }}
"""


def _capsule(p, x1, y1, r1, x2, y2, r2, color):
    """Две окружности и касательные к ним — из таких фигур собран и енот масс-пингера."""
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QPointF(x1, y1), r1, r1)
    p.drawEllipse(QPointF(x2, y2), r2, r2)
    d = math.hypot(x2 - x1, y2 - y1)
    if d > abs(r1 - r2):
        a, b = math.atan2(y2 - y1, x2 - x1), math.acos((r1 - r2) / d)
        p.drawPolygon(QPolygonF([QPointF(x1 + r1 * math.cos(a + b), y1 + r1 * math.sin(a + b)),
                                 QPointF(x2 + r2 * math.cos(a + b), y2 + r2 * math.sin(a + b)),
                                 QPointF(x2 + r2 * math.cos(a - b), y2 + r2 * math.sin(a - b)),
                                 QPointF(x1 + r1 * math.cos(a - b), y1 + r1 * math.sin(a - b))]))


def _raccoon(p, x, y, k):
    """Енот выглядывает из-за ветки: (x, y) — середина морды на ветке, k — масштаб (голова 10 единиц)."""
    p.save()
    p.translate(x, y)
    p.scale(k, k)
    for i, (tx, ty, r) in enumerate(((7.2, -1.4, 1.5), (9.3, -1.0, 1.75), (11.2, -.1, 1.9), (12.7, 1.5, 1.95), (13.4, 3.6, 1.8),
                                     (13.4, 5.6, 1.3))):
        _capsule(p, tx, ty, r, tx, ty + .3, r, MASK if i % 2 else FUR)
    _capsule(p, -3.5, -1.2, 3.2, 4.0, -1.2, 3.4, FAR)                                  # спина
    for s in (-1, 1):
        _capsule(p, s * 3.4, -8.4, 1.9, s * 4.4, -10.4, 1.1, FUR)                       # уши
        _capsule(p, s * 3.7, -8.9, 1.0, s * 4.2, -10.1, .55, MASK)
    _capsule(p, -1.8, -5.4, 4.2, 1.8, -5.4, 4.2, FUR)
    for s in (-1, 1):
        _capsule(p, s * 4.6, -4.2, 1.5, s * 6.6, -3.2, .5, FUR)                         # баки
        _capsule(p, s * 1.7, -7.7, .75, s * 4.9, -6.6, .65, CREAM)                      # брови
        _capsule(p, s * 2.2, -5.3, 1.6, s * 4.9, -4.2, 1.25, MASK)                      # маска
        _capsule(p, s * 2.45, -5.3, .82, s * 2.45, -5.3, .82, LAMP)                     # глаза ловят свет фонаря
        _capsule(p, s * 2.35, -5.3, .42, s * 2.35, -5.25, .42, "#16141c")
    _capsule(p, 0, -3.2, 1.75, 0, -2.2, 1.6, CREAM)
    _capsule(p, -.45, -3.6, .7, .45, -3.6, .7, MASK)
    for s in (-1, 1):
        _capsule(p, s * 5.4, -.5, 1.15, s * 6.4, .5, 1.0, MASK)                         # лапы на ветке
    p.restore()


def _fir(p, x, y, s, color):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    for i in range(5):
        top, low, half = y - s + i * s * .16, y - s + (i + 1) * s * .18 + s * .1, s * (.08 + i * .045)
        p.drawPolygon(QPolygonF([QPointF(x, top), QPointF(x + half, low), QPointF(x, low - s * .03), QPointF(x - half, low)]))


def _scene(p, w, h):
    veil(p, w, h, [(0, "#1b2130", 255), (0.5, "#262d40", 255), (0.85, "#333a4d", 255), (1, "#1a1d28", 255)])
    rnd = random.Random(5)
    for _ in range(int(w * h / 9000)):
        r = rnd.choice((.6, .8, 1.2))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(240, 236, 224, rnd.randrange(60, 190)))
        p.drawEllipse(QPointF(rnd.random() * w, rnd.random() * h * .6), r, r)
    if w >= 900:
        glow(p, w * .42, 46, 260, "#8e97b4", 80)
    # лес в три плана, между ними туман
    for y0, size, col in ((.80, .34, "#2b3245"), (.92, .42, "#20263a"), (1.04, .40, "#151924")):
        step = max(24, size * h * .17)
        x = -step
        while x < w + step:
            _fir(p, x + rnd.uniform(-.3, .3) * step, h * y0, h * size * rnd.uniform(.6, 1.05), col)
            x += step
        p.fillRect(QRectF(0, h * y0, w, h), QColor(col))
        veil(p, w, h, [(0, "#8b93a8", 0), (max(0, y0 - .25), "#8b93a8", 0), (min(1, y0), "#8b93a8", 26), (1, "#8b93a8", 8)])
    # фонарь за правым краем и светлячки
    glow(p, w * 1.0, h * .55, h * .5, "#ffb04d", 95)
    glow(p, 0, h * .95, h * .35, "#ffb04d", 45)
    for _ in range(int(w * h / 60000)):
        x, y = rnd.random() * w, h * rnd.uniform(.35, .98)
        glow(p, x, y, 9, LAMP, 130)
        p.setBrush(QColor("#ffe6b8"))
        p.drawEllipse(QPointF(x, y), 1.4, 1.4)


def _guest(p, w):
    """Луна, ветка и енот — в свободной части шапки, между названием и кнопками."""
    x = w * .42
    p.setPen(Qt.NoPen)
    g = QLinearGradient(0, 8, 0, 100)
    g.setColorAt(0, QColor("#f7f0dd"))
    g.setColorAt(1, QColor("#c9c4bb"))
    p.setBrush(g)
    p.drawEllipse(QPointF(x, 50), 41, 41)
    p.setBrush(QColor(150, 148, 150, 60))
    for dx, dy, r in ((-24, -10, 6), (26, 8, 7), (19, -20, 4)):
        p.drawEllipse(QPointF(x + dx, 50 + dy), r, r)
    _raccoon(p, x, 62, 4.6)
    branch = QPainterPath(QPointF(x - 130, 74))
    branch.cubicTo(x - 70, 60, x - 10, 70, x + 40, 65)
    branch.cubicTo(x + 80, 61, x + 110, 66, x + 150, 56)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#17151b"), 6, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(branch)
    p.setPen(QPen(QColor("#17151b"), 2.5, Qt.SolidLine, Qt.RoundCap))
    for x0, y0, x1, y1 in ((-95, 67, -118, 54), (100, 63, 128, 78), (75, 63, 92, 50)):
        p.drawLine(QPointF(x + x0, y0), QPointF(x + x1, y1))
    for s in (-1, 1):                                # пальцы поверх ветки
        for i in range(3):
            fx = x + s * 4.6 * (5.2 + i * .75)
            _capsule(p, fx, 63, 1.5, fx, 67, 1.4, "#4b4957")


def _tail_edge(p, w):
    """Верхняя кромка окна — полосатый хвост."""
    x, i = 0, 0
    while x < w:
        p.fillRect(QRectF(x, 0, 34, 6), QColor(FUR if i % 2 == 0 else MASK))
        x, i = x + 34, i + 1
    g = QLinearGradient(0, 0, 0, 6)
    g.setColorAt(0, QColor(255, 255, 255, 50))
    g.setColorAt(1, QColor(0, 0, 0, 90))
    p.fillRect(QRectF(0, 0, w, 6), g)


def _peek(p, w):
    """Три енота выглядывают из-за плиток: в свободном месте шапки между названием и кнопками."""
    path = asset("skins", "raccoon", "peek.png")
    img = QImage(path) if os.path.exists(path) else QImage()
    if img.isNull():
        return False
    h = 92
    pw = img.width() * h / img.height()
    x = 310 + max(0.0, (w - 550 - 310 - pw) / 2)     # слева название (~310), справа три кнопки (~550)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawImage(QRectF(x, 10, pw, h), img)
    return True


def backdrop(p, w, h, c):
    if photo(p, "raccoon", "bg.jpg", w, h):
        veil(p, w, h, [(0, c["bg"], 145), (0.35, c["bg"], 146), (1, c["bg"], 156)])
    else:
        _scene(p, w, h)
    _tail_edge(p, w)


def header(p, w, h, c):
    """Только стартовое окно: в шапках разделов на этом месте текст."""
    if w >= 900 and not _peek(p, w):
        _guest(p, w)
