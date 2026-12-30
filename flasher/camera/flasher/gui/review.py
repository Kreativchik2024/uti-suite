"""Оценка снимков оператором: плитки, просмотр, диалог проверки."""

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .common import C, dark_titlebar


# ------------------------------------------------------------------ оценка снимков
class ImageTile(QWidget):
    """Снимок с подписью; клик — открыть в полном размере."""

    def __init__(self, path, title, height):
        super().__init__()
        self.path = path
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        cap = QLabel(title)
        cap.setStyleSheet("font-weight: 700;")
        lay.addWidget(cap)
        self.img = QLabel()
        self.img.setAlignment(Qt.AlignCenter)
        self.img.setStyleSheet(f"background: {C['log_bg']}; border: 1px solid {C['border']}; border-radius: 8px;")
        pm = QPixmap(path) if path and os.path.exists(path) else QPixmap()
        if pm.isNull():
            self.img.setText("нет снимка")
            self.img.setFixedHeight(height)
        else:
            self.img.setPixmap(pm.scaledToHeight(height, Qt.SmoothTransformation))
            self.img.setCursor(Qt.PointingHandCursor)
            self.img.setToolTip("Открыть в полном размере")
        lay.addWidget(self.img)

    def mouseReleaseEvent(self, ev):
        # Внешний просмотрщик забирает фокус у кнопок оценки.
        if ev.button() == Qt.LeftButton and self.path and os.path.exists(self.path):
            viewer = ImageViewer(self.path, self.window())
            dark_titlebar(viewer)
            viewer.exec()


class ImageViewer(QDialog):
    """Снимок во весь экран; клик / Esc / пробел — закрыть."""

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.setWindowTitle(os.path.basename(path))
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lbl = QLabel()
        lbl.setAlignment(Qt.AlignCenter)
        scr = (parent.screen() if parent else QApplication.primaryScreen()).availableGeometry()
        pm = QPixmap(path)
        if not pm.isNull():
            pm = pm.scaled(int(scr.width() * 0.9), int(scr.height() * 0.85), Qt.KeepAspectRatio,
                           Qt.SmoothTransformation)
        lbl.setPixmap(pm)
        lbl.setToolTip("Клик — закрыть")
        lay.addWidget(lbl)

    def mouseReleaseEvent(self, ev):
        self.accept()

    def keyPressEvent(self, ev):
        self.accept()


class ReviewDialog(QDialog):
    """Снимки и кнопки «Всё хорошо» / «Брак». В режиме разметки — ещё «Пропустить» и «Закончить»."""

    def __init__(self, req, parent=None, labeling=False, progress=""):
        super().__init__(parent)
        self.answer = None
        kind = req["kind"]
        head = req["title"]
        if req.get("number"):
            head += f" · устройство №{req['number']}"
        if req.get("serial"):
            head += f" · {req['serial']}"
        self.setWindowTitle(head)
        self.setWindowFlags((self.windowFlags() | Qt.WindowStaysOnTopHint) & ~Qt.WindowCloseButtonHint)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        t = QLabel(head + (f"({progress})" if progress else ""))
        t.setObjectName("title")
        lay.addWidget(t)
        q = QLabel(req.get("question") or
                   ("Есть ли на картинке шум / «зерно»?" if kind == "thermal" else
                    "Зум приближает и возвращается, картинка «после» такая же резкая, как «до»?"))
        q.setWordWrap(True)
        q.setStyleSheet(f"color: {C['cyan']}; font-weight: 600;")
        lay.addWidget(q)
        row = QHBoxLayout()
        row.setSpacing(10)
        # размер снимков — по экрану (масштаб Windows 125–150% делает экран «уже»)
        scr = (parent.screen() if parent else QApplication.primaryScreen()).availableGeometry()
        n = max(1, len(req["images"]))
        aspect = 0.0                                                     # сумма ширина/высота всех кадров
        for p in req["images"]:
            pm = QPixmap(p) if p and os.path.exists(p) else QPixmap()
            aspect += pm.width() / pm.height() if not pm.isNull() and pm.height() else 16 / 9
        by_w = int((scr.width() - 80 - 10 * (n - 1)) / aspect)          # все кадры в ширину экрана
        by_h = scr.height() - 360                                        # заголовок, подсказки, кнопки
        h = max(140, min(440 if kind == "thermal" else 300, by_w, by_h))
        caps = req.get("captions") or [""] * len(req["images"])
        for path, cap in zip(req["images"], caps):
            row.addWidget(ImageTile(path, cap, h))
        lay.addLayout(row)
        for key in ("where", "hint"):
            if req.get(key):
                lbl = QLabel(req[key])
                lbl.setWordWrap(True)
                lbl.setObjectName("subtitle")
                lay.addWidget(lbl)
        prob = req.get("prob")
        if prob is not None:
            good = prob >= 0.5
            m = QLabel(f"Модель считает: {'всё хорошо' if good else 'БРАК'} ({max(prob, 1 - prob) * 100:.0f}%)")
            m.setStyleSheet(f"color: {C['green'] if good else C['red']}; font-weight: 700;")
            lay.addWidget(m)
        tip = QLabel("Клавиши: 1 — всё хорошо, 2 — брак" + (", 3 — пропустить" if labeling else "")
                     + ". Клик по снимку — крупно.")
        tip.setObjectName("subtitle")
        lay.addWidget(tip)
        btns = QHBoxLayout()
        buttons = [("Всё хорошо   [1]", "good", "good"),
                   ("Брак" + ("  (есть шум)" if kind == "thermal" else "") + "  [2]", "bad", "bad")]
        if labeling:
            buttons += [("Пропустить  [3]", "skip", ""), ("Закончить", "finish", "")]
        elif req.get("retake"):
            buttons.append(("Переснять", "retake", ""))
        for text, ans, style in buttons:
            b = QPushButton(text)
            if style:
                b.setObjectName(style)
            b.setMinimumHeight(46)
            b.setAutoDefault(False)
            b.setDefault(False)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, a=ans: self._answer(a))
            btns.addWidget(b, 1 if style else 0)
        lay.addLayout(btns)
        self.keys = {Qt.Key_1: "good", Qt.Key_2: "bad"}
        if labeling:
            self.keys[Qt.Key_3] = "skip"

    def showEvent(self, ev):
        super().showEvent(ev)
        # по центру экрана и целиком на экране, с фокусом (окно открывается из рабочего потока)
        scr = self.screen().availableGeometry()
        self.adjustSize()
        g = self.frameGeometry()
        g.moveCenter(scr.center())
        self.move(max(scr.left(), g.left()), max(scr.top(), g.top()))
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, ev):
        ans = self.keys.get(ev.key())
        if ans and not ev.isAutoRepeat():
            self._answer(ans)
            return
        super().keyPressEvent(ev)

    def _answer(self, a):
        if self.answer is not None:                   # двойной клик / клавиша — один ответ
            return
        self.answer = a
        self.accept()

    def reject(self):                        # Esc / закрытие без ответа — не закрываем
        if self.answer is not None:
            super().reject()

    def force_close(self):
        self.answer = self.answer or "stop"
        super().reject()
