"""«Новый год»: морозная ночь — звёзды, снег, гирлянда под верхним краем, иней на карточках, золото в деталях.

Красный сайта оставлен логотипу и гирлянде: главная кнопка — золотая, иначе «Старт» сливается с «Браком» и «Стоп»,
а «идёт» — ледяной, не красный.
"""

import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QPolygonF

from . import glow, photo, veil

TITLE, DARK = "Новый год", True
GOLD, RED = "#f2c14e", "#e23b4b"
COLORS = {
    "bg": "#0a1430", "card": "#121f42", "card2": "#182850", "border": "#39527f",
    "text": "#eef4ff", "muted": "#adbfe1", "caption": "#c6d6f5",
    "cyan": "#b5e0ff", "violet": "#a99bf5",
    "green": "#4fd98c", "red": "#ff8069", "amber": "#f5b83d",
    "on_accent": "#0a1a36", "on_status": "#ffffff",
    "btn_ok": "#1c7a49", "btn_bad": "#c22a3a",
    "stop_text": "#ffc0b5", "stop_border": "#9c4248", "stop_dis_text": "#67506a", "stop_dis_border": "#33335a",
    "start_dis_bg": "#4b4430", "start_dis_text": "#a89a70",
    "disabled": "#5b6f9a", "disabled_border": "#24365f",
    "track": "#3a5590", "ring_track": "#1d2f5c", "idle": "#5d739f", "info": "#a9b3c6",
    "chip_ok_bg": "#113a35", "chip_err_bg": "#48202f", "chip_off_bg": "#1a2a52", "chip_warn_bg": "#46371c",
    "err_card_bg": "#2f1930", "proc_bg": "#1f3d66",
    "selection": "#5a2a4c", "hover": "#24386c",
    "log_bg": "#081029", "log_ts": "#93a9d2",
    "bg_cyan": "#1b3a63", "bg_green": "#0f4534", "bg_amber": "#54400f", "bg_red": "#5c1826", "bg_blue": "#182850",
    "ring_from": "#2fae6b", "ring_to": "#f2c14e",
    "accent_hover": "#d6eeff", "accent_pressed": "#8cc4ec", "stop_hover": "#4a2036",
    "chip_text_ok": "#97efbf", "chip_text_warn": "#fbd886", "chip_text_err": "#ffbcb0",
    "pressed": "#0e1a3a", "hover_border": "#b9daff",
    "ok_hover": "#229058", "ok_pressed": "#145a35", "bad_hover": "#dc3c4c", "bad_pressed": "#931c2a",
    "stop_pressed": "#5a263c", "focus_ring": "#ffffff",
    "field_border": "#7f9acb",
}


def qss(c):
    gold = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffe08a, stop:0.5 #f2c14e, stop:1 #dfa52c)"
    # иней: белёсый верх карточки тает книзу; у плиток — снежная шапка
    frost = "qlineargradient(x1:0, y1:0, x2:0.12, y2:1, stop:0 rgba(58, 86, 140, 226), stop:0.22 rgba(22, 37, 76, 220)," \
            " stop:1 rgba(14, 25, 56, 226))"
    snow = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {0}, stop:0.017 {0}, stop:0.032 rgba(120, 156, 210, 225)," \
           " stop:0.07 rgba(48, 74, 126, 222), stop:0.25 {1}, stop:1 {2})"
    main = "QPushButton#start{0}, QPushButton#resBtn[main=\"true\"]{0}, QPushButton#farBtn{0}"
    return f"""
QFrame#card, QFrame#strip, QFrame#readyBar[framed="true"] {{ background: {frost}; border: 1px solid #5f7db3;
    border-top-color: #d7eaff; border-radius: 14px; }}
QFrame#row {{ background: rgba(28, 46, 92, 225); border-radius: 12px; }}
QFrame#tile {{ background: {snow.format('#f2f8ff', 'rgba(22, 37, 76, 222)', 'rgba(14, 25, 56, 228)')}; border: 1px solid #8fb2e6;
    border-radius: 16px; }}
QFrame#tile:hover {{ background: {snow.format('#ffffff', 'rgba(40, 62, 116, 236)', 'rgba(26, 42, 86, 236)')};
    border-color: {GOLD}; }}
QFrame#tile:focus {{ border: 2px solid {GOLD}; }}
QFrame#tile[locked="true"] {{ background: {snow.format('rgba(170, 194, 232, 235)', 'rgba(17, 29, 62, 205)', 'rgba(12, 21, 48, 212)')};
    border: 1px solid #48639a; }}
QFrame#tile[locked="true"]:hover {{ border-color: {c['amber']}; }}
QFrame#tile[locked="true"]:focus {{ border: 2px solid {GOLD}; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border-color: {GOLD}; }}

/* логотип — ёлочный шар: красный с бликом и золотым ободком */
QLabel#logo {{ background: qradialgradient(cx:0.5, cy:0.5, radius:0.62, fx:0.3, fy:0.22, stop:0 #f4808b, stop:0.25 #c92c3d,
    stop:1 #8d1423); color: #ffffff; border: 2px solid {GOLD}; border-radius: 20px; font-size: 15pt; }}
QLabel#logo[len="2"] {{ font-size: 12pt; }}
QFrame#tile QLabel#logo {{ border-radius: 24px; }}
QLabel#chip {{ border-radius: 12px; }}

/* кнопки: морозное стекло, главная — золото */
QPushButton, QToolButton {{ background: rgba(34, 54, 104, 235); border-color: #6885b8; border-radius: 12px; }}
QPushButton:disabled, QToolButton:disabled {{ background: rgba(20, 34, 70, 220); }}
{main.format('')} {{ background: {gold}; color: #2a1c00; border: 2px solid #fff0c2; border-radius: 12px; }}
{main.format(':hover')} {{ background: #ffe08a; }}
{main.format(':pressed')} {{ background: #d09a2a; }}
{main.format(':focus')} {{ border-color: {c['focus_ring']}; }}
QPushButton#start:disabled, QPushButton#farBtn:disabled {{ background: {c['start_dis_bg']}; color: {c['start_dis_text']};
    border-color: #5f5638; }}
QPushButton#farBtn[stop="true"] {{ background: {c['btn_bad']}; color: #ffffff; }}
QPushButton#farBtn[stop="true"]:hover {{ background: {c['bad_hover']}; }}
QPushButton#farBtn[stop="true"]:pressed {{ background: {c['bad_pressed']}; }}
QPushButton#action {{ background: {c['bg_cyan']}; border-color: #8fc4ee; border-radius: 12px; }}
QPushButton#stop {{ background: rgba(74, 32, 54, 130); border-radius: 12px; }}
QPushButton#good, QPushButton#bad {{ border-radius: 12px; }}
QPushButton#small {{ border-radius: 12px; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: #0d1838; border-radius: 10px; }}
QTextEdit {{ background: rgba(8, 16, 41, 236); border: 1px solid #5f7db3; border-top-color: #d7eaff; border-radius: 14px; }}
QTableWidget {{ background: rgba(18, 31, 66, 235); }}
QHeaderView::section {{ background: #20345f; }}
QHeaderView::section:horizontal {{ border-bottom: 2px solid {GOLD}; }}
/* прогресс — леденец: косые полосы */
QProgressBar {{ background: #0d1838; border: 1px solid #6885b8; border-radius: 11px; }}
QProgressBar::chunk {{ background: qlineargradient(spread:repeat, x1:0, y1:0, x2:0.10, y2:0.010, stop:0 #2c6a9e, stop:0.5 #2c6a9e,
    stop:0.501 #3f82b8, stop:1 #3f82b8); border-radius: 10px; }}
QCheckBox::indicator:checked {{ background: {GOLD}; border-color: #fff0c2; }}
QCheckBox::indicator:checked:hover {{ background: #ffe08a; }}
"""


def _fir(p, x, y, s, color, snow):
    """Ёлка: низ в (x, y), высота s. Снег — та же ёлка светлее, из-под тёмной видна только кромка лап."""
    p.setPen(Qt.NoPen)
    for dy, col in ((-3.5, snow), (0, color)):
        p.setBrush(QColor(col))
        for i in range(5):
            top, low, half = y + dy - s + i * s * .16, y + dy - s + (i + 1) * s * .18 + s * .1, s * (.08 + i * .045)
            p.drawPolygon(QPolygonF([QPointF(x, top), QPointF(x + half, low), QPointF(x, low - s * .03), QPointF(x - half, low)]))


def _scene(p, w, h):
    veil(p, w, h, [(0, "#122354", 255), (0.45, "#0c1a40", 255), (1, "#16306a", 255)])
    glow(p, w * 0.49, h * 0.05, max(w, h) * 0.45, "#3a62b4", 95)
    rnd = random.Random(24)
    for _ in range(int(w * h / 6500)):               # звёзды
        r = rnd.choice((.7, .9, 1.1, 1.6))
        x, y, a = rnd.random() * w, rnd.random() * h * .8, rnd.randrange(90, 230)
        p.setBrush(QColor(225, 236, 255, a // 3 if y < 90 and x < w * .34 else a))
        p.drawEllipse(QPointF(x, y), r, r)
    if w >= 900:                                     # луна в свободной части шапки
        glow(p, w * .515, 62, 100, "#dce9ff", 120)
        p.setBrush(QColor("#eaf2ff"))
        p.drawEllipse(QPointF(w * .515, 62), 25, 25)
        p.setBrush(QColor(168, 190, 226, 120))
        for dx, dy, r in ((-8, -6, 5), (7, 4, 6.5), (-5, 11, 3.5), (10, -11, 3)):
            p.drawEllipse(QPointF(w * .515 + dx, 62 + dy), r, r)
    # дальний лес и сугробы
    for y0, size, col, snow in ((.87, .30, "#17316a", "#2d4f92"), (.95, .34, "#0e2149", "#4c6ead")):
        step = max(22, size * h * .20)
        for i in range(-1, int(w / step) + 2):
            _fir(p, (i + rnd.uniform(-.3, .3)) * step, h * y0, h * size * rnd.uniform(.55, 1.05), col, snow)
    for y0, amp, top, low in ((.90, 24, "#41619e", "#1f396d"), (.965, 14, "#45689f", "#213d74")):
        path = QPainterPath(QPointF(0, h + 4))
        path.lineTo(0, h * y0)
        path.cubicTo(w * .22, h * y0 - amp * 2, w * .34, h * y0 + amp * 1.4, w * .56, h * y0)
        path.cubicTo(w * .72, h * y0 - amp * 1.4, w * .86, h * y0 - amp, w, h * y0 + amp * .5)
        path.lineTo(w, h + 4)
        path.closeSubpath()
        g = QLinearGradient(0, h * y0 - amp, 0, h * y0 + amp * 3)
        g.setColorAt(0, QColor(top))
        g.setColorAt(.35, QColor(low))
        g.setColorAt(1, QColor("#1b3468"))
        p.setBrush(g)
        p.drawPath(path)


def _snow(p, w, h):
    rnd = random.Random(31)
    p.setPen(Qt.NoPen)
    for _ in range(int(w * h / 5200)):
        r, a, x, y = rnd.uniform(.9, 3.0), rnd.uniform(90, 210), rnd.random() * w, rnd.random() * h
        if (y < 90 or y > h - 60) and x < w * .34:   # под названием и строкой внизу — чисто
            continue
        p.setBrush(QColor(255, 255, 255, int(a / max(1, r * .75))))
        p.drawEllipse(QPointF(x, y), r, r)


def _garland(p, w):
    """Провод с огоньками вдоль верхнего края; шаг ровный при любой ширине."""
    n = max(3, round(w / 210))
    span, sag = w / n, 9
    wire = QPainterPath(QPointF(0, 1))
    for i in range(n):
        wire.quadTo((i + .5) * span, 1 + 2 * sag, (i + 1) * span, 1)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#2f6b4c"), 2))
    p.drawPath(wire)
    colors, k = (RED, GOLD, "#45cf85", "#63b4ff"), 0
    for i in range(n):
        for t in (.1, .3, .5, .7, .9):
            x, y = (i + t) * span, 1 + 4 * sag * t * (1 - t)
            col = colors[k % 4]
            k += 1
            glow(p, x, y + 7, 17, col, 120)
            p.setBrush(QColor("#2a3a5c"))
            p.drawRect(QRectF(x - 1.8, y, 3.6, 3))
            p.setBrush(QColor(col))
            p.drawEllipse(QPointF(x, y + 7), 3.4, 5)
            p.setBrush(QColor(255, 255, 255, 170))
            p.drawEllipse(QPointF(x - 1, y + 5.5), 1, 1.6)


def backdrop(p, w, h, c):
    if photo(p, "newyear", "bg.jpg", w, h):
        veil(p, w, h, [(0, c["bg"], 110), (0.5, c["bg"], 135), (1, c["bg"], 175)])
        veil(p, w, h, [(0, c["bg"], 90), (0.45, c["bg"], 0)], horizontal=True)      # слева — название и строка обновлений
    else:
        _scene(p, w, h)
        _snow(p, w, h)
    if w < 700:                                      # в диалоге подписи выше — приглушить небо
        veil(p, w, h, [(0, c["bg"], 110), (1, c["bg"], 60)])
    else:                                            # в диалоге лампочки ложатся на первую строку
        _garland(p, w)
