"""«Мультик»: страница комикса — толстый чёрный контур, жёсткая тень, небо с каракулями. Светлая.

Жёсткая тень — толстые правая и нижняя рамки. Жёлтый, розовый и мятный — только заливка; акцент текста — фиолетовые
чернила: розовый сайта рядом с красным «ошибка» путается.
"""

import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF

from . import photo, veil

TITLE, DARK = "Мультик", False
FONT = "Nunito"                                      # как на сайте; заголовки — Pangolin
INK, PINK, YELLOW, MINT = "#1a1a1a", "#ff4f9a", "#ffd23f", "#5ee6b0"
COLORS = {
    "bg": "#bfeaff", "card": "#ffffff", "card2": "#fffbea", "border": "#1a1a1a",
    "text": "#1a1a1a", "muted": "#3d3a52", "caption": "#33333f",
    "cyan": "#5a2bc9", "violet": "#8a1fa0",
    "green": "#0b6b3c", "red": "#c3141d", "amber": "#944200",
    "on_accent": "#ffffff", "on_status": "#ffffff",
    "btn_ok": "#0e7d48", "btn_bad": "#d91f29",
    "stop_text": "#b5121b", "stop_border": "#1a1a1a", "stop_dis_text": "#b59aa0", "stop_dis_border": "#cfcfd8",
    "start_dis_bg": "#f1ecd6", "start_dis_text": "#77735f",
    "disabled": "#9a9aa8", "disabled_border": "#c4c4ce",
    "track": "#d5d5de", "ring_track": "#e9e9f0", "idle": "#8b8ba0", "info": "#3c3c4c",
    "chip_ok_bg": "#b8f5da", "chip_err_bg": "#ffd0d3", "chip_off_bg": "#eeeef3", "chip_warn_bg": "#ffe08a",
    "err_card_bg": "#fff0f0", "proc_bg": "#e6dcff",
    "selection": "#ffe173", "hover": "#fff1b8",
    "log_bg": "#ffffff", "log_ts": "#5b5b70",
    "bg_cyan": "#ddd0ff", "bg_green": "#a5f2d0", "bg_amber": "#ffdd70", "bg_red": "#ffc2c6", "bg_blue": "#cfeeff",
    "ring_from": "#1fc98a", "ring_to": "#ff4f9a",
    "accent_hover": "#6d3de0", "accent_pressed": "#431c9e", "stop_hover": "#ffd9dc",
    "chip_text_ok": "#07502c", "chip_text_warn": "#653000", "chip_text_err": "#98101a",
    "pressed": "#ffdc70", "hover_border": "#1a1a1a",
    "ok_hover": "#12945a", "ok_pressed": "#0a5f36", "bad_hover": "#e83a43", "bad_pressed": "#a81620",
    "stop_pressed": "#ffbfc4", "focus_ring": "#1a1a1a",
    "field_border": "#1a1a1a",
}


def qss(c):
    # рамка ровная: стык разной толщины на скруглении Qt рисует с зубцами
    panel = f"border: 3px solid {INK}"
    btn = sunk = f"border: 3px solid {INK}"
    main = "QPushButton#start{0}, QPushButton#resBtn[main=\"true\"]{0}, QPushButton#farBtn{0}"
    return f"""
/* панели комикса */
QFrame#card, QFrame#strip, QFrame#readyBar[framed="true"] {{ {panel}; border-radius: 16px; }}
QFrame#row {{ border-width: 2px; border-radius: 12px; }}
QFrame#tile {{ background: #ffffff; {panel}; border-radius: 18px; }}
QFrame#tile:hover {{ background: {c['hover']}; border-color: {INK}; }}
QFrame#tile:focus {{ {panel}; border-color: {c['cyan']}; }}
QFrame#tile[locked="true"] {{ background: #f1f1f5; {panel}; border-color: #6d6d7c; }}
QFrame#tile[locked="true"]:hover {{ background: #fff4d2; border-color: {c['amber']}; }}
QFrame#tile[locked="true"]:focus {{ border-color: {c['cyan']}; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border-color: {INK}; }}
QFrame#errCard {{ {panel}; border-color: {c['red']}; border-radius: 16px; }}

/* логотип — розовая наклейка, чипы — с контуром */
/* Pangolin — одно начертание: жирность 400, иначе Qt утолщает буквы сам */
QLabel#title, QLabel#tileTitle, QLabel#hero, QLabel#farStage {{ font-family: 'Pangolin'; font-weight: 400; }}
QLabel#tileTitle {{ font-size: 21pt; }}
QLabel#logo {{ background: #ff74af; color: {INK}; border: 3px solid {INK}; border-radius: 12px; }}
QLabel#chip {{ border: 2px solid {INK}; padding: 1px 8px; border-radius: 10px; }}
QLabel#chip[size="lg"] {{ padding: 4px 12px; }}

/* кнопки */
QPushButton, QToolButton {{ background: #ffffff; {btn}; border-radius: 12px; padding: 6px 13px; font-weight: 600; }}
QToolButton {{ padding: 4px 11px; }}
QPushButton:hover, QToolButton:hover {{ background: {MINT}; }}
QPushButton:pressed, QToolButton:pressed, QToolButton:open {{ background: #3fd39a; {sunk}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {c['cyan']}; }}
QPushButton:disabled, QToolButton:disabled {{ background: #f4f4f8; border-color: {c['disabled_border']}; }}
{main.format('')} {{ background: {YELLOW}; color: {INK}; {btn}; border-radius: 12px; }}
QPushButton#start {{ padding: 7px 15px; }}
{main.format(':hover')} {{ background: #ffe27a; }}
{main.format(':pressed')} {{ background: #f7bd16; {sunk}; }}
{main.format(':focus')} {{ border-color: {c['cyan']}; }}
QPushButton#start:disabled, QPushButton#farBtn:disabled {{ background: {c['start_dis_bg']}; color: {c['start_dis_text']};
    border-color: #b9b49c; }}
QPushButton#farBtn[stop="true"] {{ background: {c['btn_bad']}; color: #ffffff; }}
QPushButton#farBtn[stop="true"]:hover {{ background: {c['bad_hover']}; }}
QPushButton#farBtn[stop="true"]:pressed {{ background: {c['bad_pressed']}; }}
QPushButton#action {{ background: #d9f3ff; {btn}; border-radius: 12px; padding: 5px 9px; }}
QPushButton#action:hover {{ background: {MINT}; color: {INK}; }}
QPushButton#action:pressed {{ background: #3fd39a; color: {INK}; {sunk}; }}
QPushButton#action:focus {{ border-color: {c['cyan']}; }}
QPushButton#stop {{ background: #ffffff; {btn}; border-radius: 12px; padding: 8px 15px; }}
QPushButton#stop:pressed {{ {sunk}; }}
QPushButton#stop:disabled {{ background: #f4f4f8; border-color: {c['stop_dis_border']}; }}
QPushButton#good, QPushButton#bad {{ {btn}; border-radius: 12px; padding: 7px 15px; }}
QPushButton#good:pressed, QPushButton#bad:pressed {{ {sunk}; }}
QPushButton#good:focus, QPushButton#bad:focus {{ border-color: {c['cyan']}; }}
QPushButton#pick {{ padding: 4px 9px; border-radius: 10px; }}
QPushButton#pill, QToolButton#pill {{ padding: 4px 11px; border-radius: 13px; }}
QPushButton#small {{ padding: 7px 15px; border-radius: 12px; }}
QPushButton#resBtn {{ {btn}; padding: 8px 23px; }}

/* поля, журнал, прогресс */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: #ffffff; border: 2px solid {INK}; border-radius: 10px;
    padding: 5px 9px; }}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: {INK}; background: {c['card2']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QComboBox:on {{ border: 2px solid {c['cyan']}; }}
QTextEdit {{ {panel}; border-radius: 14px; }}
QTableWidget {{ border: 2px solid {INK}; gridline-color: #cfcfd8; }}
QHeaderView::section {{ background: {YELLOW}; color: {INK}; border-bottom: 2px solid {INK}; }}
QMenu, QToolTip, QComboBox QAbstractItemView {{ border: 2px solid {INK}; }}
QProgressBar {{ background: #ffffff; border: 2px solid {INK}; border-radius: 11px; min-height: 20px; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffb3d3, stop:0.28 #ffb3d3,
    stop:0.29 #ff7db3, stop:1 #ff7db3); border-right: 2px solid {INK}; border-radius: 8px; }}
QCheckBox::indicator {{ background: #ffffff; border: 2px solid {INK}; width: 30px; height: 14px; }}
QCheckBox::indicator:hover {{ background: {c['hover']}; border-color: {INK}; }}
QCheckBox::indicator:checked {{ background: {PINK}; border-color: {INK}; }}
QCheckBox::indicator:checked:hover {{ background: #ff77b1; }}
QCheckBox::indicator:focus {{ border-color: {c['cyan']}; }}
QScrollBar::handle {{ background: {PINK}; border: 1px solid {INK}; }}
"""


def _cloud(p, x, y, s, line=3.0):
    """Облако в один контур: s — полуширина."""
    path = QPainterPath()
    path.setFillRule(Qt.WindingFill)
    for dx, dy, rx, ry in ((0, 0, .42, .36), (-.42, .12, .34, .26), (.42, .10, .36, .28), (-.74, .24, .24, .16), (.78, .24, .22, .15)):
        path.addEllipse(QPointF(x + dx * s, y + dy * s), rx * s, ry * s)
    path.addRoundedRect(QRectF(x - .9 * s, y + .16 * s, 1.8 * s, .24 * s), .12 * s, .12 * s)
    path = path.simplified()
    p.setPen(QPen(QColor(INK), line, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(QColor("#d5f0ff"))
    p.drawPath(path)
    p.save()
    p.setClipPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#ffffff"))
    p.drawPath(path.translated(-.05 * s, -.08 * s))
    p.restore()
    p.setPen(QPen(QColor(INK), line))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)


_STAR = [(0, -20), (6, -7), (20, -5), (9, 5), (13, 19), (0, 11), (-13, 19), (-9, 5), (-20, -5), (-6, -7)]
_BOLT = [(6, -24), (-14, 6), (-2, 6), (-9, 25), (14, -4), (1, -4), (12, -24)]


def _doodle(p, kind):
    """Каракуля вокруг (0, 0), примерно 40×40."""
    if kind in ("star", "bolt"):
        p.setBrush(QColor(YELLOW if kind == "star" else PINK))
        p.drawPolygon(QPolygonF([QPointF(*q) for q in (_STAR if kind == "star" else _BOLT)]))
    elif kind == "ball":
        p.setBrush(QColor(MINT))
        p.drawEllipse(QPointF(0, 0), 13, 13)
        p.drawArc(QRectF(-8, -8, 14, 14), 100 * 16, 70 * 16)
    else:
        path = QPainterPath()
        if kind == "wave":
            path.moveTo(-26, 0)
            for i in range(4):
                path.quadTo(-20 + i * 13, -14 if i % 2 else 14, -13 + i * 13, 0)
        elif kind == "curl":
            path.moveTo(0, 0)
            path.cubicTo(8, -8, 14, 6, 2, 9)
            path.cubicTo(-14, 11, -16, -14, 2, -16)
            path.cubicTo(18, -17, 24, 2, 16, 14)
        else:                                        # плюсик
            path.moveTo(0, -9)
            path.lineTo(0, 9)
            path.moveTo(-9, 0)
            path.lineTo(9, 0)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)


def _scene(p, w, h):
    veil(p, w, h, [(0, "#8fd8ff", 255), (0.6, "#c4ecff", 255), (1, "#e2f7ff", 255)])
    # лучи из-за холмов
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 60))
    c, r = QPointF(w * 0.5, h * 1.02), (w + h)
    for i in range(0, 25, 2):
        ray = QPainterPath(c)
        ray.arcTo(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), i * 7.5 - 3.75, 7.5)
        ray.closeSubpath()
        p.drawPath(ray)
    # полутоновые точки: крупнее к верху
    p.setBrush(QColor(255, 255, 255, 105))
    step = 16
    for j in range(int(h * 0.55 / step) + 1):
        d = 4.6 * (1 - j * step / (h * 0.55))
        if d > 0.5:
            for i in range(int(w / step) + 2):
                p.drawEllipse(QPointF(i * step + (step / 2 if j % 2 else 0), j * step), d, d)
    # холмы с контуром
    for y0, amp, col, ph in ((0.90, 26, "#8ff0c6", 0), (0.955, 18, "#5ee6b0", 1)):
        path = QPainterPath(QPointF(-10, h + 10))
        path.lineTo(-10, h * y0)
        n = max(2, round(w / 420))
        for i in range(n):
            x0, x1 = w * i / n - 10, w * (i + 1) / n + 10
            path.quadTo((x0 + x1) / 2 + ph * 60, h * y0 - amp * 2.4, x1, h * y0 + (8 if (i + ph) % 2 else -8))
        path.lineTo(w + 10, h + 10)
        path.closeSubpath()
        p.setPen(QPen(QColor(INK), 3))
        p.setBrush(QColor(col))
        p.drawPath(path)


def backdrop(p, w, h, c):
    if photo(p, "cartoon", "bg.jpg", w, h):
        veil(p, w, h, [(0, "#d8f3ff", 130), (1, "#d8f3ff", 155)])
        veil(p, w, h, [(0, "#d8f3ff", 130), (0.45, "#d8f3ff", 0)], horizontal=True)      # слева — название и строка обновлений
        return
    _scene(p, w, h)
    if w < 700:                                      # диалог: только небо, чтобы не мешать подписям
        return
    _cloud(p, w * 0.42, 46, 62)
    _cloud(p, w * 0.525, 74, 34, 2.5)
    _cloud(p, w * 0.985, h * 0.48, 90)
    _cloud(p, w * 0.0, h * 0.50, 70)
    # каракули по сетке со сдвигом: одинаковые при каждой перерисовке
    rnd = random.Random(7)
    kinds = ("star", "wave", "bolt", "curl", "plus", "ball")
    cell = 150
    for j in range(int(h / cell) + 1):
        for i in range(int(w / cell) + 1):
            x, y = (i + 0.2 + 0.6 * rnd.random()) * cell, (j + 0.2 + 0.6 * rnd.random()) * cell
            turn, size, kind = rnd.uniform(-25, 25), rnd.uniform(0.7, 1.1), kinds[(i * 2 + j * 3 + rnd.randrange(2)) % 6]
            if (y < 100 and x < w * 0.6) or (y > h - 70 and x < w * 0.4):      # под названием и строкой внизу пусто
                continue
            p.save()
            p.setOpacity(0.75)
            p.translate(x, y)
            p.rotate(turn)
            p.scale(size, size)
            p.setPen(QPen(QColor(INK), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            _doodle(p, kind)
            p.restore()
