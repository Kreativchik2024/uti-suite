"""«Конструкторское бюро» — синька: чертежи самолётов с сайта, миллиметровка, рамка чертежа, сигнальный оранжевый."""

from PySide6.QtCore import QLineF, QPointF, QRectF
from PySide6.QtGui import QColor, QPen, QRadialGradient

from . import photo

TITLE, DARK = "Конструкторское бюро", True
COLORS = {
    "bg": "#06183a", "card": "#08224f", "card2": "#0a2a60", "border": "#3a5a8c",
    "text": "#eef5ff", "muted": "#9dbbe2", "caption": "#bcd4f4", "cyan": "#ff8f2a", "violet": "#a99cf0",
    "green": "#5ee0a6", "red": "#ff8080", "amber": "#ffd24a", "on_accent": "#1b0d00", "on_status": "#ffffff",
    "btn_ok": "#127a54", "btn_bad": "#b3262e",
    "stop_text": "#ffc6c6", "stop_border": "#a15c6d", "stop_dis_text": "#57405f", "stop_dis_border": "#303157",
    "start_dis_bg": "#433c46", "start_dis_text": "#a16638", "disabled": "#506b96", "disabled_border": "#213e6e",
    "track": "#24508f", "ring_track": "#26416c", "idle": "#4b6791", "info": "#c1d5ef",
    "chip_ok_bg": "#0a3c48", "chip_err_bg": "#4e1a30", "chip_off_bg": "#142e5b", "chip_warn_bg": "#333420",
    "err_card_bg": "#351428", "proc_bg": "#1a2c50", "selection": "#1c5096", "hover": "#124084",
    "log_bg": "#041026", "log_ts": "#9dbbe2",
    "bg_cyan": "#3a2a3a", "bg_green": "#0c5040", "bg_amber": "#4d4218", "bg_red": "#601a24", "bg_blue": "#1e3965",
    "ring_from": "#8fc0ff", "ring_to": "#ff8f2a",
    "accent_hover": "#ffa853", "accent_pressed": "#e87a14", "stop_hover": "#4a1a30",
    "chip_text_ok": "#96ebc5", "chip_text_warn": "#ffe289", "chip_text_err": "#ffb9b9",
    "pressed": "#071c41", "hover_border": "#cfe0f7",
    "ok_hover": "#238360", "ok_pressed": "#0e5c3f", "bad_hover": "#b8353d", "bad_pressed": "#861c22",
    "stop_pressed": "#5e2036", "focus_ring": "#ffddbf", "field_border": "#7895bd",
}


def qss(c):
    line = "#8ca9c8f0"                               # линия чертежа: белая с синевой, полупрозрачная
    return f"""
/* углы */
QFrame#card, QFrame#row, QFrame#tile, QFrame#strip, QFrame#errCard, QFrame#readyBar[framed="true"], QLabel#logo, QLabel#chip,
QLabel#chip[size="lg"], QPushButton, QPushButton#start, QPushButton#action, QPushButton#stop, QPushButton#good, QPushButton#bad,
QPushButton#pick, QPushButton#pill, QPushButton#small, QPushButton#winbtn, QPushButton#winclose, QPushButton#resBtn,
QPushButton#farBtn, QToolButton, QToolButton#pill, QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QMenu, QMenu::item,
QComboBox QAbstractItemView, QComboBox QAbstractItemView::item, QTextEdit, QTableWidget, QToolTip, QProgressBar,
QProgressBar::chunk, QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ border-radius: 2px; }}
/* карточка — лист кальки: видно чертёж под ней, контур линией чертежа */
QFrame#card, QFrame#strip, QFrame#readyBar[framed="true"] {{ background: #c8{c['card'][1:]}; border: 1px solid {line}; }}
QFrame#tile, QFrame#tile[locked="true"] {{ background: #c0{c['card'][1:]}; border: 1px solid #c0dcebff; }}
QFrame#tile[locked="true"] {{ border: 1px dashed {line}; }}
QFrame#tile:hover {{ background: #ee{c['card2'][1:]}; border-color: {c['cyan']}; }}
QFrame#tile[locked="true"]:hover {{ background: #ee{c['card2'][1:]}; border-color: {c['amber']}; }}
QFrame#tile:focus {{ border: 2px solid {c['cyan']}; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border-color: {c['cyan']}; }}

/* надписи как в штампе чертежа; монограмма — контуром, номер позиции */
QLabel#hero, QLabel#title, QLabel#tileTitle, QLabel#stageBig {{ font-family: 'JetBrains Mono'; }}
QLabel#tileTitle {{ letter-spacing: -0.5px; }}
QLabel#tileCount, QLabel#stripValue {{ font-family: 'JetBrains Mono'; }}
QLabel#logo {{ background: #59{c['card2'][1:]}; color: {c['text']}; border: 2px solid {c['text']}; font-family: 'JetBrains Mono'; }}

/* вторичные кнопки — контуры */
QPushButton, QToolButton {{ border-color: {line}; }}
QPushButton:hover, QToolButton:hover {{ border-color: {c['text']}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {c['cyan']}; }}
QPushButton:disabled, QToolButton:disabled {{ border-color: {c['disabled_border']}; }}
QProgressBar {{ border-color: {line}; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:0.02, y2:0, spread:repeat, stop:0 #a04c06, stop:0.5 #a04c06,
             stop:0.51 #8a4004, stop:1 #8a4004); }}
QTableWidget {{ border-color: {line}; }}
QHeaderView::section:horizontal {{ border-bottom: 1px solid {line}; }}
"""


def backdrop(p, w, h, c):
    photo(p, "blueprint", "bg.jpg", w, h)
    g = QRadialGradient(w / 2, h * 0.4, max(w, h) * 0.75)
    for at, a in ((0, 110), (1, 190)):
        q = QColor(c["bg"])
        q.setAlpha(a)
        g.setColorAt(at, q)
    p.fillRect(QRectF(0, 0, w, h), g)
    p.setRenderHint(p.RenderHint.Antialiasing, False)
    for step, a in ((12, 10), (60, 26)):             # миллиметровка: мелкая клетка и крупная
        p.setPen(QPen(QColor(190, 220, 255, a), 1))
        p.drawLines([QLineF(x, 0, x, h) for x in range(step, w, step)] + [QLineF(0, y, w, y) for y in range(step, h, step)])
    m = 6                                            # рамка чертежа с метками зон
    p.setPen(QPen(QColor(220, 235, 255, 130), 1))
    p.drawRect(QRectF(m, m, w - 2 * m - 1, h - 2 * m - 1))
    nx, ny = max(2, round(w / 160)), max(2, round(h / 160))
    for i in range(1, nx):
        x = w * i / nx
        p.drawLine(QPointF(x, 0), QPointF(x, m))
        p.drawLine(QPointF(x, h - m), QPointF(x, h))
    for i in range(1, ny):
        y = h * i / ny
        p.drawLine(QPointF(0, y), QPointF(m, y))
        p.drawLine(QPointF(w - m, y), QPointF(w, y))
