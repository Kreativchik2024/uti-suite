"""«Миньоны»: жёлтое, круглое и джинсовое. Светлая.

Жёлтый — только заливка под тёмный текст (главные кнопки, прогресс); текст и выделение — джинсово-синие.
"""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPen

from . import photo, veil

TITLE, DARK = "Миньоны", False
COLORS = {
    "bg": "#ffe988", "card": "#fffdf2", "card2": "#fff6d3", "border": "#e3cb7d",
    "text": "#2b2100", "muted": "#52451a", "caption": "#463a12",
    "cyan": "#1f5596", "violet": "#6a3fa0",
    "green": "#1c6b2b", "red": "#b3221b", "amber": "#8f4a00",
    "on_accent": "#ffffff", "on_status": "#ffffff",
    "btn_ok": "#2a7c38", "btn_bad": "#c22b23",
    "stop_text": "#a81f18", "stop_border": "#d98a7d", "stop_dis_text": "#c7a392", "stop_dis_border": "#ead9b4",
    "start_dis_bg": "#f3e6b0", "start_dis_text": "#85764a",
    "disabled": "#a8986a", "disabled_border": "#ecdfb0",
    "track": "#dcc98c", "ring_track": "#f3e5af", "idle": "#9a8b5c", "info": "#463a12",
    "chip_ok_bg": "#dcf0cf", "chip_err_bg": "#fddcd2", "chip_off_bg": "#f7ebbd", "chip_warn_bg": "#ffdf9a",
    "err_card_bg": "#fff0e8", "proc_bg": "#dce9f7",
    "selection": "#ffe27a", "hover": "#ffeca0",
    "log_bg": "#fffef8", "log_ts": "#75663a",
    "bg_cyan": "#d6e6f7", "bg_green": "#d3efc4", "bg_amber": "#ffdd8f", "bg_red": "#ffd3c7", "bg_blue": "#d9e4f5",
    "ring_from": "#2f6db5", "ring_to": "#ffc400",
    "accent_hover": "#2a66ad", "accent_pressed": "#163f70", "stop_hover": "#ffe0d6",
    "chip_text_ok": "#1c5c28", "chip_text_warn": "#703a00", "chip_text_err": "#8e1a14",
    "pressed": "#f5d868", "hover_border": "#c79a00",
    "ok_hover": "#33903f", "ok_pressed": "#1f602b", "bad_hover": "#d83a31", "bad_pressed": "#97201a",
    "stop_pressed": "#ffcabb", "focus_ring": "#12335c",
    "field_border": "#927f43",
}


def overalls(card, top, low):
    """Плитка «в комбинезоне»: низ — джинса с оранжевой строчкой."""
    return (f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {card}, stop:0.965 {card}, stop:0.966 {top}, stop:0.975 {top},"
            f" stop:0.976 #ffc04d, stop:0.982 #ffc04d, stop:0.983 {top}, stop:1 {low})")


def qss(c):
    banana = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffe566, stop:0.5 #ffd21f, stop:1 #ffc400)"
    banana_hot = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fff09a, stop:1 #ffd21f)"
    main = "QPushButton#start, QPushButton#farBtn, QPushButton#resBtn[main=\"true\"]"
    return f"""
/* карточки — пухлые; плитки «в комбинезоне»: низ обшит джинсой */
QFrame#card, QFrame#strip, QFrame#readyBar[framed="true"] {{ background: rgba(255, 253, 242, 224);
    border: 1px solid #dcb93c; border-radius: 18px; }}
QFrame#row {{ border-radius: 12px; }}
QFrame#tile {{ background: {overalls('rgba(255, 253, 242, 226)', '#2f6db5', '#1f5596')}; border: 2px solid {c['cyan']};
    border-radius: 20px; }}
QFrame#tile:hover {{ background: {overalls('#fff3bd', '#3f82d0', '#2f6db5')}; border-color: #2f6db5; }}
QFrame#tile:focus {{ border: 2px solid {c['focus_ring']}; }}
QFrame#tile[locked="true"] {{ background: {overalls('rgba(255, 248, 220, 208)', '#a9bdd2', '#97aec7')};
    border: 2px solid #97aec7; }}
QFrame#tile[locked="true"]:hover {{ border-color: {c['amber']}; }}
QFrame#tile[locked="true"]:focus {{ border: 2px solid {c['focus_ring']}; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border-color: {c['focus_ring']}; }}
QFrame#errCard {{ border-width: 2px; border-radius: 18px; }}

/* логотип — очки: стальная оправа с белым стеклом */
QLabel#logo {{ background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 #ffffff, stop:0.70 #ffffff,
    stop:0.73 #5f6b78, stop:0.78 #c9d2db, stop:0.88 #eef2f6, stop:0.95 #9aa6b2, stop:1 #5f6b78); color: {c['cyan']};
    border-radius: 20px; font-size: 14pt; }}
QFrame#tile QLabel#logo {{ border-radius: 24px; }}
QLabel#logo[len="2"] {{ font-size: 11pt; }}
QLabel#chip {{ border-radius: 12px; }}

/* кнопки: главные — банановые с тёмным текстом, остальные — сливочные */
QPushButton, QToolButton {{ background: #fffbea; border-color: #cfae3c; border-radius: 14px; }}
QPushButton:hover, QToolButton:hover {{ background: {c['hover']}; border-color: {c['hover_border']}; }}
QPushButton:pressed, QToolButton:pressed, QToolButton:open {{ background: {c['pressed']}; border-color: {c['cyan']}; }}
QPushButton:focus, QToolButton:focus {{ border-color: {c['cyan']}; }}
QPushButton:disabled, QToolButton:disabled {{ background: {c['card2']}; border-color: {c['disabled_border']}; }}
{main} {{ background: {banana}; color: {c['text']}; border: 2px solid #b98a00; border-radius: 14px; }}
QPushButton#start:hover, QPushButton#farBtn:hover, QPushButton#resBtn[main="true"]:hover {{ background: {banana_hot}; }}
QPushButton#start:pressed, QPushButton#farBtn:pressed, QPushButton#resBtn[main="true"]:pressed {{ background: #f0b400; }}
QPushButton#start:focus, QPushButton#farBtn:focus, QPushButton#resBtn[main="true"]:focus {{ border-color: {c['cyan']}; }}
QPushButton#start:disabled, QPushButton#farBtn:disabled {{ background: {c['start_dis_bg']}; color: {c['start_dis_text']};
    border-color: #e0cf90; }}
QPushButton#farBtn[stop="true"] {{ background: {c['btn_bad']}; color: #ffffff; border-color: {c['bad_pressed']}; }}
QPushButton#farBtn[stop="true"]:hover {{ background: {c['bad_hover']}; }}
QPushButton#farBtn[stop="true"]:pressed {{ background: {c['bad_pressed']}; }}
QPushButton#action {{ background: #e4eefa; border-color: {c['cyan']}; border-radius: 14px; }}
QPushButton#action:hover {{ background: {c['cyan']}; color: #ffffff; }}
QPushButton#action:pressed {{ background: {c['accent_pressed']}; color: #ffffff; }}
QPushButton#action:focus {{ border-color: {c['focus_ring']}; }}
QPushButton#action:disabled {{ background: {c['card2']}; border-color: {c['field_border']}; }}
QPushButton#stop {{ background: #fff8f2; border-color: #c9675a; border-radius: 14px; }}
QPushButton#stop:hover {{ background: {c['stop_hover']}; }}
QPushButton#stop:pressed {{ background: {c['stop_pressed']}; }}
QPushButton#stop:focus {{ border-color: {c['red']}; }}
QPushButton#stop:disabled {{ background: {c['card2']}; border-color: {c['stop_dis_border']}; }}
QPushButton#good {{ background: {c['btn_ok']}; border-color: transparent; border-radius: 14px; }}
QPushButton#good:hover {{ background: {c['ok_hover']}; }}
QPushButton#good:pressed {{ background: {c['ok_pressed']}; }}
QPushButton#bad {{ background: {c['btn_bad']}; border-color: transparent; border-radius: 14px; }}
QPushButton#bad:hover {{ background: {c['bad_hover']}; }}
QPushButton#bad:pressed {{ background: {c['bad_pressed']}; }}
QPushButton#good:focus, QPushButton#bad:focus {{ border-color: {c['focus_ring']}; }}
QPushButton#good:disabled, QPushButton#bad:disabled {{ background: {c['card2']}; border-color: {c['disabled_border']}; }}
QPushButton#winbtn:hover {{ background: {c['hover']}; }}
QPushButton#winclose:hover {{ background: {c['btn_bad']}; }}
QPushButton#pick {{ border-radius: 12px; }}
QPushButton#small {{ border-radius: 14px; }}

/* поля, журнал, прогресс */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: #fffef8; border-radius: 12px; }}
QTextEdit {{ background: rgba(255, 254, 248, 244); border: 1px solid #dcb93c; border-radius: 16px; }}
QHeaderView::section {{ background: #ffe27a; color: {c['text']}; }}
QHeaderView::section:horizontal {{ border-bottom: 2px solid {c['cyan']}; }}
QProgressBar {{ background: #fffef8; border: 1px solid #b98a00; border-radius: 11px; }}
QProgressBar::chunk {{ background: {banana}; border-radius: 10px; }}
QScrollBar::handle {{ background: #e0b400; }}
"""


def backdrop(p, w, h, c):
    # снимок подготовлен заранее: белый фон — в банановый, чёрное осветлено, чтобы тёмный текст на нём не пропадал
    if not photo(p, "minions", "bg.jpg", w, h, (0.5, 0.0)):
        veil(p, w, h, [(0, "#ffe97a", 255), (1, "#ffd23c", 255)])
    veil(p, w, h, [(0, "#ffec80", 190), (0.3, "#ffec80", 70), (0.42, "#ffec80", 0), (1, "#ffec80", 0)], True)
    # лямка комбинезона по верхнему краю: джинса и оранжевая строчка
    g = QLinearGradient(0, 0, 0, 9)
    g.setColorAt(0, QColor("#2f6db5"))
    g.setColorAt(1, QColor("#1f5596"))
    p.fillRect(QRectF(0, 0, w, 9), g)
    pen = QPen(QColor("#ffc04d"), 1.4, Qt.CustomDashLine)
    pen.setDashPattern([5, 3.5])
    p.setPen(pen)
    p.drawLine(0, 6, w, 6)
