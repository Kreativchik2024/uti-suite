"""«Тёмный рыцарь»: холодная сталь ночного Готэма, фиолетовые кнопки и ядовито-зелёная кромка.

Зелёный — только «готово» и фокус: «идёт» на нём не отличить от итога, поэтому акцент текста — светло-фиолетовый.
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QRadialGradient

from . import photo, veil

TITLE, DARK = "Тёмный рыцарь", True
COLORS = {
    "bg": "#07090d", "card": "#0f131a", "card2": "#161b25", "border": "#2c3442",
    "text": "#e6e9ef", "muted": "#98a2b4", "caption": "#b3bccb",
    "cyan": "#b794f4", "violet": "#9152dd",
    "green": "#8fd14f", "red": "#ff6359", "amber": "#f0b23e",
    "on_accent": "#150a24", "on_status": "#ffffff",
    "btn_ok": "#3f7a16", "btn_bad": "#b3261e",
    "stop_text": "#ffb3ad", "stop_border": "#8c2a24", "stop_dis_text": "#5c3a3a", "stop_dis_border": "#33201f",
    "start_dis_bg": "#2a1d40", "start_dis_text": "#8674a3",
    "disabled": "#566072", "disabled_border": "#1e242f",
    "track": "#39405a", "ring_track": "#1d222e", "idle": "#4a5365", "info": "#b0b9c8",
    "chip_ok_bg": "#1b2a0e", "chip_err_bg": "#341311", "chip_off_bg": "#171c26", "chip_warn_bg": "#33260a",
    "err_card_bg": "#210f10", "proc_bg": "#22163a",
    "selection": "#3d2468", "hover": "#281e3a",
    "log_bg": "#05070a", "log_ts": "#8b95a7",
    "bg_cyan": "#24163d", "bg_green": "#1d3309", "bg_amber": "#3d2c08", "bg_red": "#430f0c", "bg_blue": "#1a2130",
    "ring_from": "#7cb82f", "ring_to": "#7b3fc4",
    "accent_hover": "#cbb0fa", "accent_pressed": "#9f78e0", "stop_hover": "#3a1513",
    "chip_text_ok": "#b5e87c", "chip_text_warn": "#f7cf7a", "chip_text_err": "#ffaca6",
    "pressed": "#0b0e14", "hover_border": "#7b3fc4",
    "ok_hover": "#4c8f1c", "ok_pressed": "#315f11", "bad_hover": "#cf332a", "bad_pressed": "#8c1c16",
    "stop_pressed": "#4d1a17", "focus_ring": "#c9f06b",
    "field_border": "#667188",
}


def qss(c):
    steel = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b4556, stop:1 #1c222d)"
    joker = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #8a4ad6, stop:1 #5f2aa3)"
    joker_hot = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #9450e0, stop:1 #6d33b6)"
    card = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(27, 33, 45, 226), stop:0.12 rgba(13, 17, 24, 222)," \
           " stop:1 rgba(10, 13, 19, 232))"
    main = "QPushButton#start, QPushButton#farBtn, QPushButton#resBtn[main=\"true\"]"
    return f"""
/* карточки — гранёная сталь: углы почти прямые, сверху блик, у плиток — фиолетовая кромка плаща */
QFrame#card, QFrame#strip, QFrame#readyBar[framed="true"] {{ background: {card}; border: 1px solid #333c4b;
    border-top-color: #566176; border-radius: 4px; }}
QFrame#row {{ background: rgba(22, 27, 37, 235); border-radius: 3px; }}
QFrame#tile {{ background: {card}; border: 1px solid #333c4b; border-top: 3px solid #7b3fc4; border-radius: 4px; }}
QFrame#tile:hover {{ background: rgba(34, 25, 52, 236); border-color: #9152dd; border-top-color: {c['green']}; }}
QFrame#tile:focus {{ border: 2px solid {c['focus_ring']}; }}
QFrame#tile[locked="true"] {{ background: rgba(10, 13, 19, 205); border: 1px dashed #3a4252; border-top: 3px solid #39304d; }}
QFrame#tile[locked="true"]:hover {{ border-color: {c['amber']}; }}
QFrame#tile[locked="true"]:focus {{ border: 2px solid {c['focus_ring']}; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border-color: {c['green']}; }}
QFrame#errCard {{ border-radius: 4px; border-left: 4px solid {c['red']}; }}

/* заголовки — рублено и вразрядку; логотип — стальная пластина с зелёным знаком */
QLabel#hero, QLabel#title {{ letter-spacing: 1px; }}
QLabel#logo {{ background: {steel}; color: #b9ec52; border: 1px solid #7b3fc4; border-bottom: 3px solid #7b3fc4;
    border-radius: 4px; }}
QLabel#chip {{ border-radius: 3px; }}

/* кнопки: главные — фиолетовый сюртук, остальные — сталь */
QPushButton, QToolButton {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #232a37, stop:1 #141922);
    border-color: #3b4557; border-radius: 4px; }}
QPushButton:hover, QToolButton:hover {{ background: {c['hover']}; border-color: {c['hover_border']}; }}
QPushButton:pressed, QToolButton:pressed, QToolButton:open {{ background: {c['pressed']}; border-color: {c['cyan']}; }}
QPushButton:disabled, QToolButton:disabled {{ background: #12161e; border-color: {c['disabled_border']}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {c['cyan']}; }}
{main} {{ background: {joker}; color: #ffffff; border: 2px solid #a679e6; border-radius: 4px; }}
QPushButton#start:hover, QPushButton#farBtn:hover, QPushButton#resBtn[main="true"]:hover {{ background: {joker_hot};
    border-color: {c['green']}; }}
QPushButton#start:pressed, QPushButton#farBtn:pressed, QPushButton#resBtn[main="true"]:pressed {{ background: #4c2186; }}
QPushButton#start:focus, QPushButton#farBtn:focus, QPushButton#resBtn[main="true"]:focus {{ border-color: {c['focus_ring']}; }}
QPushButton#start:disabled, QPushButton#farBtn:disabled {{ background: {c['start_dis_bg']}; color: {c['start_dis_text']};
    border-color: #3b2a58; }}
QPushButton#farBtn[stop="true"] {{ background: {c['btn_bad']}; border-color: {c['red']}; }}
QPushButton#farBtn[stop="true"]:hover {{ background: {c['bad_hover']}; }}
QPushButton#farBtn[stop="true"]:pressed {{ background: {c['bad_pressed']}; }}
QPushButton#action {{ background: {c['bg_cyan']}; border-color: {c['violet']}; border-radius: 4px; }}
QPushButton#action:hover {{ background: #5f2aa3; color: #ffffff; border-color: {c['green']}; }}
QPushButton#action:pressed {{ background: #4c2186; color: #ffffff; }}
QPushButton#action:focus {{ border-color: {c['focus_ring']}; }}
QPushButton#action:disabled {{ background: {c['card2']}; border-color: {c['field_border']}; }}
QPushButton#stop {{ background: rgba(58, 21, 19, 120); border-color: {c['stop_border']}; border-radius: 4px; }}
QPushButton#stop:hover {{ background: {c['stop_hover']}; }}
QPushButton#stop:pressed {{ background: {c['stop_pressed']}; }}
QPushButton#stop:focus {{ border-color: {c['red']}; }}
QPushButton#stop:disabled {{ background: {c['card2']}; border-color: {c['stop_dis_border']}; }}
QPushButton#good {{ background: {c['btn_ok']}; border: 2px solid #5fa326; border-radius: 4px; }}
QPushButton#good:hover {{ background: {c['ok_hover']}; }}
QPushButton#good:pressed {{ background: {c['ok_pressed']}; }}
QPushButton#bad {{ background: {c['btn_bad']}; border: 2px solid #dd4a41; border-radius: 4px; }}
QPushButton#bad:hover {{ background: {c['bad_hover']}; }}
QPushButton#bad:pressed {{ background: {c['bad_pressed']}; }}
QPushButton#good:focus, QPushButton#bad:focus {{ border-color: {c['focus_ring']}; }}
QPushButton#good:disabled, QPushButton#bad:disabled {{ background: {c['card2']}; border-color: {c['disabled_border']}; }}
QPushButton#winbtn:hover {{ background: {c['hover']}; }}
QPushButton#winclose:hover {{ background: {c['btn_bad']}; }}
QPushButton#pill, QToolButton#pill, QPushButton#small, QPushButton#pick, QPushButton#resBtn {{ border-radius: 4px; }}

/* поля, журнал, прогресс */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: #0a0d13; border-radius: 3px; }}
QTextEdit {{ background: rgba(5, 7, 10, 236); border: 1px solid #333c4b; border-radius: 4px; }}
QTableWidget {{ border-radius: 4px; background: rgba(15, 19, 26, 235); }}
QHeaderView::section {{ background: #1a202b; }}
QHeaderView::section:horizontal {{ border-bottom: 2px solid #7b3fc4; }}
QProgressBar {{ background: #0a0d13; border-color: #3b4557; border-radius: 3px; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4c2186, stop:0.93 #8a4ad6,
    stop:0.97 #8a4ad6, stop:1 #a6d93b); border-radius: 2px; }}
QCheckBox::indicator:checked {{ background: #7b3fc4; border-color: {c['cyan']}; }}
QCheckBox::indicator:checked:hover {{ background: #9152dd; }}
QCheckBox::indicator:checked:disabled {{ background: {c['start_dis_bg']}; }}
QScrollBar::handle {{ background: #4a2c78; }}
"""


def _bat(x, y, s):
    """Силуэт летучей мыши (как бэт-сигнал), s — полуразмах."""
    half = [(0.00, -0.17), (0.05, -0.17), (0.09, -0.33), (0.13, -0.10), (0.30, -0.08), (0.34, -0.34)]
    path = QPainterPath(QPointF(x, y - 0.17 * s))
    for a, b in half[1:]:
        path.lineTo(x + a * s, y + b * s)
    path.cubicTo(x + .62 * s, y - .36 * s, x + .88 * s, y - .22 * s, x + s, y + .08 * s)
    path.cubicTo(x + .82 * s, y - .02 * s, x + .66 * s, y + .03 * s, x + .56 * s, y + .18 * s)
    path.cubicTo(x + .42 * s, y + .08 * s, x + .28 * s, y + .12 * s, x + .20 * s, y + .22 * s)
    path.cubicTo(x + .12 * s, y + .22 * s, x + .04 * s, y + .32 * s, x, y + .46 * s)
    path.cubicTo(x - .04 * s, y + .32 * s, x - .12 * s, y + .22 * s, x - .20 * s, y + .22 * s)
    path.cubicTo(x - .28 * s, y + .12 * s, x - .42 * s, y + .08 * s, x - .56 * s, y + .18 * s)
    path.cubicTo(x - .66 * s, y + .03 * s, x - .82 * s, y - .02 * s, x - s, y + .08 * s)
    path.cubicTo(x - .88 * s, y - .22 * s, x - .62 * s, y - .36 * s, x - .34 * s, y - .34 * s)
    for a, b in reversed(half[:-1]):
        path.lineTo(x - a * s, y + b * s)
    path.closeSubpath()
    return path


def backdrop(p, w, h, c):
    # в узком диалоге фигура — правее подписей
    if not photo(p, "darkknight", "bg.jpg", w, h, (0.5 if w >= 700 else 0.0, 0.0)):
        veil(p, w, h, [(0, "#1b2536", 255), (1, c["bg"], 255)])
    # холодная вуаль, к низу темнее; по бокам — отсветы двух злодейских цветов
    veil(p, w, h, [(0, c["bg"], 120), (0.14, c["bg"], 95), (1, c["bg"], 150)])
    if w < 700:
        veil(p, w, h, [(0, c["bg"], 150), (0.35, c["bg"], 60), (1, c["bg"], 0)])
    for x, y, color, a in ((0.0, 1.0, "#7b3fc4", 95), (1.0, 0.25, "#6b9a1c", 42)):
        q = QRadialGradient(w * x, h * y, max(w, h) * 0.45)
        on, off = QColor(color), QColor(color)
        on.setAlpha(a)
        off.setAlpha(0)
        q.setColorAt(0, on)
        q.setColorAt(1, off)
        p.fillRect(QRectF(0, 0, w, h), q)
    veil(p, w, h, [(0, c["bg"], 150), (0.3, c["bg"], 0), (1, c["bg"], 0)], True)      # под названием слева
    # верхняя кромка: фиолетовая с зелёным отсветом
    g = QLinearGradient(0, 0, w, 0)
    for at, col in ((0, "#7b3fc4"), (0.42, "#7b3fc4"), (0.5, "#a6d93b"), (0.58, "#7b3fc4"), (1, "#7b3fc4")):
        g.setColorAt(at, QColor(col))
    p.fillRect(QRectF(0, 0, w, 3), g)
    if w >= 900:                                     # стая над городом, в свободной части шапки
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(3, 4, 7, 225))
        for x, y, s in ((0.335, 52, 17), (0.375, 26, 11), (0.405, 68, 8), (0.585, 22, 9)):
            p.drawPath(_bat(w * x, y, s))
    