"""«Острые козырьки» — нуар: уголь, пергамент, латунь. Фото с сайта, карточки — тёмное сукно с латунной кромкой."""

from . import photo, veil

TITLE, DARK = "Острые козырьки", True
COLORS = {
    "bg": "#0c0b0a", "card": "#171411", "card2": "#1f1b17", "border": "#453a29",
    "text": "#ece4d4", "muted": "#aca193", "caption": "#c9b48a", "cyan": "#dfc590", "violet": "#8a6f8c",
    "green": "#93bd80", "red": "#e8695a", "amber": "#f5922e", "on_accent": "#14110d", "on_status": "#ffffff",
    "btn_ok": "#4b6b3c", "btn_bad": "#98301f",
    "stop_text": "#f5bcb5", "stop_border": "#99493e", "stop_dis_text": "#5a2f28", "stop_dis_border": "#38221d",
    "start_dis_bg": "#473e2f", "start_dis_text": "#938260", "disabled": "#5f584f", "disabled_border": "#2e271d",
    "track": "#443e38", "ring_track": "#35302b", "idle": "#5a534c", "info": "#c9bfb0",
    "chip_ok_bg": "#24321e", "chip_err_bg": "#421d17", "chip_off_bg": "#231f1b", "chip_warn_bg": "#402b12",
    "err_card_bg": "#28130f", "proc_bg": "#362f26", "selection": "#534937", "hover": "#383127",
    "log_bg": "#080706", "log_ts": "#aca193",
    "bg_cyan": "#363025", "bg_green": "#2b4222", "bg_amber": "#4b3212", "bg_red": "#4c1d16", "bg_blue": "#2d2924",
    "ring_from": "#b8924a", "ring_to": "#ece0c0",
    "accent_hover": "#ecd9ae", "accent_pressed": "#b08a42", "stop_hover": "#412520",
    "chip_text_ok": "#b9d4ac", "chip_text_warn": "#f8b877", "chip_text_err": "#f2aca4",
    "pressed": "#100e0c", "hover_border": "#857557",
    "ok_hover": "#58754a", "ok_pressed": "#38502d", "bad_hover": "#9f3e2f", "bad_pressed": "#722417",
    "stop_pressed": "#562e27", "focus_ring": "#fffaf0", "field_border": "#877e72",
}


def qss(c):
    brass = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 %s, stop:1 %s)"
    return f"""
/* углы */
QFrame#card, QFrame#row, QFrame#tile, QFrame#strip, QFrame#errCard, QFrame#readyBar[framed="true"], QLabel#logo, QLabel#chip,
QLabel#chip[size="lg"], QPushButton, QPushButton#start, QPushButton#action, QPushButton#stop, QPushButton#good, QPushButton#bad,
QPushButton#pick, QPushButton#pill, QPushButton#small, QPushButton#winbtn, QPushButton#winclose, QPushButton#resBtn,
QPushButton#farBtn, QToolButton, QToolButton#pill, QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QMenu, QMenu::item,
QComboBox QAbstractItemView, QComboBox QAbstractItemView::item, QTextEdit, QTableWidget, QToolTip, QProgressBar,
QProgressBar::chunk, QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ border-radius: 4px; }}
/* сукно с латунной кромкой сверху; фото слегка просвечивает (#AARRGGBB) */
QFrame#card, QFrame#strip, QFrame#readyBar[framed="true"] {{ background: #d0{c['card'][1:]}; border-top-color: {c['hover_border']}; }}
QFrame#tile, QFrame#tile[locked="true"] {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #cc241f19, stop:1 #a0{c['bg'][1:]});
             border-style: solid; border-top: 3px solid {c['accent_pressed']}; }}
QFrame#tile[locked="true"] {{ border-top-color: {c['idle']}; }}
QFrame#tile:hover, QFrame#tile[locked="true"]:hover {{ background: #f0{c['hover'][1:]}; border-color: {c['cyan']}; }}
QFrame#tile:focus {{ border: 2px solid {c['cyan']}; border-top-width: 3px; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border-color: {c['cyan']}; }}

/* вывеска: заголовки вразрядку, монограмма — латунная табличка */
QLabel#hero {{ letter-spacing: 2px; }}
QLabel#title {{ letter-spacing: 1px; }}
QLabel#logo {{ background: {brass % ('#d8b468', '#8f6b2c')}; border: 1px solid {c['accent_hover']}; }}

/* латунные кнопки и прогресс */
QPushButton#start, QPushButton#farBtn {{ background: {brass % ('#d6b062', '#ad8640')}; }}
QPushButton#start:hover, QPushButton#farBtn:hover {{ background: {brass % ('#e6c67e', '#c9a154')}; }}
QPushButton#start:pressed, QPushButton#farBtn:pressed {{ background: {c['accent_pressed']}; }}
QPushButton#start:disabled, QPushButton#farBtn:disabled {{ background: {c['start_dis_bg']}; }}
QPushButton#farBtn[stop="true"] {{ background: {c['btn_bad']}; }}
QPushButton#farBtn[stop="true"]:hover {{ background: {c['bad_hover']}; }}
QPushButton#small, QPushButton#pick, QPushButton#pill, QToolButton {{ border-color: {c['border']}; }}
QPushButton#small:focus, QPushButton#pick:focus, QPushButton#pill:focus, QToolButton:focus {{ border-color: {c['cyan']}; }}
QProgressBar::chunk {{ background: {brass % ('#86662e', '#644a1e')}; }}
QHeaderView::section:horizontal {{ border-bottom: 1px solid {c['accent_pressed']}; }}
"""


def backdrop(p, w, h, c):
    photo(p, "peaky", "bg.jpg", w, h, (0.5, 0.02))
    veil(p, w, h, [(0, "#19120a", 70), (1, "#19120a", 70)])                       # сепия
    veil(p, w, h, [(0, c["bg"], 178), (0.14, c["bg"], 112), (0.6, c["bg"], 60), (1, c["bg"], 140)])
