"""Виджеты Камеры: переключатель, кольцо прогресса, плитки, строки этапов и файлов, заголовок."""

import os

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from ..settings import STEP_TITLES
from .common import C, caption, theme, uw


# ------------------------------------------------------------------ виджеты
class Toggle(QCheckBox):
    """Переключатель с бегунком (вместо стандартного квадратика)."""

    def __init__(self, text=""):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self):
        fm = self.fontMetrics()
        return QSize(40 + (fm.horizontalAdvance(self.text()) + 10 if self.text() else 0), 22)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, en = self.isChecked(), self.isEnabled()
        track = QColor(C["cyan"] if on else C["track"])
        if not en:
            track.setAlpha(90)
        y = (self.height() - 20) / 2
        # выключенный — с контрастной рамкой (≥ 3:1 к карточке), иначе дорожка сливается с фоном
        p.setPen(Qt.NoPen if on or not en else QPen(QColor(C.get("field_border", C["track"])), 1))
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0.5, y + 0.5, 37, 19), 9.5, 9.5)
        p.setBrush(QColor(C["on_accent"] if on else C["info"]))
        p.drawEllipse(QRectF(20 if on else 2, y + 2, 16, 16))
        if self.text():
            p.setPen(QColor(C["text"] if en else C["muted"]))
            p.drawText(QRectF(48, 0, self.width() - 48, self.height()), Qt.AlignVCenter, self.text())


class Ring(QWidget):
    """Кольцо прогресса: в работе — акцент, итог — «ГОТОВО» (зелёный) / «ОШИБКА» (красный) крупно."""

    def __init__(self):
        super().__init__()
        self.pct, self.text = 0, "Ожидание устройства"
        self.color_ok = None
        self.setMinimumSize(190, 190)

    def set(self, pct, text=None):
        self.pct = max(0, min(100, int(pct)))
        if text is not None:
            self.text = text
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        side = min(self.width(), self.height()) - 16
        r = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        pen = QPen(QColor(C["ring_track"]), 12)
        p.setPen(pen)
        p.drawEllipse(r)
        # цвет — смысл, а не украшение: в работе сплошной акцент, успех зелёный, ошибка красная
        col = QColor(C["cyan"] if self.color_ok is None else C["green"] if self.color_ok else C["red"])
        pct = 100 if self.color_ok is False and not self.pct else self.pct   # ошибка видна и на 0 %
        if pct:
            pen = QPen(col, 12)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawArc(r, 90 * 16, -int(pct * 3.6 * 16))
        inner = r.adjusted(22, 0, -22, 0)
        if self.color_ok is not None:
            # итог издалека: «ГОТОВО» / «ОШИБКА» крупно и цветом, процент и пояснение — мельче
            word = "ГОТОВО" if self.color_ok else "ОШИБКА"
            f = QFont(theme.FONT_UI, 18, QFont.Bold)
            while f.pointSize() > 12 and QFontMetrics(f).horizontalAdvance(word) > inner.width():
                f.setPointSize(f.pointSize() - 1)
            p.setFont(f)
            p.setPen(col)
            p.drawText(r.adjusted(0, -10, 0, -10), Qt.AlignCenter, word)
            paused = not self.color_ok and "Пауза" in self.text
            sub = "поток на паузе" if paused else f"{self.pct}%"
            p.setPen(QColor(C["caption"]))
            p.setFont(QFont(theme.FONT_UI, 10, QFont.DemiBold))
            p.drawText(r.adjusted(14, 34, -14, 34), Qt.AlignCenter, sub)
            return
        p.setPen(QColor(C["text"]))
        p.setFont(QFont(theme.FONT_MONO, 22, QFont.Bold))
        p.drawText(r.adjusted(0, -18, 0, -18), Qt.AlignCenter, f"{self.pct}%")
        p.setPen(QColor(C["caption"]))
        p.setFont(QFont(theme.FONT_UI, 10, QFont.DemiBold))
        p.drawText(r.adjusted(14, 30, -14, 30), Qt.AlignCenter | Qt.TextWordWrap, self.text)


class Stat(QFrame):
    def __init__(self, title, value="00:00:00"):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(4)
        self.title = caption(title)
        self.full_title = title
        lay.addWidget(self.title)
        self.value = QLabel(value)
        self.value.setObjectName("mono")
        lay.addWidget(self.value)

    def set(self, text):
        self.value.setText(text)


class StageItem(uw.StageRow):
    """Строка этапа Камеры — общий вид всех разделов (uti/widgets.StageRow): значок слева, текст нейтральный."""

    def __init__(self, step):
        super().__init__(STEP_TITLES[step])


class FileRow(QFrame):
    """Строка выбора файла: значок, название, путь, статус, кнопка «Выбрать», переключатель этапа."""

    def __init__(self, title, step, filt, on_change):
        super().__init__()
        self.setObjectName("row")
        self.setMinimumHeight(60)                 # две строки текста + кнопки: на маленьком экране строка не сжимается
        self.step, self.filt, self.on_change = step, filt, on_change
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.title = QLabel(title)
        self.title.setObjectName("rowTitle")
        self.path_lbl = QLabel()
        self.path_lbl.setObjectName("rowPath")
        # длинное имя файла не растягивает окно: обрезается по ширине строки (полный путь — в подсказке)
        from PySide6.QtWidgets import QSizePolicy
        for lbl in (self.title, self.path_lbl):
            lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            lbl.setMinimumWidth(120)
        col.addWidget(self.title)
        col.addWidget(self.path_lbl)
        lay.addLayout(col, 1)
        self.chip = QLabel()
        self.chip.setObjectName("chip")
        lay.addWidget(self.chip)
        self.pick = QPushButton("Выбрать…")
        self.pick.setObjectName("pick")
        self.pick.clicked.connect(self.choose)
        lay.addWidget(self.pick)
        self.enabled = Toggle()
        self.enabled.setToolTip("Выполнять этот этап")
        self.enabled.toggled.connect(lambda _: self.on_change())
        lay.addWidget(self.enabled)
        self.path = ""                            # выбор оператора (локальный файл)
        self.site_path = ""                       # файл из «Профиля камер» сайта — главнее локального

    def effective(self):
        return self.site_path or self.path

    def set_path(self, path):
        self.path = path or ""
        self._show()

    def set_site(self, path):
        self.site_path = path or ""
        self.pick.setEnabled(not self.site_path)
        self._show()

    def _show(self):
        if self.site_path:
            self.path_lbl.setText(f"с сайта: {os.path.basename(self.site_path)}")
            self.path_lbl.setToolTip("Файл задан на сайте учёта (Администрирование → Профиль камер).\n"
                                     f"Свой файл: {self.path or 'не выбран'}")
        else:
            self.path_lbl.setText(os.path.basename(self.path) if self.path else "файл не выбран")
            self.path_lbl.setToolTip(self.path)
        self.refresh()

    def refresh(self):
        p = self.effective()
        if not self.enabled.isChecked():
            self._chip("Отключено", "")
        elif p and os.path.isfile(p):
            self._chip("Готов", "ok")
        else:
            self._chip("Нет файла", "err")

    def _chip(self, text, tone):
        """Чип файла: цвета — общий QSS по tone (ok / err / без тона — приглушённый)."""
        self.chip.setText(text)
        theme.set_tone(self.chip, tone)

    def choose(self):
        start = os.path.dirname(self.path) if self.path else r"C:/example/camera"
        path, _ = QFileDialog.getOpenFileName(self, f"Выберите: {self.title.text()}", start, self.filt)
        if path:
            self.set_path(os.path.normpath(path))
            self.on_change()


class TitleBar(QWidget):
    """Шапка окна: тянуть — перемещает окно, двойной клик — развернуть/восстановить."""

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.window().windowHandle():
            self.window().windowHandle().startSystemMove()
            return
        super().mousePressEvent(ev)

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            window = self.window()
            if hasattr(window, "toggle_max"):
                window.toggle_max()
            elif window.isMaximized():
                window.showNormal()
            else:
                window.showMaximized()
