"""«Печатная плата» — зелёная маска, медные дорожки, золочёные площадки, белая шелкография, светодиоды."""

import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPen, QPolygonF, QRadialGradient

from . import photo, veil

TITLE, DARK = "Печатная плата", True
COLORS = {
    "bg": "#04231a", "card": "#062b1f", "card2": "#083525", "border": "#4e5a32",
    "text": "#eef5ef", "muted": "#9ac4ab", "caption": "#e0c98c", "cyan": "#eed28e", "violet": "#9fb4e8",
    "green": "#6cf08a", "red": "#ff7c6c", "amber": "#ff9a2e", "on_accent": "#1d1300", "on_status": "#ffffff",
    "btn_ok": "#0f7a3c", "btn_bad": "#ad2d20",
    "stop_text": "#ffc4bd", "stop_border": "#a05d4f", "stop_dis_text": "#564538", "stop_dis_border": "#2e382b",
    "start_dis_bg": "#3e533a", "start_dis_text": "#969364", "disabled": "#4d7462", "disabled_border": "#2a4228",
    "track": "#325949", "ring_track": "#244a3b", "idle": "#49705e", "info": "#c0daca",
    "chip_ok_bg": "#0f4a2a", "chip_err_bg": "#4a1a13", "chip_off_bg": "#12372a", "chip_warn_bg": "#43300a",
    "err_card_bg": "#2c110c", "proc_bg": "#2c3414", "selection": "#3b5a2a", "hover": "#0f4a34",
    "log_bg": "#02140e", "log_ts": "#9ac4ab",
    "bg_cyan": "#334631", "bg_green": "#0e5430", "bg_amber": "#503c0e", "bg_red": "#541a14", "bg_blue": "#1c4234",
    "ring_from": "#d6a440", "ring_to": "#7dff9a",
    "accent_hover": "#f8e3b0", "accent_pressed": "#c2923a", "stop_hover": "#421812",
    "chip_text_ok": "#9ff5b3", "chip_text_warn": "#ffbd77", "chip_text_err": "#ffb7ae",
    "pressed": "#05261c", "hover_border": "#86875c",
    "ok_hover": "#20834a", "ok_pressed": "#0b5c2d", "bad_hover": "#b33c30", "bad_pressed": "#822218",
    "stop_pressed": "#56201a", "focus_ring": "#faf2dd", "field_border": "#759e88",
}


def qss(c):
    gold = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 %s, stop:0.55 %s, stop:1 %s)"
    return f"""
/* углы */
QFrame#card, QFrame#row, QFrame#tile, QFrame#strip, QFrame#errCard, QFrame#readyBar[framed="true"], QLabel#logo, QLabel#chip,
QLabel#chip[size="lg"], QPushButton, QPushButton#start, QPushButton#action, QPushButton#stop, QPushButton#good, QPushButton#bad,
QPushButton#pick, QPushButton#pill, QPushButton#small, QPushButton#winbtn, QPushButton#winclose, QPushButton#resBtn,
QPushButton#farBtn, QToolButton, QToolButton#pill, QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QMenu, QMenu::item,
QComboBox QAbstractItemView, QComboBox QAbstractItemView::item, QTextEdit, QTableWidget, QToolTip, QProgressBar,
QProgressBar::chunk, QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ border-radius: 3px; }}
/* карточка — окно в маске, кромка медная */
QFrame#card, QFrame#strip, QFrame#readyBar[framed="true"] {{ background: #e0{c['card'][1:]}; border: 1px solid #6ed8b25a; }}
QFrame#tile, QFrame#tile[locked="true"] {{ background: #dc{c['card'][1:]}; border: 2px solid #96d8b25a; }}
QFrame#tile[locked="true"] {{ border: 2px dotted #78d8b25a; }}
QFrame#tile:hover {{ background: #f0{c['card2'][1:]}; border-color: {c['cyan']}; }}
QFrame#tile[locked="true"]:hover {{ background: #f0{c['card2'][1:]}; border-color: {c['amber']}; }}
QFrame#tile:focus {{ border: 2px solid {c['accent_hover']}; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border-color: {c['cyan']}; }}

/* маркировка шелкографией; монограмма — корпус микросхемы с ключом-точкой */
QLabel#hero, QLabel#title, QLabel#tileTitle, QLabel#stageBig, QLabel#tileCount, QLabel#stripValue {{ font-family: 'JetBrains Mono'; }}
QLabel#tileTitle {{ letter-spacing: -0.5px; }}
QLabel#logo {{ background: qradialgradient(cx:0.16, cy:0.16, radius:0.07, fx:0.16, fy:0.16, stop:0 #b8c8bc, stop:0.8 #b8c8bc,
             stop:1 #121715); color: {c['accent_hover']}; border: 2px solid {c['accent_pressed']}; font-family: 'JetBrains Mono'; }}

/* кнопки: основная — золочёная площадка, остальные — контур меди */
QPushButton#start, QPushButton#farBtn {{ background: {gold % ('#f2cd72', '#d9a846', '#bd8b2e')}; }}
QPushButton#start:hover, QPushButton#farBtn:hover {{ background: {gold % ('#fbe19a', '#edc264', '#d09c3c')}; }}
QPushButton#start:pressed, QPushButton#farBtn:pressed {{ background: {c['accent_pressed']}; }}
QPushButton#start:disabled, QPushButton#farBtn:disabled {{ background: {c['start_dis_bg']}; }}
QPushButton#farBtn[stop="true"] {{ background: {c['btn_bad']}; }}
QPushButton#farBtn[stop="true"]:hover {{ background: {c['bad_hover']}; }}
QProgressBar::chunk {{ background: #7d5c1a; border-right: 4px solid {c['chip_text_ok']}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {c['log_bg']}; }}
QComboBox[tone="warn"] {{ background: {c['chip_warn_bg']}; }}
QTableWidget {{ gridline-color: {c['disabled_border']}; }}
QHeaderView::section:horizontal {{ border-bottom: 2px solid {c['accent_pressed']}; }}
"""


CELL = 14                                            # шаг сетки трассировки, px
DIRS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))


def _board(p, w, h):
    """Плата: посадочные места микросхем и резисторов, между ними — дорожки под 45° с переходными отверстиями."""
    rnd = random.Random(52)                          # рисунок всегда один и тот же
    nx, ny = int(w // CELL) + 2, int(h // CELL) + 2
    busy = set()
    pad, silk = QColor(216, 178, 90, 120), QColor(232, 241, 234, 60)
    font = QFont("JetBrains Mono")
    font.setPixelSize(10)
    p.setFont(font)
    for i in range(max(1, nx * ny // 260)):          # посадочные места
        x, y = rnd.randrange(nx), rnd.randrange(ny)
        chip = i % 3 == 0
        cw, ch = (rnd.choice((6, 8)), 5) if chip else (3, 2)
        cells = {(a, b) for a in range(x - 1, x + cw + 1) for b in range(y - 1, y + ch + 1)}
        if cells & busy or (x * CELL < 330 and not 110 < y * CELL < h - 90):      # под названием и строкой внизу — чисто
            continue
        busy |= cells
        X, Y, W, H = x * CELL, y * CELL, cw * CELL, ch * CELL
        p.setPen(Qt.NoPen)
        p.setBrush(pad)
        if chip:
            for k in range(cw * 2 - 1):
                for yy in (Y, Y + H - 11):
                    p.drawRoundedRect(QRectF(X + 5 + k * CELL / 2, yy, 4, 11), 1, 1)
        else:
            p.drawRoundedRect(QRectF(X + 4, Y + 6, 10, 16), 1.5, 1.5)
            p.drawRoundedRect(QRectF(X + W - 14, Y + 6, 10, 16), 1.5, 1.5)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(silk, 1))
        p.drawRect(QRectF(X + 2, Y + 14, W - 4, H - 28) if chip else QRectF(X, Y + 2, W, H - 4))
        if chip:
            p.drawEllipse(QPointF(X + 9, Y + 21), 2, 2)
            p.drawText(QPointF(X + 18, Y + H / 2 + 4), f"U{i // 3 + 1}")
    for n in range(nx * ny // 9):                    # дорожки: идут, пока свободно, поворот только на 45°
        cell = (rnd.randrange(nx), rnd.randrange(ny))
        if cell in busy:
            continue
        d, path = rnd.randrange(0, 8, 2), [cell]
        own = {cell}
        for _ in range(rnd.randrange(8, 46)):
            turn = d if rnd.random() < 0.86 else (d + rnd.choice((-1, 1))) % 8
            for t in (turn, (d + 1) % 8, (d - 1) % 8):
                nxt = (path[-1][0] + DIRS[t][0], path[-1][1] + DIRS[t][1])
                cross = t % 2 and ((path[-1][0], nxt[1]) in busy and (nxt[0], path[-1][1]) in busy)
                if nxt not in busy and nxt not in own and not cross and -2 < nxt[0] <= nx and -2 < nxt[1] <= ny:
                    break
            else:
                break
            d = t
            path.append(nxt)
            own.add(nxt)
        if len(path) < 4:
            continue
        busy |= own
        top = n % 5 < 2                              # верхний слой — медь под маской, нижний — тусклый
        color = QColor(201, 160, 70, 95) if top else QColor(22, 108, 70, 150)
        pts = [QPointF(a * CELL, b * CELL) for a, b in path]
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(color, 3 if n % 3 else 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF(pts))
        p.setPen(QPen(QColor(216, 178, 90, 140) if top else QColor(36, 130, 86, 190), 2))
        p.setBrush(QColor("#03190f"))
        for q in (pts[0], pts[-1]):
            p.drawEllipse(q, 3.6, 3.6)


def backdrop(p, w, h, c):
    if photo(p, "pcb", "bg.jpg", w, h):
        veil(p, w, h, [(0, c["bg"], 140), (0.5, c["bg"], 90), (1, c["bg"], 130)])
        veil(p, w, h, [(0, c["bg"], 120), (0.35, c["bg"], 0), (1, c["bg"], 0)], horizontal=True)     # слева — подписи
    else:
        _board(p, w, h)
        veil(p, w, h, [(0, c["bg"], 150), (0.1, c["bg"], 130), (0.25, c["bg"], 60), (0.9, c["bg"], 70), (1, c["bg"], 130)])
    g = QRadialGradient(w * 0.15, 0, w * 0.7)        # блик лака
    g.setColorAt(0, QColor(70, 180, 110, 46))
    g.setColorAt(1, QColor(70, 180, 110, 0))
    p.fillRect(QRectF(0, 0, w, h), g)
