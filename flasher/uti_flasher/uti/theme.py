"""Единая тема УТИ Флешера: палитра, шкала отступов, общий QSS и общие виджеты.

Единственный источник цветов для всех разделов (стартовое окно, Камера, Модуль связи, Мини-ПК).
Применяется один раз на приложение: apply(app). Разделы не задают свою палитру, а используют C и QSS.
Цвета в Python-коде (кольцо прогресса, лог, подсветка) берутся отсюда же, через C.
"""

import os

from PySide6.QtCore import Qt
from . import __version__ as APP_VERSION          # единый номер программы (uti/__init__.py)
from . import cursors, skins
from .cursors import busy_while, set_clickable, wait_cursor   # noqa: F401 — разделы берут через theme
from .icons import Logo
from .paths import asset
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

# ---- палитры: тёмная (по умолчанию) и светлая. Переключение — set_mode() до создания окон.
PALETTES = {
    "dark": {
        "bg": "#0a0f1e", "card": "#111a2e", "card2": "#0d1526", "border": "#1c2742",
        "text": "#e6ebf5", "muted": "#7c8aa8", "caption": "#8e9bb8",
        "cyan": "#22d3ee", "violet": "#8b5cf6",
        "green": "#22c55e", "red": "#ef4444", "amber": "#f59e0b",
        "on_accent": "#04131a", "on_status": "#ffffff",
        "btn_ok": "#15803d", "btn_bad": "#b91c1c",
        "stop_text": "#fecaca", "stop_border": "#7f1d1d", "stop_dis_text": "#4a2a30", "stop_dis_border": "#2a1a22",
        "start_dis_bg": "#164e5a", "start_dis_text": "#5b8a96",
        "disabled": "#3d4a66", "disabled_border": "#172038",
        "track": "#26314d", "ring_track": "#1a2440", "idle": "#3a4560", "info": "#9aa7c2",
        "chip_ok_bg": "#0d2a1b", "chip_err_bg": "#2a0f14", "chip_off_bg": "#0f1628", "chip_warn_bg": "#2a210b",
        "err_card_bg": "#1a0f17", "proc_bg": "#0b2230",
        "selection": "#1e3a5f", "hover": "#1c2742",
        "log_bg": "#070b14", "log_ts": "#8593b0",
        "bg_cyan": "#0e3a47", "bg_green": "#0f3d24", "bg_amber": "#3f2e0a", "bg_red": "#3f1216", "bg_blue": "#13233d",
        "ring_from": "#0891b2", "ring_to": "#7c3aed",
        "accent_hover": "#67e8f9", "accent_pressed": "#06b6d4", "stop_hover": "#3b1219",
        "chip_text_ok": "#86efac", "chip_text_warn": "#fcd34d", "chip_text_err": "#fca5a5",
        # интерактивные состояния: наведение светлее, нажатие темнее, фокус — кольцо акцента
        "pressed": "#0b1220", "hover_border": "#3d4a66",
        "ok_hover": "#16a34a", "ok_pressed": "#166534", "bad_hover": "#dc2626", "bad_pressed": "#991b1b",
        "stop_pressed": "#4c1d24", "focus_ring": "#a5f3fc",
        # рамка полей и выключенного переключателя: ≥ 3:1 к card/card2 (WCAG 1.4.11), border — только декор
        "field_border": "#5b6a8f",
    },
    "light": {
        "bg": "#f3f5f9", "card": "#ffffff", "card2": "#eef2f7", "border": "#d3dae6",
        "text": "#111827", "muted": "#5b6578", "caption": "#4b5568",
        "cyan": "#0e7490", "violet": "#6d28d9",
        "green": "#15803d", "red": "#b91c1c", "amber": "#b45309",
        "on_accent": "#ffffff", "on_status": "#ffffff",
        "btn_ok": "#15803d", "btn_bad": "#b91c1c",
        "stop_text": "#b91c1c", "stop_border": "#fca5a5", "stop_dis_text": "#c4a0a6", "stop_dis_border": "#e6d5d9",
        "start_dis_bg": "#a5d8e3", "start_dis_text": "#3b6b75",
        "disabled": "#9aa5b8", "disabled_border": "#dde3ee",
        "track": "#c5cedd", "ring_track": "#dfe5ee", "idle": "#8a94a6", "info": "#475569",
        "chip_ok_bg": "#dcfce7", "chip_err_bg": "#fee2e2", "chip_off_bg": "#eef2f7", "chip_warn_bg": "#fef3c7",
        "err_card_bg": "#fef2f2", "proc_bg": "#e0f2fe",
        "selection": "#cfe3f5", "hover": "#e2e8f0",
        "log_bg": "#ffffff", "log_ts": "#64748b",
        "bg_cyan": "#cffafe", "bg_green": "#dcfce7", "bg_amber": "#fef3c7", "bg_red": "#fee2e2", "bg_blue": "#e0e7ff",
        "ring_from": "#0891b2", "ring_to": "#7c3aed",
        "accent_hover": "#155e75", "accent_pressed": "#0c4a6e", "stop_hover": "#fee2e2",
        "chip_text_ok": "#166534", "chip_text_warn": "#92400e", "chip_text_err": "#991b1b",
        "pressed": "#d5dde8", "hover_border": "#94a3b8",
        "ok_hover": "#16a34a", "ok_pressed": "#166534", "bad_hover": "#dc2626", "bad_pressed": "#991b1b",
        "stop_pressed": "#fecaca", "focus_ring": "#0c4a6e",
        "field_border": "#7c879b",
    },
}
TITLES = {"auto": "Как в системе", "light": "Светлая", "dark": "Тёмная"}       # меню тем — как на сайте УТИ
for _key, _skin in skins.SKINS.items():          # оформленные темы сайта (uti/skins)
    PALETTES[_key] = {**PALETTES["dark" if _skin.DARK else "light"], **_skin.COLORS}
    TITLES[_key] = _skin.TITLE
MODES = tuple(PALETTES)
MODE = "dark"                                    # действующая палитра (для «Как в системе» — уже выбранная)
C = dict(PALETTES["dark"])                      # один и тот же объект на все модули (меняется в set_mode)

# ---- шкала отступов и радиусов ----
S = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24}
# радиусы по уровню вложенности: поле 8, кнопка 10, карточка и плитка 14, пилюля 14
R = {"sm": 8, "md": 10, "lg": 14, "pill": 14}

# ---- общие подписи: одни и те же слова во всех разделах (раздел берёт LABELS.get(ключ, свой запасной текст)) ----
LABELS = {
    "camera": "Камера", "manet": "Модуль связи", "router": "Роутер", "minipc": "Мини-ПК",
    "start": "Старт", "stop": "■  Стоп", "settings": "Настройки", "more": "Ещё ▾",
    "done": "Готово", "errors": "Ошибки", "device_time": "Время устройства",
    "avg": "Среднее время", "session": "Время сессии", "device_no": "Устройство №{n}",
    "retry": "Повторить этап", "next_device": "Следующее устройство", "hide": "Скрыть",
    "only_events": "Только события", "stages": "Этапы", "log": "Журнал",
}
# монограммы разделов — кириллицей, как названия плиток
MONOGRAMS = {"camera": "К", "manet": "МС", "router": "Р", "minipc": "ПК"}


def label(key, default=""):
    """Общая подпись по ключу (LABELS); нет ключа — default."""
    return LABELS.get(key, default)


def device_no(n):
    """«Устройство №N» — один формат номера во всех разделах."""
    return LABELS["device_no"].format(n=n)


FONT_UI = "Inter"                                # OFL, кириллица, см. assets/fonts
FONT_MONO = "JetBrains Mono"                     # OFL, см. assets/fonts
_FONT_FILES = ("Inter-Regular.ttf", "Inter-SemiBold.ttf", "Inter-Bold.ttf",
               "JetBrainsMono-Regular.ttf", "JetBrainsMono-SemiBold.ttf", "JetBrainsMono-Bold.ttf",
               # темы «Аниме» и «Мультик» — те же, что на сайте (OFL)
               "MPLUSRounded1c-Regular.ttf", "MPLUSRounded1c-Bold.ttf", "MPLUSRounded1c-ExtraBold.ttf", "Pangolin-Regular.ttf",
               "Nunito-Regular.ttf", "Nunito-Bold.ttf", "Nunito-ExtraBold.ttf")


def ui_font():
    """Шрифт интерфейса текущей темы: FONT оформленной темы или общий. Наклейки и печать — всегда FONT_UI."""
    return getattr(skins.SKINS.get(MODE), "FONT", FONT_UI)


_registered_fonts = set()


def load_fonts(mode=None):
    """Регистрирует встроенные шрифты. Если файла нет — Qt возьмёт системный запасной шрифт."""
    from PySide6.QtGui import QFontDatabase
    for name in _FONT_FILES:
        if name in _registered_fonts:
            continue
        if mode and ((name.startswith("MPLUS") and mode != "anime")
                     or (name.startswith(("Pangolin", "Nunito")) and mode != "cartoon")):
            continue
        path = asset("fonts", name)
        if os.path.exists(path):
            if QFontDatabase.addApplicationFont(path) >= 0:
                _registered_fonts.add(name)


# ---- стрелки выпадающих списков и счётчиков: рисуются программно (QPainter → PNG 1x и @2x во временную папку),
# без файлов в сборке. Не получилось записать — остаются стрелки Fusion (как раньше).
_ARROW_DIR = None


def _arrows_ready():
    global _ARROW_DIR
    import tempfile
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
    d = os.path.join(tempfile.gettempdir(), f"uti_flasher_ui_{APP_VERSION}")
    try:
        os.makedirs(d, exist_ok=True)
        colors = {C["muted"], C["text"], C["disabled"]}      # только текущая тема: остальные — при переключении
        for col in colors:
            for kind in ("down", "up"):
                for scale, suffix in ((1, ""), (2, "@2x")):
                    path = os.path.join(d, f"{kind}_{col[1:]}{suffix}.png")
                    if os.path.exists(path):
                        continue
                    img = QImage(10 * scale, 10 * scale, QImage.Format_ARGB32_Premultiplied)
                    img.fill(0)
                    p = QPainter(img)
                    p.setRenderHint(QPainter.Antialiasing)
                    p.scale(scale, scale)
                    p.setPen(QPen(QColor(col), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                    k = 1 if kind == "down" else -1
                    p.drawPolyline(QPolygonF([QPointF(1.5, 5 - 2.2 * k), QPointF(5, 5 + 2.2 * k), QPointF(8.5, 5 - 2.2 * k)]))
                    p.end()
                    if not img.save(path, "PNG"):
                        raise OSError(path)
    except Exception:                             # noqa: BLE001 — антивирус/права: остаются стрелки Fusion
        return False
    _ARROW_DIR = d.replace("\\", "/")
    return True


def _arrow_qss(c):
    """Шевроны у списков и счётчиков: обычный — приглушённый, наведение/открыт — цвет текста, недоступен — тусклый."""
    if not _ARROW_DIR:
        return ""
    u = lambda kind, key: f"url({_ARROW_DIR}/{kind}_{c[key][1:]}.png)"
    return f"""QComboBox::drop-down {{ border: none; background: transparent; }}
QComboBox::down-arrow {{ image: {u('down', 'muted')}; width: 10px; height: 10px; }}
QComboBox::down-arrow:hover, QComboBox::down-arrow:on {{ image: {u('down', 'text')}; }}
QComboBox::down-arrow:disabled {{ image: {u('down', 'disabled')}; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ border: none; background: transparent; width: 16px;
             border-radius: 4px; margin-right: 2px; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {c['hover']}; }}
QAbstractSpinBox::up-button:pressed, QAbstractSpinBox::down-button:pressed {{ background: {c['pressed']}; }}
QAbstractSpinBox::up-arrow {{ image: {u('up', 'muted')}; width: 8px; height: 8px; }}
QAbstractSpinBox::down-arrow {{ image: {u('down', 'muted')}; width: 8px; height: 8px; }}
QAbstractSpinBox::up-arrow:hover {{ image: {u('up', 'text')}; }}
QAbstractSpinBox::down-arrow:hover {{ image: {u('down', 'text')}; }}
QAbstractSpinBox::up-arrow:disabled, QAbstractSpinBox::up-arrow:off {{ image: {u('up', 'disabled')}; }}
QAbstractSpinBox::down-arrow:disabled, QAbstractSpinBox::down-arrow:off {{ image: {u('down', 'disabled')}; }}
"""


def _skin_qss(c):
    """Правила оформленной темы — последними, поверх общих."""
    skin = skins.SKINS.get(MODE)
    return skin.qss(c) if hasattr(skin, "qss") else ""


def build_qss():
    """Общий QSS. Шкала: заголовок 13pt, подпись 8.5pt, текст 10pt, подсказка 9pt; отступы 4/8/12/16/24;
    радиусы: карточка 14, элемент 9, поле 8, пилюля 14. Все цвета — из C (тема)."""
    c = C
    # рисунок фона (uti/backdrop.py) виден, только если простые виджеты прозрачные; у кнопок, полей, карточек — свой фон
    base = "transparent" if hasattr(skins.SKINS.get(MODE), "backdrop") else c["bg"]
    stop_off = c["card2"] if base == "transparent" else "transparent"      # на рисунке выключенная «Стоп» терялась
    return f"""
QWidget {{ background: {base}; color: {c['text']}; font-family: '{ui_font()}', '{FONT_UI}'; font-size: 12pt; }}
QToolTip {{ background: {c['card']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 6px 8px;
            border-radius: 8px; }}
QDialog {{ background: {base}; }}
QMessageBox {{ background: {c['card']}; }}
QTreeView, QListView, QPlainTextEdit {{ background: {c['card2']}; }}
QPlainTextEdit {{ placeholder-text-color: {c['muted']}; selection-background-color: {c['selection']}; selection-color: {c['text']}; }}
QLabel {{ background: transparent; }}
QWidget#main {{ border: 1px solid {c['border']}; }}

/* карточки и строки */
QFrame#card {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 14px; }}
QFrame#row {{ background: {c['card2']}; border: 1px solid {c['border']}; border-radius: 10px; }}
QFrame#tile {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: {R['lg']}px; }}
QFrame#tile:hover {{ border-color: {c['cyan']}; background: {c['card2']}; }}
QFrame#tile:focus {{ border: 2px solid {c['cyan']}; }}
QFrame#tile[locked="true"] {{ background: {c['card2']}; border-style: dashed; border-color: {c['disabled_border']}; }}
QFrame#tile[locked="true"]:hover {{ border-color: {c['amber']}; }}
QFrame#tile[pressed="true"] {{ background: {c['pressed']}; border-color: {c['cyan']}; }}

/* типографика: 20 / 15 / 13 / 10 / 9 pt, цвет заголовков один; подписи — обычным регистром */
QLabel#logo {{ background: {c['cyan']}; color: {c['on_accent']}; border-radius: {R['md']}px;
              font-size: 16pt; font-weight: 800; }}
QLabel#caption {{ color: {c['caption']}; font-size: 11pt; font-weight: 600; }}
QLabel#title {{ font-size: 16pt; font-weight: 700; }}
QLabel#hero {{ font-size: 24pt; font-weight: 700; }}
QLabel#tileTitle {{ font-size: 20pt; font-weight: 700; }}
QLabel#tileTitle[dim="true"] {{ color: {c['muted']}; }}
QLabel#subtitle, QLabel#muted {{ color: {c['muted']}; font-size: 11pt; }}
QLabel#big {{ font-family: '{FONT_MONO}'; font-size: 24pt; font-weight: 700; color: {c['text']}; }}
/* итог «издалека»: tone = ok | err | busy | idle (theme.set_tone), один набор правил на все разделы */
/* крупный этап/итог словами («Ожидание роутера», «Готово») — основным шрифтом; #big (моно) — для данных */
QLabel#stageBig {{ font-size: 22pt; font-weight: 700; color: {c['text']}; }}
QLabel#big[tone="busy"], QLabel#status[tone="busy"], QLabel#stageBig[tone="busy"] {{ color: {c['cyan']}; }}
QLabel#big[tone="ok"], QLabel#status[tone="ok"], QLabel#stageBig[tone="ok"] {{ color: {c['green']}; }}
QLabel#big[tone="err"], QLabel#status[tone="err"], QLabel#stageBig[tone="err"] {{ color: {c['red']}; }}
QLabel#big[tone="idle"], QLabel#stageBig[tone="idle"] {{ color: {c['text']}; }}
QLabel#status[tone="idle"] {{ color: {c['text']}; }}
QLabel#errText {{ color: {c['red']}; font-weight: 600; }}
QLabel#nextHint {{ color: {c['caption']}; font-size: 11pt; }}
QLabel#mono, QLabel#serial {{ font-family: '{FONT_MONO}'; font-size: 16pt; font-weight: 700; }}
QLabel#snLabel {{ font-family: '{FONT_MONO}'; font-size: 13pt; font-weight: 600; color: {c['muted']}; }}
QLabel#snLabel[tone="ok"] {{ color: {c['green']}; }}
QLabel#snLabel[tone="err"] {{ color: {c['red']}; }}
QLineEdit#serial {{ font-family: '{FONT_MONO}'; font-size: 15pt; font-weight: 700; }}
QLabel#resultHead {{ font-size: 17pt; font-weight: 800; }}
QLabel#status {{ font-size: 13pt; font-weight: 600; }}
QLabel#rowTitle {{ font-weight: 600; }}
QLabel#rowPath {{ color: {c['muted']}; font-size: 11pt; }}
QLabel#chip {{ border-radius: {R['sm']}px; padding: 3px 10px; font-size: 11pt; font-weight: 600;
              background: {c['chip_off_bg']}; color: {c['muted']}; }}
QLabel#chip[tone="ok"] {{ background: {c['chip_ok_bg']}; color: {c['chip_text_ok']}; }}
QLabel#chip[tone="warn"] {{ background: {c['chip_warn_bg']}; color: {c['chip_text_warn']}; }}
QLabel#chip[tone="err"] {{ background: {c['chip_err_bg']}; color: {c['chip_text_err']}; }}
QLabel#chip[tone="busy"] {{ background: {c['proc_bg']}; color: {c['cyan']}; }}
/* крупный чип-статус (состояние устройства в разделе): заливка без рамки, не похож на кнопку */
QLabel#chip[size="lg"] {{ border-radius: {R['md']}px; padding: 6px 14px; font-size: 12pt; }}
QLabel#logo[len="2"] {{ font-size: 13pt; }}

/* список этапов (uti/widgets.StageList): цветной только значок; текст нейтральный, активный — жирный,
   ошибка — красным текстом, пропущенный — приглушён */
QLabel#stageMark {{ color: {c['muted']}; font-weight: 700; }}
QLabel#stageMark[state="active"] {{ color: {c['cyan']}; }}
QLabel#stageMark[state="done"] {{ color: {c['green']}; }}
QLabel#stageMark[state="error"] {{ color: {c['red']}; }}
QLabel#stageMark[state="skip"] {{ color: {c['disabled']}; }}
QLabel#stageText {{ color: {c['text']}; }}
QLabel#stageText[state="active"] {{ font-weight: 700; }}
QLabel#stageText[state="error"] {{ color: {c['red']}; font-weight: 600; }}
QLabel#stageText[state="skip"] {{ color: {c['muted']}; }}

/* полоса счётчиков сессии (uti/widgets.SessionStrip): числа одним кеглем */
QFrame#strip {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: {R['lg']}px; }}
QFrame#stripBare {{ background: transparent; border: none; }}
QWidget#cntPair {{ background: transparent; }}
QLabel#stripCaption {{ color: {c['caption']}; font-size: 11pt; font-weight: 600; }}
QLabel#stripValue {{ font-size: 15pt; font-weight: 700; color: {c['text']}; }}
QLabel#stripValue[tone="ok"] {{ color: {c['green']}; }}
QLabel#stripValue[tone="err"] {{ color: {c['red']}; }}

/* карточка ошибки (uti/widgets.ErrorCard) */
QFrame#errCard {{ background: {c['err_card_bg']}; border: 1px solid {c['red']}; border-radius: {R['lg']}px; }}
QLabel#errTitle {{ color: {c['caption']}; font-size: 11pt; font-weight: 600; }}
QLabel#errHint {{ color: {c['text']}; font-size: 11pt; }}

/* счётчики стартового окна: под числом этого места — сумма всех копий, приглушённо */
QLabel#cntAll {{ color: {c['muted']}; font-size: 11pt; }}

/* готовность перед стартом (uti/widgets.ReadyBar): одна строка чипов, у красного — «Исправить» */
QFrame#readyBar {{ background: transparent; border: none; }}
QFrame#readyBar[framed="true"] {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: {R['lg']}px; }}

/* таблица «Итог смены» */
QTableWidget {{ background: {c['card2']}; border: 1px solid {c['border']}; border-radius: 8px;
               gridline-color: {c['border']}; selection-background-color: {c['selection']}; selection-color: {c['text']}; }}
QHeaderView::section {{ background: {c['card']}; color: {c['caption']}; padding: 6px 8px; border: none;
                       border-bottom: 1px solid {c['border']}; font-weight: 600; }}
QTableCornerButton::section {{ background: {c['card']}; border: none; }}

/* режим «издалека» (F11, uti/widgets.FarView): фон по итогу, огромный текст */
QWidget#far {{ background: {c['bg']}; }}
QWidget#far[tone="busy"] {{ background: {c['bg_cyan']}; }}
QWidget#far[tone="ok"] {{ background: {c['bg_green']}; }}
QWidget#far[tone="err"] {{ background: {c['bg_red']}; }}
QWidget#far[tone="warn"] {{ background: {c['bg_amber']}; }}
QLabel#farTitle {{ font-size: 54pt; font-weight: 800; color: {c['text']}; }}
QLabel#farStage {{ font-size: 24pt; font-weight: 600; color: {c['text']}; }}
QLabel#farCount {{ font-size: 20pt; font-weight: 600; color: {c['text']}; }}
QLabel#farHint {{ font-size: 12pt; color: {c['text']}; }}
QLabel#resTitle {{ font-size: 72pt; font-weight: 800; color: {c['text']}; }}
QLabel#resTitle[tone="ok"] {{ color: {c['chip_text_ok']}; }}
QLabel#resTitle[tone="err"] {{ color: {c['chip_text_err']}; }}
QLabel#resTitle[tone="warn"] {{ color: {c['chip_text_warn']}; }}
QLabel#resWho {{ font-size: 18pt; font-weight: 600; color: {c['text']}; }}
QLabel#resText {{ font-size: 15pt; color: {c['text']}; }}
QLabel#resNote {{ font-size: 15pt; font-weight: 600; color: {c['text']}; }}
QPushButton#resBtn {{ font-size: 15pt; font-weight: 600; padding: 10px 26px; border-radius: {R['lg']}px;
    background: {c['card']}; color: {c['text']}; border: 1px solid {c['field_border']}; }}
QPushButton#resBtn:hover {{ background: {c['hover']}; }}
QPushButton#resBtn:pressed {{ background: {c['pressed']}; }}
QPushButton#resBtn[main="true"] {{ background: {c['cyan']}; color: {c['on_accent']}; border-color: {c['cyan']}; }}
QPushButton#resBtn[main="true"]:hover {{ background: {c['accent_hover']}; }}
QPushButton#resBtn[main="true"]:pressed {{ background: {c['accent_pressed']}; }}
QPushButton#resBtn:focus {{ border: 2px solid {c['focus_ring']}; }}
QPushButton#farBtn {{ font-size: 28pt; font-weight: 800; padding: 18px 48px; border-radius: {R['lg']}px;
                     background: {c['cyan']}; color: {c['on_accent']}; border: 2px solid transparent; }}
QPushButton#farBtn:hover {{ background: {c['accent_hover']}; }}
QPushButton#farBtn:pressed {{ background: {c['accent_pressed']}; }}
QPushButton#farBtn:focus {{ border-color: {c['focus_ring']}; }}
QPushButton#farBtn[stop="true"] {{ background: {c['btn_bad']}; color: {c['on_status']}; }}
QPushButton#farBtn[stop="true"]:hover {{ background: {c['bad_hover']}; }}
QPushButton#farBtn[stop="true"]:pressed {{ background: {c['bad_pressed']}; }}
QPushButton#farBtn:disabled {{ background: {c['card2']}; color: {c['disabled']}; border-color: {c['disabled_border']}; }}

/* подписи-данные с тоном (адрес на связи, предупреждение) — вместо setStyleSheet в разделах */
QLabel[tone="ok"], QLabel#subtitle[tone="ok"], QLabel#muted[tone="ok"] {{ color: {c['green']}; }}
QLabel[tone="warn"], QLabel#subtitle[tone="warn"], QLabel#muted[tone="warn"] {{ color: {c['amber']}; font-weight: 600; }}
QLabel[tone="err"], QLabel#subtitle[tone="err"], QLabel#muted[tone="err"] {{ color: {c['red']}; }}
QLabel[tone="muted"] {{ color: {c['muted']}; }}
QLabel#tileHint {{ color: {c['muted']}; font-size: 12pt; }}
QLabel#tileState {{ font-size: 12pt; font-weight: 600; color: {c['muted']}; }}
QLabel#tileCount {{ font-size: 40pt; font-weight: 800; color: {c['text']}; }}
QLabel#tileCount[zero="true"] {{ color: {c['muted']}; }}
QLabel#tileErr {{ font-size: 12pt; font-weight: 600; color: {c['amber']}; }}
QLabel#tileState[tone="ok"] {{ color: {c['green']}; }}
QLabel#tileState[tone="warn"] {{ color: {c['amber']}; }}
QLabel#empty {{ color: {c['muted']}; font-size: 12pt; }}

/* кнопки: основная (start), вторичная (по умолчанию), опасная (stop), решения (good/bad) */
QPushButton {{ background: {c['card2']}; border: 1px solid {c['border']}; border-radius: {R['md']}px;
               padding: 8px 16px; color: {c['text']}; }}
/* состояния: наведение — фон светлее, фокус — рамка акцента, нажатие — фон темнее, недоступна — приглушена.
   У заливных кнопок рамка 2px прозрачная (кольцо фокуса без сдвига: отступ на 2px меньше, размер прежний). */
QPushButton:hover {{ background: {c['hover']}; border-color: {c['hover_border']}; }}
QPushButton:focus {{ border-color: {c['cyan']}; }}
QPushButton:pressed {{ background: {c['pressed']}; border-color: {c['cyan']}; }}
QPushButton:disabled {{ color: {c['disabled']}; border-color: {c['disabled_border']}; background: {c['card2']}; }}
QPushButton#start {{ background: {c['cyan']}; color: {c['on_accent']}; border: 2px solid transparent; font-weight: 700;
                     font-size: 13pt; padding: 8px 16px; border-radius: {R['md']}px; }}
QPushButton#start:hover {{ background: {c['accent_hover']}; }}
QPushButton#start:focus {{ border-color: {c['focus_ring']}; }}
QPushButton#start:pressed {{ background: {c['accent_pressed']}; }}
QPushButton#start:disabled {{ background: {c['start_dis_bg']}; color: {c['start_dis_text']}; border-color: transparent; }}
/* заметное действие рядом с основным («Считать номер», «Проверить камеру»): подложка и рамка акцента;
   недоступна (идёт «Считываю…») — подпись остаётся читаемой */
QPushButton#action {{ background: {c['bg_cyan']}; color: {c['text']}; border: 2px solid {c['cyan']}; font-weight: 700;
                      font-size: 12pt; padding: 6px 10px; border-radius: {R['md']}px; }}
QPushButton#action:hover {{ background: {c['cyan']}; color: {c['on_accent']}; }}
QPushButton#action:focus {{ border-color: {c['focus_ring']}; }}
QPushButton#action:pressed {{ background: {c['accent_pressed']}; color: {c['on_accent']}; }}
QPushButton#action:disabled {{ background: {c['card2']}; color: {c['caption']}; border-color: {c['field_border']}; }}
QPushButton#stop {{ background: transparent; color: {c['stop_text']}; border: 1px solid {c['stop_border']};
                    font-weight: 700; padding: 10px 18px; border-radius: {R['md']}px; }}
QPushButton#stop:hover {{ background: {c['stop_hover']}; }}
QPushButton#stop:focus {{ border-color: {c['red']}; }}
QPushButton#stop:pressed {{ background: {c['stop_pressed']}; }}
QPushButton#stop:disabled {{ color: {c['stop_dis_text']}; border-color: {c['stop_dis_border']}; background: {stop_off}; }}
QPushButton#good {{ background: {c['btn_ok']}; color: {c['on_status']}; border: 2px solid transparent; font-weight: 700;
                   font-size: 13pt; padding: 8px 16px; border-radius: {R['md']}px; }}
QPushButton#good:hover {{ background: {c['ok_hover']}; }}
QPushButton#good:pressed {{ background: {c['ok_pressed']}; }}
QPushButton#bad {{ background: {c['btn_bad']}; color: {c['on_status']}; border: 2px solid transparent; font-weight: 700;
                  font-size: 13pt; padding: 8px 16px; border-radius: {R['md']}px; }}
QPushButton#bad:hover {{ background: {c['bad_hover']}; }}
QPushButton#bad:pressed {{ background: {c['bad_pressed']}; }}
QPushButton#good:focus, QPushButton#bad:focus {{ border-color: {c['focus_ring']}; }}
QPushButton#good:disabled, QPushButton#bad:disabled {{ background: {c['card2']}; color: {c['disabled']};
                                                     border-color: {c['disabled_border']}; }}
/* вторичная кнопка с цветным текстом-оценкой (например «Ночная: хорошо / брак») */
QPushButton[tone="ok"] {{ color: {c['green']}; font-weight: 700; }}
QPushButton[tone="err"] {{ color: {c['red']}; font-weight: 700; }}
QPushButton[tone="warn"] {{ color: {c['amber']}; }}
QPushButton#pick {{ padding: 6px 12px; font-size: 11pt; border-radius: {R['sm']}px; }}
QPushButton#pill {{ border-radius: {R['pill']}px; padding: 6px 14px; font-size: 11pt; font-weight: 600; }}
QPushButton#small {{ padding: 9px 18px; font-size: 12pt; font-weight: 600; border-radius: {R['md']}px; }}
QPushButton#winbtn, QPushButton#winclose {{ background: transparent; border: none; border-radius: {R['sm']}px; padding: 0;
                                            font-size: 13pt; color: {c['muted']}; }}
QPushButton#winbtn:hover {{ background: {c['hover']}; color: {c['text']}; }}
QPushButton#winbtn:pressed {{ background: {c['pressed']}; }}
QPushButton#winclose:hover {{ background: {c['btn_bad']}; color: {c['on_status']}; }}
QPushButton#winclose:pressed {{ background: {c['bad_pressed']}; color: {c['on_status']}; }}
/* кнопка-меню («Ещё ▾», «Отдельно ▾»): как вторичная кнопка, стрелка — в тексте */
QToolButton {{ background: {c['card2']}; border: 1px solid {c['border']}; border-radius: {R['md']}px;
               padding: 6px 14px; color: {c['text']}; }}
QToolButton:hover {{ background: {c['hover']}; border-color: {c['hover_border']}; }}
QToolButton:focus {{ border-color: {c['cyan']}; }}
QToolButton:pressed, QToolButton:open {{ background: {c['pressed']}; border-color: {c['cyan']}; }}
QToolButton:disabled {{ color: {c['disabled']}; border-color: {c['disabled_border']}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}
QToolButton#pill {{ border-radius: {R['pill']}px; padding: 6px 14px; font-size: 11pt; font-weight: 600; }}
/* поля ввода и выпадающие списки: одна высота, один фокус */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {c['card2']}; border: 1px solid {c['field_border']};
             border-radius: 8px; padding: 6px 10px; min-height: 20px; placeholder-text-color: {c['muted']};
             selection-background-color: {c['selection']}; selection-color: {c['text']}; }}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: {c['muted']}; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QComboBox:on {{ border: 1px solid {c['cyan']}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{ color: {c['disabled']};
             border-color: {c['disabled_border']}; }}
QComboBox::drop-down {{ width: 26px; }}
/* выбор не по умолчанию, о котором легко забыть (например «Начать с» не с первого этапа) — янтарём */
QComboBox[tone="warn"] {{ border-color: {c['amber']}; background: {c['chip_warn_bg']}; color: {c['chip_text_warn']}; }}
{_arrow_qss(c)}QComboBox QAbstractItemView {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 8px;
             selection-background-color: {c['selection']}; selection-color: {c['text']}; outline: none; padding: 4px; }}
QComboBox QAbstractItemView::item {{ padding: 6px 10px; min-height: 22px; border-radius: 6px; }}
QComboBox QAbstractItemView::item:hover {{ background: {c['hover']}; }}
QComboBox QAbstractItemView::item:selected {{ background: {c['selection']}; }}

/* контекстное меню полей (правый клик) */
QMenu {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 5px 18px 5px 12px; border-radius: 6px; background: transparent; }}
QMenu::item:selected {{ background: {c['selection']}; }}
QMenu::item:disabled {{ color: {c['disabled']}; }}
QMenu::icon {{ padding-left: 6px; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 6px; }}

/* журнал */
QTextEdit {{ placeholder-text-color: {c['muted']}; background: {c['log_bg']}; border: 1px solid {c['border']}; border-radius: 10px;
             font-family: '{FONT_MONO}'; font-size: 11pt; padding: 8px; }}
QTextEdit:focus {{ border-color: {c['hover_border']}; }}

/* прогресс */
QProgressBar {{ background: {c['card2']}; border: 1px solid {c['border']}; border-radius: 9px; min-height: 22px;
                text-align: center; font-weight: 700; }}
QProgressBar::chunk {{ background: {c['cyan']}; border-radius: 8px; }}

/* переключатель-бегунок */
QCheckBox {{ background: transparent; spacing: 8px; }}
QCheckBox::indicator {{ width: 32px; height: 16px; border-radius: 9px; background: {c['track']};
                       border: 1px solid {c['field_border']}; }}
QCheckBox::indicator:hover {{ border-color: {c['muted']}; }}
QCheckBox::indicator:checked {{ background: {c['cyan']}; border-color: {c['cyan']}; }}
QCheckBox::indicator:checked:hover {{ background: {c['accent_hover']}; }}
QCheckBox::indicator:focus {{ border-color: {c['cyan']}; }}
QCheckBox::indicator:disabled {{ background: {c['disabled_border']}; border-color: {c['disabled_border']}; }}
QCheckBox::indicator:checked:disabled {{ background: {c['start_dis_bg']}; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {c['disabled']}; }}

/* переключатель-радио: кольцо, выбранный — точка акцента */
QRadioButton {{ background: transparent; spacing: 8px; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 1px solid {c['field_border']};
                          background: {c['card2']}; }}
QRadioButton::indicator:hover {{ border-color: {c['cyan']}; }}
QRadioButton::indicator:focus {{ border-color: {c['cyan']}; }}
QRadioButton::indicator:checked {{ border-color: {c['cyan']}; background: qradialgradient(cx:0.5, cy:0.5, radius:0.5,
        fx:0.5, fy:0.5, stop:0 {c['cyan']}, stop:0.45 {c['cyan']}, stop:0.55 {c['card2']}, stop:1 {c['card2']}); }}
QRadioButton::indicator:disabled {{ border-color: {c['disabled_border']}; background: {c['card2']}; }}

    QScrollArea {{ border: none; background: transparent; }}
    QTabWidget#stationTabs::pane {{ border: none; }}
    QTabBar#stationBar::tab {{ background: {c['card']}; color: {c['caption']}; padding: 5px 13px;
        margin-right: 2px; border-bottom: 2px solid {c['border']}; }}
    QTabBar#stationBar::tab:hover {{ background: {c['hover']}; color: {c['text']}; }}
    QTabBar#stationBar::tab:selected {{ color: {c['text']}; background: {c['card2']};
        border-bottom: 2px solid {c['cyan']}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {c['track']}; border-radius: 4px; min-height: 28px; }}
QScrollBar::handle:horizontal {{ background: {c['track']}; border-radius: 4px; min-width: 28px; }}
QScrollBar::handle:hover {{ background: {c['muted']}; }}
QScrollBar::handle:pressed {{ background: {c['cyan']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* разделитель панелей: виден при наведении, акцент при перетаскивании (курсор ↔ ставит Qt) */
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: {c['border']}; }}
QSplitter::handle:pressed {{ background: {c['cyan']}; }}
""" + _skin_qss(c)


QSS = build_qss()


def is_dark():
    """Основа текущей темы тёмная."""
    return skins.SKINS[MODE].DARK if MODE in skins.SKINS else MODE == "dark"


def system_mode():
    """«Как в системе»: светлая или тёмная по настройке Windows (не узнать — тёмная)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return "light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "dark"
    except (ImportError, OSError):
        return "dark"


def set_mode(mode):
    """Переключить палитру (ключ TITLES: auto, light, dark, оформленные темы). Меняет C на месте: модули, уже взявшие C, видят новые цвета
    при отрисовке; словари, собранные при импорте, обновятся при следующем запуске раздела/программы."""
    global MODE, QSS
    if mode == "auto":
        mode = system_mode()
    if mode not in PALETTES:
        mode = "dark"
    MODE = mode
    C.clear()
    C.update(PALETTES[mode])
    QSS = build_qss()
    return mode


def _set_color_scheme(app):
    """Схема Qt по теме: системные заголовки окон и стандартные элементы — тёмные или светлые (Qt 6.8+)."""
    try:
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark if is_dark() else Qt.ColorScheme.Light)
    except (AttributeError, TypeError):           # старый Qt без setColorScheme — остаётся фильтр winframe
        pass


_TRANSLATOR = None


def _translation_dirs():
    import sys
    from PySide6.QtCore import QLibraryInfo
    dirs = [QLibraryInfo.path(QLibraryInfo.TranslationsPath)]
    try:
        import PySide6
        dirs.append(os.path.join(os.path.dirname(PySide6.__file__), "translations"))
    except Exception:                             # noqa: BLE001
        pass
    base = getattr(sys, "_MEIPASS", None)         # сборка PyInstaller: файл кладёт UTIFlasher.spec
    if base:
        dirs.append(os.path.join(base, "PySide6", "translations"))
    return [d for d in dirs if d]


def install_translator(app):
    """Русские стандартные элементы Qt: Да/Нет/Отмена, контекстное меню полей, диалог выбора файла.
    Один раз на приложение. Нет файла qtbase_ru.qm — остаются английские (без ошибки)."""
    global _TRANSLATOR
    if _TRANSLATOR is not None:
        return True
    from PySide6.QtCore import QTranslator
    tr = QTranslator(app)
    for d in _translation_dirs():
        if tr.load("qtbase_ru", d):
            app.installTranslator(tr)
            _TRANSLATOR = tr
            return True
    return False


def apply(app):
    """Общий шрифт, стиль Fusion (одинаково на всех ПК), общий QSS и цвет подсказок в пустых полях;
    русский перевод стандартных кнопок Qt; системные заголовки окон в цвет темы (uti/winframe.py)."""
    from PySide6.QtGui import QColor, QPalette
    load_fonts(MODE)
    global QSS
    install_translator(app)
    app.setStyle("Fusion")
    _set_color_scheme(app)                        # до палитры: смена схемы пересобирает палитру Qt
    if _arrows_ready():                           # стрелки-шевроны нарисованы — пересобрать QSS с ними
        QSS = build_qss()
    app.setFont(QFont([ui_font(), FONT_UI], 12))
    pal = app.palette()
    pal.setColor(QPalette.PlaceholderText, QColor(C["muted"]))
    app.setPalette(pal)
    app.setStyleSheet(QSS)
    cursors.install(app)                          # рука над кликабельным, часики/индикатор при операциях
    from . import winframe
    from . import backdrop
    skin = skins.SKINS.get(MODE)
    backdrop.install(app, skin if hasattr(skin, "backdrop") else None, C)     # рисунок фона оформленной темы
    winframe.install(app)                         # заголовки окон: новые — при показе, открытые — сразу


def titlebar(widget):
    """Покрасить системный заголовок окна по теме (для окон, показанных до apply)."""
    from . import winframe
    return winframe.paint(widget)


def set_state(widget, prop, value):
    """Динамическое свойство + перерисовка стиля (для [locked="true"] и подобных селекторов)."""
    widget.setProperty(prop, value)
    st = widget.style()
    st.unpolish(widget)
    st.polish(widget)


def card(layout_cls=QVBoxLayout, margins=(S["lg"], S["md"], S["lg"], S["md"]), spacing=S["md"]):
    f = QFrame()
    f.setObjectName("card")
    lay = layout_cls(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return f, lay


def caption(text):
    lbl = QLabel(text)                            # обычный регистр: подписи не капсом
    lbl.setObjectName("caption")
    return lbl


def brand(logo_text, title, subtitle=""):
    """Шапка раздела: монограмма-логотип, название и строка «версия · описание»."""
    w = QWidget()
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(S["md"])
    logo = Logo(logo_text, next((k for k, m in MONOGRAMS.items() if m == logo_text), None))   # иконка раздела
    row.addWidget(logo)
    col = QVBoxLayout()
    col.setSpacing(0)
    t = QLabel(title)
    t.setObjectName("title")
    col.addWidget(t)
    if subtitle:
        st = QLabel(subtitle)
        st.setObjectName("subtitle")
        col.addWidget(st)
        w.subtitle = st
    row.addLayout(col)
    w.title_label = t
    w.logo = logo
    return w


def section_brand(key, subtitle=""):
    """Шапка раздела по ключу: монограмма и название — те же, что на плитке стартового окна."""
    return brand(MONOGRAMS.get(key, "?"), LABELS.get(key, key), subtitle)


# ---- поток операторов: итог издалека, звук, панель задач, горячие клавиши, защита «Стоп» ----
def set_tone(widget, tone):
    """Тон итога у меток #big / #status / #chip: ok | err | busy | idle (цвета — в QSS выше)."""
    if widget.property("tone") != tone:
        set_state(widget, "tone", tone)


NEXT_HINT = "Отключите устройство и подключите следующее"


def notify(win, ok=None, sound_on=True):
    """Итог или ошибка: мигнуть кнопкой на панели задач (QApplication.alert) и звук (uti/sound.py).
    ok=True — успех, False — ошибка, None — нужно внимание. sound_on=False — только мигание."""
    try:
        from PySide6.QtWidgets import QApplication
        QApplication.alert(win)
    except Exception:                             # noqa: BLE001 — окно уже закрыто
        pass
    if sound_on:
        from . import sound
        (sound.attention if ok is None else sound.ok if ok else sound.error)()


def bind_keys(win, start_btn, enter_action=None):
    """F5 — «Старт» (если кнопка доступна), подсказка кнопки дополняется «(F5)».
    enter_action — Enter/Return для карточки ошибки: возвращает QShortcut-ы, их включают, пока карточка видна.
    Контекст — окно: F5 в полях ввода не мешает, Esc ничего не останавливает (его не перехватываем)."""
    from PySide6.QtGui import QKeySequence, QShortcut

    def start():
        if start_btn.isEnabled() and start_btn.isVisible():
            start_btn.click()
    f5 = QShortcut(QKeySequence(Qt.Key_F5), win)
    f5.setContext(Qt.WindowShortcut)
    f5.activated.connect(start)
    tip = start_btn.toolTip()
    if "F5" not in tip:
        start_btn.setToolTip((tip + "\n" if tip else "") + "Клавиша: F5")
    enters = []
    if enter_action is not None:
        for key in (Qt.Key_Return, Qt.Key_Enter):
            sc = QShortcut(QKeySequence(key), win)
            sc.setContext(Qt.WindowShortcut)
            sc.setEnabled(False)
            sc.activated.connect(enter_action)
            enters.append(sc)
    return f5, enters


def ask_stop(win, busy, text="Устройство в середине этапа. Остановить сейчас?"):
    """«Стоп»: если устройство в работе — подтверждение («Нет» по умолчанию, Esc = «Нет»); иначе сразу True."""
    if not busy:
        return True
    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox(QMessageBox.Question, "Остановить?", text, QMessageBox.Yes | QMessageBox.No, win)
    box.button(QMessageBox.Yes).setText("Остановить")
    box.button(QMessageBox.No).setText("Продолжить работу")
    box.setDefaultButton(QMessageBox.No)
    box.setEscapeButton(QMessageBox.No)
    box.exec()
    return box.clickedButton() is box.button(QMessageBox.Yes)
