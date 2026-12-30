"""Виджеты MANET: строка этапа, строка пути к файлу."""

import os

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from ..steps import STEP_TITLES, resolve
from .common import uw


# ---------------- окно ----------------

class StageRow(uw.StageRow):
    """Строка этапа — общий вид всех разделов (uti/widgets.StageRow): значок слева, текст нейтральный,
    активный — жирный, ошибка — красным текстом. .state и .set(state) — как раньше."""

    def __init__(self, step):
        super().__init__(STEP_TITLES[step])


class PathRow(QWidget):
    def __init__(self, title, value, folder, filt=""):
        super().__init__()
        self.folder, self.filt = folder, filt
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        top = QHBoxLayout()
        top.addWidget(QLabel(title))
        top.addStretch(1)
        b = QPushButton("Выбрать")
        b.setObjectName("pick")
        b.clicked.connect(self.choose)
        top.addWidget(b)
        lay.addLayout(top)
        self.edit = QLineEdit(value)
        lay.addWidget(self.edit)
        self.info = QLabel()
        self.info.setObjectName("muted")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)

    def choose(self):
        start = resolve(self.edit.text()) or ""
        if self.folder:
            p = QFileDialog.getExistingDirectory(self, "Папка с лицензиями", start)
        else:
            p, _ = QFileDialog.getOpenFileName(self, "Файл", os.path.dirname(start), self.filt)
        if p:
            self.edit.setText(p.replace("\\", "/"))

    def value(self):
        return self.edit.text().strip()
