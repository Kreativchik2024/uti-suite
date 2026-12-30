"""Оформление автономного прототипа. Настройки 1.x не используются."""
import json
import sys
from types import SimpleNamespace
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QPushButton

from uti import icons, theme

SETTINGS = Path(sys.executable if getattr(sys, "frozen", False) else __file__).with_name("preview-appearance.json")
LAYOUTS = {"tiles": "Плитки", "side": "Боковое меню", "compact": "Компактная",
           "operator": "Оператор · полный экран (F11)"}
NEW = {
    "classic": ("Classic 2.0", "10161f 192330 29394e 2b394b eef4fc a7b8cc 61ddc5 092821 ffca7e", 14),
    "industrial": ("Industrial Pro", "191b1d 25282b 34383b 50555b f5f5f4 c6c8c9 ff943f 241507 ffd473", 3),
    "fluent": ("Fluent", "e6edf9 f9fbff e7eef9 c8d6eb 17243b 475d79 095cc4 ffffff 92420a", 12),
    "cyber": ("Cyber Tech", "05091a 0c1530 162450 22568a edf7ff a4bedf 32efff 031620 ffad62", 6),
    "minimal": ("Minimal Pro", "f7f8f8 ffffff eff2f2 dfe4e5 172421 52625d 076452 ffffff 92400e", 9),
    "control": ("Control Center", "101329 1c2140 303762 404978 f5f5ff b9c3e5 b1acff 16113d ffc984", 18),
    "win98": ("Windows 98", "008080 c0c0c0 c0c0c0 808080 000000 303030 000080 ffffff 800000", 0),
}
THEMES = {**{k: v[0] for k, v in NEW.items()}, **theme.TITLES}


def palette(key):
    if key in NEW:
        _, values, radius = NEW[key]
        fields = "bg card card2 border text muted cyan on_accent amber".split()
        colors = dict(zip(fields, ("#" + x for x in values.split()), strict=True))
        font = {"industrial": "Bahnschrift", "cyber": "Consolas", "win98": "Tahoma"}.get(key, "Segoe UI")
        return colors, radius, font
    mode = theme.system_mode() if key == "auto" else key
    skin = theme.skins.SKINS.get(mode)
    return theme.PALETTES[mode], 12, getattr(skin, "FONT", "Segoe UI")


WIN98 = """
QDialog { background: #c0c0c0; }
QFrame#card, QFrame#tile, QPushButton, QPushButton#start, QComboBox::drop-down {
    background: #c0c0c0; color: black; border: 2px solid;
    border-color: white #404040 #404040 white; border-radius: 0;
}
QLabel#title, QFrame#tile QLabel#tileTitle {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #000080, stop:1 #1084d0);
    color: white; font-weight: 700; padding: 2px 6px;
}
QLabel#brand, QLabel#warningBanner, QLabel#serial { color: white; font-weight: 700; }
QLabel#number, QListWidget, QComboBox, QComboBox QAbstractItemView, QProgressBar {
    background: white; color: black; border: 2px solid; border-color: #606060 white white #606060;
    padding: 2px 5px;
}
QLabel#number { font-family: "Courier New"; color: #000080; }
QListWidget { font-family: "Courier New"; }
QPushButton, QPushButton#start { font-weight: 400; }
QPushButton:focus, QPushButton#start:focus, QPushButton#start:hover, QPushButton:hover {
    border-color: white black black white; color: #000080;
}
QPushButton:pressed, QPushButton#start:pressed, QPushButton:checked {
    background: #dedede; color: black; border-color: #404040 white white #404040;
}
QProgressBar { background: #c0c0c0; padding: 2px; }
QProgressBar::chunk { width: 10px; margin-right: 2px; background: #000080; }
"""


def register_station_themes():
    """Дополнить полные палитры штатных окон, сохранив цвета предупреждений и ошибок."""
    for key in NEW:
        colors, radius, font = palette(key)
        dark = key not in {"minimal", "fluent", "win98"}
        base = theme.PALETTES["dark" if dark else "light"]
        theme.PALETTES[key] = {**base, **colors, "log_bg": colors["card"],
                               "hover": colors["card2"], "track": colors["border"]}
        qss = WIN98 if key == "win98" else (
            f"QFrame#card, QFrame#tile {{ border-radius: {radius}px; }}"
            f"QPushButton {{ border-radius: {min(radius, 9)}px; }}")
        theme.skins.SKINS[key] = SimpleNamespace(DARK=dark, FONT=font, TITLE=NEW[key][0],
                                                COLORS=colors, qss=lambda _, style=qss: style)


def stylesheet(key, layout):
    if key in theme.TITLES:
        theme.load_fonts(key)
    c, r, font = palette(key)
    compact = layout == "compact"
    large = layout == "operator"
    edge = "border-left: 4px solid " + c["cyan"] + ";" if key == "industrial" else ""
    skin = theme.skins.SKINS.get(key) if key not in NEW else None
    extra = skin.qss(c) if skin else WIN98 if key == "win98" else ""
    return f"""
    QWidget {{ background: transparent; color: {c['text']}; font: {13 if compact else 15}px "{font}"; }}
    QWidget#preview, QDialog, QComboBox QAbstractItemView {{ background: {c['bg']}; }}
    QFrame#card, QFrame#tile {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: {r}px; {edge} }}
    QLabel#title {{ font-size: {32 if large else 22 if compact else 26}px; font-weight: 700; }}
    QLabel#number {{ font-size: {40 if large else 24 if compact else 32}px; font-weight: 600; }}
    QLabel#heading, QLabel#brand, QLabel#tileTitle {{ font-size: {21 if large else 16 if compact else 18}px; font-weight: 600; }}
    QLabel#muted {{ color: {c['muted']}; font-size: {13 if compact else 14}px; }}
    QLabel#accent, QLabel#serial {{ color: {c['cyan']}; font-weight: 600; }}
    QLabel#warning, QLabel#warningBanner {{ color: {c['amber']}; font-weight: 600; }}
    QPushButton, QComboBox {{ background: {c['card2']}; border: 1px solid {c['border']};
        padding: {4 if compact else 8}px 12px; border-radius: {min(9,r)}px; font-weight: 600; }}
    QPushButton#start, QPushButton:checked, QAbstractItemView::item:selected {{
        background: {c['cyan']}; color: {c['on_accent']}; border-color: {c['cyan']}; }}
    QPushButton:hover, QPushButton:focus, QComboBox:focus {{ border-color: {c['cyan']}; }}
    QPushButton#start:hover, QPushButton#start:focus {{ border-color: {c['text']}; }}
    QPushButton:pressed {{ background: {c['border']}; color: {c['text']}; }}
    QProgressBar {{ background: {c['border']}; border: none; border-radius: {min(r,5)}px; }}
    QProgressBar::chunk {{ background: {c['cyan']}; border-radius: {min(r,5)}px; }}
    QListWidget {{ border: none; }}
    QListWidget::item {{ padding: 5px 0; }}
    QComboBox QAbstractItemView {{ selection-background-color: {c['cyan']}; selection-color: {c['on_accent']}; }}
    """ + extra


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return data


def classic_selected(path):
    return _read(path).get("classic_dashboard") is True


def read_settings(path):
    data = _read(path)
    return (next((k for k in THEMES if k == data.get("theme")), "classic"),
            next((k for k in LAYOUTS if k == data.get("layout")), "tiles"),
            data.get("motion") is True)


def save_settings(path, key, layout, motion, classic_dashboard=False):
    output = QSaveFile(str(path))
    payload = json.dumps(dict(theme=key, layout=layout, motion=motion,
                              classic_dashboard=classic_dashboard)).encode()
    return (output.open(QIODevice.WriteOnly) and output.write(payload) == len(payload)
            and output.commit())


class Personalization(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("Персонализация")
        form = QFormLayout(self)
        form.setContentsMargins(20, 20, 20, 20)
        form.setSpacing(14)
        self.themes = QComboBox()
        self.themes.setMaxVisibleItems(12)
        for key, name in THEMES.items():
            swatch = QPixmap(18, 18)
            swatch.fill(QColor(palette(key)[0]["cyan"]))
            icon = icons.icon("theme_" + key, 18) if key in theme.TITLES else QIcon(swatch)
            self.themes.addItem(icon, name, key)
        self.layouts = QComboBox()
        for key, name in LAYOUTS.items():
            self.layouts.addItem(name, key)
        self.motion = QCheckBox("Плавная смена темы")
        form.addRow("Тема", self.themes)
        form.addRow("Компоновка", self.layouts)
        form.addRow(self.motion)
        close = QPushButton("Готово")
        close.clicked.connect(self.accept)
        form.addRow(close)
        self.themes.currentIndexChanged.connect(self.apply)
        self.layouts.currentIndexChanged.connect(self.apply)
        self.motion.toggled.connect(self.apply)

    def sync(self, key, layout, motion):
        for widget, value in ((self.themes, key), (self.layouts, layout), (self.motion, motion)):
            widget.blockSignals(True)
            if widget is self.motion:
                widget.setChecked(value)
            else:
                widget.setCurrentIndex(widget.findData(value))
            widget.blockSignals(False)

    def apply(self):
        self.parent().personalize(self.themes.currentData(), self.layouts.currentData(),
                                  self.motion.isChecked())
