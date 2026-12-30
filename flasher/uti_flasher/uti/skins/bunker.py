"""«Бункер» — ламповый пульт убежища: зелёный люминофор за стальной рамой с заклёпками, клавиши из металла."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen

from . import photo, scanlines, tube_glow, veil

TITLE, DARK = "Бункер", True
COLORS = {
    "bg": "#020a04", "card": "#05150a", "card2": "#081c0e", "border": "#1e5a30",
    "text": "#a4ffbd", "muted": "#4cc476", "caption": "#6fe394", "cyan": "#34f566", "violet": "#8fd0b0",
    "green": "#56ffc0", "red": "#ff6a4c", "amber": "#ffc23c", "on_accent": "#021006", "on_status": "#f2fff5",
    "btn_ok": "#0c7a55", "btn_bad": "#ad2a14",
    "stop_text": "#ffbcae", "stop_border": "#a04a33", "stop_dis_text": "#55301f", "stop_dis_border": "#2d2315",
    "start_dis_bg": "#104b20", "start_dis_text": "#22a043", "disabled": "#27693e", "disabled_border": "#12381d",
    "track": "#1a4a2a", "ring_track": "#133820", "idle": "#25643b", "info": "#74df96",
    "chip_ok_bg": "#0b4636", "chip_err_bg": "#42140a", "chip_off_bg": "#0b2313", "chip_warn_bg": "#3a2c08",
    "err_card_bg": "#230b05", "proc_bg": "#26340c", "selection": "#135826", "hover": "#0e3819",
    "log_bg": "#010602", "log_ts": "#4cc476",
    "bg_cyan": "#3a400a", "bg_green": "#0a4a30", "bg_amber": "#483608", "bg_red": "#4c160a", "bg_blue": "#102f1a",
    "ring_from": "#2fc45a", "ring_to": "#b6ffc9",
    "accent_hover": "#8dffad", "accent_pressed": "#2bd458", "stop_hover": "#3a120a",
    "chip_text_ok": "#91ffd6", "chip_text_warn": "#ffd780", "chip_text_err": "#ffad9d",
    "pressed": "#030e06", "hover_border": "#1f903d",
    "ok_hover": "#1d8361", "ok_pressed": "#095c40", "bad_hover": "#b33924", "bad_pressed": "#82200f",
    "stop_pressed": "#4e1a10", "focus_ring": "#f4fff7", "field_border": "#3a985b",
}


def qss(c):
    steel = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 %s, stop:1 %s)"
    return f"""
/* углы */
QFrame#card, QFrame#row, QFrame#tile, QFrame#strip, QFrame#errCard, QFrame#readyBar[framed="true"], QLabel#logo, QLabel#chip,
QLabel#chip[size="lg"], QPushButton, QPushButton#start, QPushButton#action, QPushButton#stop, QPushButton#good, QPushButton#bad,
QPushButton#pick, QPushButton#pill, QPushButton#small, QPushButton#winbtn, QPushButton#winclose, QPushButton#resBtn,
QPushButton#farBtn, QToolButton, QToolButton#pill, QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QMenu, QMenu::item,
QComboBox QAbstractItemView, QComboBox QAbstractItemView::item, QTextEdit, QTableWidget, QToolTip, QProgressBar,
QProgressBar::chunk, QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ border-radius: 2px; }}
/* приборная панель: стальная кромка, стекло с зелёным светом изнутри */
QFrame#card, QFrame#strip, QFrame#readyBar[framed="true"] {{ background: #dc{c['card'][1:]}; border: 1px solid #2b7a43;
             border-top-color: #4a4f42; border-bottom: 2px solid #4a4f42; }}
QFrame#tile, QFrame#tile[locked="true"] {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #e60a2612, stop:0.6 #d6{c['card'][1:]},
             stop:1 #d6{c['card'][1:]}); border: 2px solid #5a6052; }}
QFrame#tile[locked="true"] {{ background: #d6{c['card'][1:]}; border: 2px solid #363b31; }}
QFrame#tile:hover {{ background: {c['hover']}; border-color: {c['cyan']}; }}
QFrame#tile[locked="true"]:hover {{ background: {c['hover']}; border-color: {c['amber']}; }}
QFrame#tile:focus {{ border: 2px solid {c['cyan']}; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border-color: {c['cyan']}; }}

QLabel, QPushButton, QToolButton, QProgressBar, QHeaderView::section, QTableWidget, QLineEdit,
QComboBox, QSpinBox, QDoubleSpinBox, QLabel#stageText {{ font-family: 'JetBrains Mono'; }}
QLabel#tileHint, QLabel#subtitle, QLabel#muted, QLabel#cntAll, QLabel#nextHint, QLabel#rowPath, QLabel#empty,
QLabel#farHint, QLabel#counterValue, QLabel#stageMark {{ font-family: 'Inter'; }}
/* полужирный 600 у JetBrains Mono выглядит обычным — берём 700 */
QLabel#caption, QLabel#stripCaption, QLabel#chip, QLabel#tileState, QLabel#tileErr, QLabel#farStage, QLabel#farCount,
QLabel#resWho, QLabel#errTitle, QLabel#errText, QLabel#stageText[state="error"], QPushButton#small, QPushButton#pill,
QPushButton#resBtn, QToolButton#pill, QProgressBar, QHeaderView::section {{ font-weight: 700; }}
/* строка этого шрифта выше на 2 px — отступ кнопок меньше, высота прежняя */
QPushButton, QPushButton#start, QPushButton#good, QPushButton#bad {{ padding: 7px 16px; }}
QPushButton#small {{ padding: 8px 18px; }}
QPushButton#stop {{ padding: 9px 18px; }}
QLabel#hero {{ letter-spacing: 1px; }}
QLabel#tileTitle {{ letter-spacing: -0.5px; }}
QLabel#logo {{ background: qradialgradient(cx:0.5, cy:0.5, radius:0.7, fx:0.5, fy:0.5, stop:0 #14602c, stop:1 #04140a);
             color: {c['accent_hover']}; border: 2px solid #6d7364; }}

/* вторичные кнопки — стальные клавиши, основная — горящая зелёная */
QPushButton, QToolButton {{ background: {steel % ('#34392f', '#20241d')}; border: 1px solid #5a6052; }}
QPushButton:hover, QToolButton:hover {{ background: {steel % ('#454b3f', '#2c3128')}; border-color: {c['cyan']}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {c['cyan']}; }}
QPushButton:pressed, QToolButton:pressed, QToolButton:open {{ background: #161913; border-color: {c['cyan']}; }}
QPushButton:disabled, QToolButton:disabled {{ background: #171a14; color: {c['disabled']}; border-color: #2c3028; }}
QProgressBar {{ background: {c['log_bg']}; border-color: #5a6052; }}
QProgressBar {{ font: 700 12pt 'JetBrains Mono'; color: {c['focus_ring']}; }}
QProgressBar::chunk {{ background: #14682f; width: 14px; margin: 2px 1px; }}

QHeaderView::section:horizontal {{ border-bottom: 1px solid #5a6052; }}

/* «идёт» — жёлто-зелёным: издалека не спутать с «готово» */
QLabel#big[tone="busy"], QLabel#status[tone="busy"], QLabel#stageBig[tone="busy"], QLabel#chip[tone="busy"],
QLabel#stageMark[state="active"] {{ color: #d6f25c; }}
"""


def _atom(p, x, y, r, color):
    """Атом — знак убежища: три орбиты и ядро."""
    p.save()
    p.translate(x, y)
    p.setPen(QPen(color, r * 0.035))
    for _ in range(3):
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(0, 0), r, r * 0.34)
        p.setBrush(color)
        p.drawEllipse(QPointF(r, 0), r * 0.045, r * 0.045)
        p.rotate(60)
    p.drawEllipse(QPointF(0, 0), r * 0.13, r * 0.13)
    p.restore()


def _frame(p, w, h):
    """Стальная рама кинескопа шириной 11 px с заклёпками; в диалогах тонкая, у них узкие поля."""
    m, r = (11, 14) if w >= 700 else (5, 8)
    hole = QPainterPath()
    hole.addRoundedRect(QRectF(m, m, w - 2 * m, h - 2 * m), r, r)
    steel = QPainterPath()
    steel.addRect(QRectF(0, 0, w, h))
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor("#4b5145"))
    g.setColorAt(0.5, QColor("#33382e"))
    g.setColorAt(1, QColor("#22261f"))
    p.setPen(Qt.NoPen)
    p.fillPath(steel.subtracted(hole), g)
    p.setBrush(Qt.NoBrush)
    for width, color in ((4, "#0b0d09"), (1, "#6d7364")):
        p.setPen(QPen(QColor(color), width))
        p.drawPath(hole)
    p.setPen(QPen(QColor("#6d7364"), 1))
    p.drawLine(QPointF(0, 0.5), QPointF(w, 0.5))
    if w < 700:
        return
    nx, ny = max(1, round((w - 14) / 170)), max(1, round((h - 14) / 170))
    spots = [(7 + (w - 14) * i / nx, y) for i in range(nx + 1) for y in (5.5, h - 5.5)]
    spots += [(x, 7 + (h - 14) * i / ny) for i in range(1, ny) for x in (5.5, w - 5.5)]
    for x, y in spots:
        p.setPen(QPen(QColor("#14170f"), 1))
        p.setBrush(QColor("#7d836f"))
        p.drawEllipse(QPointF(x, y), 3, 3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#b9bfa9"))
        p.drawEllipse(QPointF(x - 0.8, y - 0.9), 1, 1)


def backdrop(p, w, h, c):
    if photo(p, "bunker", "bg.jpg", w, h):
        low = 70 if w < 700 else 0                   # в диалогах текст лежит прямо на картинке
        veil(p, w, h, [(0, c["bg"], 185), (0.11, c["bg"], 165), (0.2, c["bg"], 90), (0.5, c["bg"], 60 + low), (1, c["bg"], 120)])
    else:
        tube_glow(p, w, h, ((0, "#0d4420"), (0.55, "#062410"), (1, "#010502")))
        r = min(w, h) * 0.42
        _atom(p, w - r * 0.95, h - r * 0.85, r, QColor(60, 255, 110, 40))
    scanlines(p, w, h, 70)
    _frame(p, w, h)
