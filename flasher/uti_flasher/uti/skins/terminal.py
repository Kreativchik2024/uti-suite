"""«Терминал» — заводской терминал АСУ: янтарный люминофор на чёрном, строки развёртки, двойные рамки, инверсия."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen

from . import photo, scanlines, tube_glow, veil

TITLE, DARK = "Терминал", True
COLORS = {
    "bg": "#0a0702", "card": "#110c03", "card2": "#181004", "border": "#6b4a0c",
    "text": "#ffc85a", "muted": "#c8933a", "caption": "#e0a63c", "cyan": "#ffb000", "violet": "#d89a5a",
    "green": "#7dff6a", "red": "#ff6a48", "amber": "#fff01f", "on_accent": "#0a0702", "on_status": "#fff6e0",
    "btn_ok": "#1f7a1a", "btn_bad": "#ad2a10",
    "stop_text": "#ffbcad", "stop_border": "#a5462e", "stop_dis_text": "#5d2a19", "stop_dis_border": "#371b0e",
    "start_dis_bg": "#4a3302", "start_dis_text": "#a57201", "disabled": "#694d1d", "disabled_border": "#3e2b08",
    "track": "#483414", "ring_track": "#36270e", "idle": "#63491c", "info": "#e1ab48",
    "chip_ok_bg": "#273413", "chip_err_bg": "#3f1f10", "chip_off_bg": "#201707", "chip_warn_bg": "#3d3408",
    "err_card_bg": "#27130a", "proc_bg": "#342304", "selection": "#583d02", "hover": "#33240a",
    "log_bg": "#060401", "log_ts": "#c8933a",
    "bg_cyan": "#3b2902", "bg_green": "#1d4214", "bg_amber": "#463c10", "bg_red": "#4e1608", "bg_blue": "#2c200b",
    "ring_from": "#e09a00", "ring_to": "#ffe0a0",
    "accent_hover": "#ffcf57", "accent_pressed": "#d99300", "stop_hover": "#411f11",
    "chip_text_ok": "#aaff9e", "chip_text_warn": "#fff56d", "chip_text_err": "#ffad9a",
    "pressed": "#0c0902", "hover_border": "#946601",
    "ok_hover": "#2f832a", "ok_pressed": "#175c14", "bad_hover": "#b33921", "bad_pressed": "#82200c",
    "stop_pressed": "#582818", "focus_ring": "#fff3d6", "field_border": "#9a712c",
}


def qss(c):
    inv = f"background: {c['cyan']}; color: {c['on_accent']}; border-color: {c['cyan']};"
    return f"""
/* углы */
QFrame#card, QFrame#row, QFrame#tile, QFrame#strip, QFrame#errCard, QFrame#readyBar[framed="true"], QLabel#logo, QLabel#chip,
QLabel#chip[size="lg"], QPushButton, QPushButton#start, QPushButton#action, QPushButton#stop, QPushButton#good, QPushButton#bad,
QPushButton#pick, QPushButton#pill, QPushButton#small, QPushButton#winbtn, QPushButton#winclose, QPushButton#resBtn,
QPushButton#farBtn, QToolButton, QToolButton#pill, QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QMenu, QMenu::item,
QComboBox QAbstractItemView, QComboBox QAbstractItemView::item, QTextEdit, QTableWidget, QToolTip, QProgressBar,
QProgressBar::chunk, QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ border-radius: 0px; }}
QCheckBox::indicator, QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ border-radius: 0; }}

/* окна псевдографики: двойная рамка */
QFrame#card, QFrame#strip, QFrame#readyBar[framed="true"] {{ background: #e4{c['card'][1:]}; border: 3px double #9e6c0e; }}
QFrame#tile, QFrame#tile[locked="true"] {{ background: #de{c['card'][1:]}; border: 3px double {c['cyan']}; }}
QFrame#tile[locked="true"] {{ border: 3px double #7a5410; }}
QFrame#tile:hover {{ background: {c['hover']}; border: 3px solid {c['cyan']}; }}
QFrame#tile[locked="true"]:hover {{ background: {c['hover']}; border: 3px solid {c['amber']}; }}
QFrame#tile:focus {{ border: 3px solid {c['cyan']}; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border: 3px solid {c['cyan']}; }}
QFrame#errCard {{ border: 3px double {c['red']}; }}

/* весь экран — моноширинным, приглушённые пояснения — Inter */
QLabel, QPushButton, QToolButton, QProgressBar, QMenu, QHeaderView::section, QTableWidget, QLineEdit, QComboBox, QSpinBox,
QDoubleSpinBox, QLabel#stageText, QCheckBox, QRadioButton {{ font-family: 'JetBrains Mono'; }}
QLabel {{ letter-spacing: -0.3px; }}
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
QLabel#hero, QLabel#title {{ color: {c['cyan']}; }}
QLabel#tileTitle {{ letter-spacing: -0.5px; }}

/* монограмма, активное и наведённое — инверсией, как курсор */
QLabel#logo {{ background: {c['cyan']}; color: {c['on_accent']}; }}
QPushButton, QToolButton {{ border-color: #9e6c0e; }}
QPushButton:hover, QToolButton:hover {{ {inv} }}
QPushButton:focus, QToolButton:focus {{ border-color: {c['accent_hover']}; }}
QPushButton:pressed, QToolButton:pressed, QToolButton:open {{ background: {c['accent_pressed']}; color: {c['on_accent']}; }}
QPushButton:disabled, QToolButton:disabled {{ background: transparent; color: {c['disabled']}; border-color: {c['disabled_border']}; }}
QPushButton#winbtn:hover {{ {inv} }}

/* чип — рамка своего цвета; полоса прогресса — из знакомест */
QLabel#chip {{ border: 1px solid {c['idle']}; padding: 2px 9px; }}
QLabel#chip[size="lg"] {{ padding: 5px 13px; }}
QLabel#chip[tone="ok"] {{ border-color: {c['green']}; }}
QLabel#chip[tone="warn"] {{ border-color: {c['amber']}; }}
QLabel#chip[tone="err"] {{ border-color: {c['red']}; }}
QLabel#chip[tone="busy"] {{ border-color: {c['cyan']}; }}
QProgressBar {{ border-color: #9e6c0e; }}
QProgressBar {{ font: 700 12pt 'JetBrains Mono'; color: {c['focus_ring']}; }}
QProgressBar::chunk {{ background: #6e4a00; width: 9px; margin: 2px 1px; }}
QMenu::item:selected, QComboBox QAbstractItemView::item:selected {{ {inv} }}
QHeaderView::section:horizontal {{ border-bottom: 1px solid {c['cyan']}; }}
"""


def backdrop(p, w, h, c):
    if photo(p, "terminal", "bg.jpg", w, h):
        low = 70 if w < 700 else 0                   # в диалогах текст лежит прямо на картинке
        veil(p, w, h, [(0, c["bg"], 130), (0.5, c["bg"], 60 + low), (1, c["bg"], 120)])
    else:
        tube_glow(p, w, h, ((0, "#3a2605"), (0.55, "#1c1203"), (1, "#050301")))
        k = min(w * 0.3, h * 0.6)                    # знак приглашения «>_» — водяным знаком
        p.setPen(QPen(QColor(255, 176, 0, 34), k * 0.13, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
        p.setBrush(Qt.NoBrush)
        x, y = w - k * 1.35, h - k * 1.02
        p.drawPolyline([QPointF(x, y), QPointF(x + k * 0.38, y + k * 0.36), QPointF(x, y + k * 0.72)])
        p.drawLine(QPointF(x + k * 0.56, y + k * 0.76), QPointF(x + k, y + k * 0.76))
    scanlines(p, w, h, 70)
    p.setBrush(Qt.NoBrush)                           # двойная рамка экрана
    p.setRenderHint(p.RenderHint.Antialiasing, False)
    p.setPen(QPen(QColor(255, 176, 0, 120), 1))
    for m in (4, 7):
        p.drawRect(QRectF(m, m, w - 2 * m - 1, h - 2 * m - 1))
