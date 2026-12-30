"""Автономный макет 2.0. Только Qt и локальные значки."""
import sqlite3
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QPropertyAnimation
from PySide6.QtGui import QIcon, QKeySequence, QShortcut, QPainter
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget,
    QProgressBar, QPushButton, QStackedWidget, QVBoxLayout, QWidget, QGraphicsOpacityEffect,
    QComboBox, QMessageBox,
)
import appearance as ui
from demo_sections import SECTIONS, classic_page
from uti import backdrop, skins, history

ASSETS = Path(__file__).parent / "assets"
STAGES = SECTIONS[0].stages


def label(text, role=""):
    widget = QLabel(text)
    widget.setObjectName(role)
    return widget


def panel():
    box = QFrame()
    box.setObjectName("card")
    layout = QVBoxLayout(box)
    layout.setContentsMargins(20, 11, 20, 11)
    layout.setSpacing(8)
    return box, layout


def button(text, action, primary=False):
    btn = QPushButton(text)
    btn.setCursor(Qt.PointingHandCursor)
    if primary:
        btn.setObjectName("start")
    btn.clicked.connect(action)
    return btn


class Preview(QWidget):
    def __init__(self, settings=ui.SETTINGS):
        super().__init__()
        self.settings = settings
        self.db = settings.parent / "data" / "demo.sqlite3"
        self.section = SECTIONS[0]
        self.classic = None
        self.setObjectName("preview")
        self.icons = []
        self.background = self.overlay = None
        self.mode = self.key = None
        self.previous = "tiles"
        self.setWindowTitle("УТИ Флешер 2.0  ·  Демонстрация")
        self.setWindowIcon(QIcon(str(ASSETS / "icon.ico")))
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 18, 26, 16)
        root.setSpacing(14)
        top = QHBoxLayout()
        top.addWidget(label("УТИ", "brand"))
        self.version = QComboBox()
        self.version.setAccessibleName("Интерфейс")
        self.version.addItems(["2.0 Beta", "Главная 1.3.44"])
        self.version.setCurrentIndex(int(ui.classic_selected(settings)))
        top.addWidget(self.version)
        top.addStretch()
        top.addWidget(label("ДЕМО · офлайн", "warningBanner"))
        self.options = ui.Personalization(self)
        top.addSpacing(12)
        top.addWidget(button("Диагностика", self.diagnostics))
        top.addWidget(button("Персонализация", self.options.show))
        root.addLayout(top)
        self.warning = label("Не удалось сохранить настройки оформления", "warning")
        self.warning.hide()
        root.addWidget(self.warning)
        body = QHBoxLayout()
        root.addLayout(body, 1)
        self.sidebar, menu = panel()
        self.fold = button("«  Свернуть", self.fold_menu)
        self.fold.setCheckable(True)
        menu.addWidget(self.fold)
        self.links = [button("Главная", self.home)]
        for i, section in enumerate(SECTIONS):
            self.links.append(button(section.title, lambda _=False, idx=i: self.show_section(idx)))
        for link in self.links:
            link.setCheckable(True)
            menu.addWidget(link)
        menu.addStretch()
        body.addWidget(self.sidebar)
        self.pages = QStackedWidget()
        body.addWidget(self.pages, 1)
        self.timer = QTimer(self)
        self.timer.setInterval(180)
        self.timer.timeout.connect(self.advance)
        self.pages.addWidget(self.dashboard())
        self.pages.addWidget(self.camera())
        self.version.currentIndexChanged.connect(self.change_version)
        self.pages.currentChanged.connect(self.mark_page)
        self.mark_page()
        QShortcut(QKeySequence("Esc"), self, activated=self.escape)
        QShortcut(QKeySequence("F11"), self, activated=self.fullscreen)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.options.show)
        screen = self.screen().availableGeometry()
        self.resize(min(1060, screen.width() - 24), min(710, screen.height() - 54))
        self.personalize(*ui.read_settings(settings), save=False)
        self.home()

    def mark_page(self):
        self.update()
        active = 1 + SECTIONS.index(self.section) if self.pages.currentIndex() == 1 else 0
        for index, link in enumerate(self.links):
            link.setChecked(index == active)

    def closeEvent(self, event):
        self.timer.stop()
        self.clear_overlay()
        self.options.close()
        super().closeEvent(event)

    def fold_menu(self):
        folded = self.fold.isChecked()
        self.fold.setText("»" if folded else "«  Свернуть")
        self.fold.setToolTip("Развернуть меню" if folded else "Свернуть меню")
        names = ["Главная"] + [s.title for s in SECTIONS]
        for link, name, short in zip(self.links, names, ("Г", "К", "МС", "ПК", "Р")):
            link.setText(short if folded else name)
            link.setToolTip(name)

    def escape(self):
        if self.mode == "operator":
            self.fullscreen()
        else:
            self.home()

    def fullscreen(self):
        target = self.previous if self.mode == "operator" else "operator"
        self.personalize(self.key, target, self.motion)

    def personalize(self, key, mode, motion, save=True):
        self.clear_overlay()
        snapshot = self.grab() if motion and self.isVisible() and key != self.key else None
        operator = mode == "operator"
        if operator and self.mode != "operator":
            self.previous = self.mode or "tiles"
            self.was_maximized = self.isMaximized()
            self.setWindowState(self.windowState() | Qt.WindowFullScreen)
        elif not operator and self.mode == "operator":
            self.setWindowState(Qt.WindowMaximized if self.was_maximized else Qt.WindowNoState)
        self.key, self.mode, self.motion = key, mode, motion
        self.options.sync(key, mode, motion)
        self.colors = ui.palette(key)[0]
        self.background = None
        self.setStyleSheet(ui.stylesheet(key, mode))
        compact = mode == "compact"
        self.arrange_devices(compact)
        self.sidebar.setVisible(mode == "side" and not self.version.currentIndex())
        self.history.setVisible(not compact and not operator)
        self.journal.setVisible(not operator)
        self.back.setVisible(mode != "side" or bool(self.version.currentIndex()))
        self.layout().setContentsMargins(*((12, 8, 12, 8) if compact else (24, 14, 24, 14)))
        self.layout().setSpacing(6 if compact else 12)
        self.bar.setFixedHeight(24 if operator else 21 if key == "win98" else 10)
        self.percent.setStyleSheet("font-size: 54px; font-weight: 700" if operator else "")
        for svg, data in self.icons:
            color = self.colors["cyan"]
            svg.load(data.replace(b"currentColor", color.encode()))
            size = 25 if compact else 48 if operator else 38
            svg.setFixedSize(size, size)
        if hasattr(self, "tick"):
            self.refresh()
        if save:
            self.save_options()
        if snapshot is not None:
            self.fade(snapshot)
        self.update()

    def save_options(self):
        self.warning.setText("Не удалось сохранить настройки оформления")
        self.warning.setVisible(not ui.save_settings(self.settings, self.key, self.mode, self.motion,
                                                     self.version.currentIndex() == 1))

    def change_version(self):
        self.home()
        self.save_options()

    def arrange_devices(self, compact):
        for box in self.devices:
            self.device_grid.removeWidget(box)
        for i in range(4):
            self.device_grid.setRowStretch(i, int(not compact and i < 2))
        self.device_grid.setColumnStretch(1, int(not compact))
        self.device_grid.setSpacing(6 if compact else 12)
        for i, box in enumerate(self.devices):
            box.layout().setDirection(QBoxLayout.LeftToRight if compact else QBoxLayout.TopToBottom)
            margins = (16, 5, 16, 5) if compact else (20, 11, 20, 11)
            box.layout().setContentsMargins(*margins)
            self.device_grid.addWidget(box, *divmod(i, 1 if compact else 2))
        self.dashboard_layout.setAlignment(Qt.AlignTop if compact else Qt.Alignment())
        self.dashboard_layout.setStretch(2, 0 if compact else 3)

    def paintEvent(self, event):
        skin = skins.SKINS.get(self.key)
        if not hasattr(skin, "backdrop"):
            return super().paintEvent(event)
        size = (self.width(), self.height(), self.devicePixelRatioF(), self.pages.currentIndex() == 0)
        if not self.background or self.background[0] != size:
            self.background = size, backdrop.render(skin, self.colors, *size)
        with QPainter(self) as painter:
            painter.drawPixmap(0, 0, self.background[1])

    def clear_overlay(self):
        if self.overlay is not None:
            self.animation.stop()
            self.overlay.hide()
            self.overlay.deleteLater()
            self.overlay = None

    def fade(self, snapshot):
        self.overlay = QLabel(self)
        self.overlay.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.overlay.setPixmap(snapshot)
        self.overlay.setGeometry(self.rect())
        effect = QGraphicsOpacityEffect(self.overlay)
        self.overlay.setGraphicsEffect(effect)
        self.animation = QPropertyAnimation(effect, b"opacity", self.overlay)
        self.animation.setDuration(160)
        self.animation.setStartValue(1.0)
        self.animation.setEndValue(0.0)
        self.animation.finished.connect(self.clear_overlay)
        self.overlay.show()
        self.animation.start()

    def dashboard(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.dashboard_layout = layout
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(label("Обзор смены", "title"))
        stats = QHBoxLayout()
        self.stats = []
        for name in ("Успешно", "Ошибки", "Среднее время", "За текущий час"):
            box, col = panel()
            col.addWidget(label(name, "muted"))
            self.stats.append(label("—", "number"))
            col.addWidget(self.stats[-1])
            stats.addWidget(box, 1)
        layout.addLayout(stats)
        grid = QGridLayout()
        self.device_grid = grid
        self.devices = []
        grid.setColumnStretch(0, 1)
        grid.setSpacing(12)
        self.counts = []
        for i, section in enumerate(SECTIONS):
            box, col = panel()
            box.setObjectName("tile")
            box.setProperty("locked", False)
            self.devices.append(box)
            row = QHBoxLayout()
            svg = QSvgWidget()
            data = (ASSETS / "icons" / f"{section.icon}.svg").read_bytes()
            self.icons.append((svg, data))
            row.addWidget(svg)
            row.addSpacing(6)
            row.addWidget(label(section.title, "tileTitle"))
            row.addStretch()
            self.counts.append(label("Успешно: 0", "muted"))
            row.addWidget(self.counts[-1])
            col.addLayout(row)
            col.addStretch()
            lower = QHBoxLayout()
            lower.addWidget(label(section.serial, "accent"))
            launch = button("Открыть  →", lambda _=False, idx=i: self.show_section(idx), True)
            if i == 0:
                self.open_camera = launch
            lower.addWidget(launch)
            col.addLayout(lower)
        layout.addLayout(grid, 3)
        box, col = panel()
        col.addWidget(label("Последние тестовые операции", "heading"))
        self.recent = QListWidget()
        self.recent.setFixedHeight(68)
        col.addWidget(self.recent)
        layout.addWidget(box)
        self.history = box
        return page

    def camera(self):
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(14)
        top = QHBoxLayout()
        self.back = button("←  Главная", self.home)
        top.addWidget(self.back)
        self.section_title = label("Камера", "title")
        top.addWidget(self.section_title)
        top.addStretch()
        self.serial = label("", "serial")
        top.addWidget(self.serial)
        grid.addLayout(top, 0, 0, 1, 2)
        box, col = panel()
        col.addWidget(label("Этапы проверки", "heading"))
        self.steps = [label(stage) for stage in STAGES]
        for item in self.steps:
            item.setMinimumWidth(196)
            col.addWidget(item, 1)
        grid.addWidget(box, 1, 0, 2, 1)
        box, col = panel()
        self.status = label("", "title")
        col.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(10)
        col.addWidget(self.bar)
        actions = QHBoxLayout()
        self.percent = label("", "heading")
        actions.addWidget(self.percent)
        actions.addStretch()
        self.fault = button("Сбой на проверке", self.toggle_fault)
        self.fault.setCheckable(True)
        actions.addWidget(self.fault)
        self.play = button("Запустить демо", self.toggle, True)
        actions.addWidget(self.play)
        col.addLayout(actions)
        grid.addWidget(box, 1, 1)
        box, col = panel()
        col.addWidget(label("Журнал демонстрации", "heading"))
        self.log = QListWidget()
        col.addWidget(self.log)
        grid.addWidget(box, 2, 1)
        self.journal = box
        grid.setRowStretch(2, 1)
        grid.setColumnStretch(1, 1)
        return page

    def show_camera(self):
        self.show_section(0)

    def show_section(self, index):
        if self.pages.currentIndex() == 1 and (self.tick or self.timer.isActive()) and not self.finished:
            self.mark_page()
            return
        self.section = SECTIONS[index]
        self.section_title.setText(self.section.title)
        self.serial.setText("S/N   " + self.section.serial)
        for i, item in enumerate(self.steps):
            item.setVisible(i < len(self.section.stages))
        self.pages.setCurrentIndex(1)
        self.reset()
        self.mark_page()

    def home(self):
        if self.timer.isActive():
            self.mark_page()
            return
        self.timer.stop()
        classic = self.version.currentIndex() == 1
        if classic and self.classic is None:
            self.classic = classic_page(self.show_section)
            self.pages.addWidget(self.classic)
        self.sidebar.setVisible(self.mode == "side" and not classic)
        self.back.setVisible(self.mode != "side" or classic)
        self.pages.setCurrentIndex(2 if classic else 0)
        self.version.setEnabled(True)
        self.refresh_history()
        self.mark_page()

    def diagnostics(self):
        _, text = history.health(self.db)
        QMessageBox.information(self, "Диагностика демоверсии",
                                f"SQLite: {text}\nСценариев: {len(SECTIONS)}\n"
                                "Сайт и оборудование не опрашиваются.")

    def refresh_history(self):
        self.recent.clear()
        try:
            rows, avg = history.summary(self.db)
            recent = history.recent(self.db)
        except (OSError, sqlite3.Error):
            self.recent.addItem("Не удалось прочитать историю. Откройте диагностику.")
            return
        names = {s.operation: s.title for s in SECTIONS}
        for row in recent:
            outcome = "Готово" if row["outcome"] == "ok" else "Ошибка"
            self.recent.addItem(f"{row['recorded']}     {names.get(row['operation'], '—')}     "
                                f"{row['serial']}     {outcome}")
        if not recent:
            self.recent.addItem("Запустите демо в любом разделе. Результат появится здесь.")
        now = datetime.now()
        today = now.strftime("%Y-%m-%d")
        hours = [(now - timedelta(hours=i)).strftime("%Y-%m-%d %H") for i in reversed(range(12))]
        def total(outcome, op=None, period=today):
            return sum(n for k, result, hour, n in rows
                       if result == outcome and (not op or op == k) and hour.startswith(period))
        minutes, seconds = divmod(round(avg or 0), 60)
        values = (total("ok"), total("err"), f"{minutes:02}:{seconds:02}" if avg is not None else "—",
                  total("ok", period=hours[-1]))
        for field, value in zip(self.stats, values):
            field.setText(str(value))
        for i, section in enumerate(SECTIONS):
            n = total("ok", section.operation)
            self.counts[i].setText(f"Успешно: {n}")
            if self.classic:
                self.classic.tiles[i].set_today(n, total("err", section.operation))
        if self.classic:
            self.classic.chart.set_rows([(h[-2:], total("ok", period=h), total("err", period=h)) for h in hours])

    @property
    def finished(self):
        return self.tick >= 10 * len(self.section.stages)

    def toggle_fault(self):
        self.fault.setText("Сбой включён" if self.fault.isChecked() else "Сбой на проверке")

    def record(self, outcome):
        if not history.record(self.db, self.section.operation, outcome, self.section.serial,
                              seconds=round(self.elapsed, 2)):
            self.log.addItem("Ошибка записи истории SQLite")
            self.warning.setText("Не удалось записать тестовую операцию")
            self.warning.show()

    def reset(self):
        self.timer.stop()
        self.back.setEnabled(True)
        self.version.setEnabled(True)
        self.tick = 0
        self.elapsed = 0.0
        self.failed = False
        self.fault.setEnabled(True)
        self.fault.setChecked(False)
        self.toggle_fault()
        self.log.clear()
        self.log.addItem("Сценарий готов. Запись на устройство отключена.")
        self.play.setText("Запустить демо")
        self.refresh()

    def toggle(self):
        if self.timer.isActive():
            self.elapsed += time.monotonic() - self.started
            self.timer.stop()
            self.back.setEnabled(True)
            self.play.setText("Продолжить")
        else:
            if self.finished:
                self.reset()
            if self.failed:
                self.failed = False
                self.log.addItem("Повтор проверки · " + self.section.serial)
                self.refresh()
            self.started = time.monotonic()
            self.back.setEnabled(False)
            self.version.setEnabled(False)
            self.timer.start()
            self.play.setText("Пауза")

    def advance(self):
        if self.failed or self.finished:
            return
        if self.tick == (len(self.section.stages) - 1) * 10 - 1 and self.fault.isChecked():
            if self.timer.isActive():
                self.elapsed += time.monotonic() - self.started
            self.timer.stop()
            self.tick = (len(self.section.stages) - 2) * 10
            self.failed = True
            self.record("err")
            self.fault.setChecked(False)
            self.toggle_fault()
            self.log.addItem("Тестовый сбой. Повтор доступен с текущего этапа.")
            self.play.setText("Повторить этап")
            self.back.setEnabled(True)
            self.refresh()
            return
        self.tick += 1
        if self.tick % 10 == 0:
            self.log.addItem("✓   " + self.section.stages[self.tick // 10 - 1])
            self.log.scrollToBottom()
        if self.finished:
            if self.timer.isActive():
                self.elapsed += time.monotonic() - self.started
            self.record("ok")
        self.refresh()

    def refresh(self):
        current = self.tick // 10
        stages = self.section.stages
        done = self.finished
        self.status.setText("Демонстрация завершена" if done else
                            "Сбой проверки" if self.failed else stages[current])
        self.fault.setEnabled(current < len(stages) - 1 and not self.failed)
        if done:
            self.timer.stop()
            self.play.setText("Повторить демо")
            self.back.setEnabled(True)
            self.version.setEnabled(True)
        self.bar.setValue(self.tick * 100 // (10 * len(stages)))
        self.percent.setText(f"{self.bar.value()} %")
        for i, item in enumerate(self.steps[:len(stages)]):
            prefix, role = (("✓", "cyan") if i < current else
                            ("●", "text") if i == current else ("○", "muted"))
            item.setText(f"{prefix}    {stages[i]}")
            style = f"color: {self.colors[role]}"
            if item.styleSheet() != style:
                item.setStyleSheet(style)


def run_preview():
    app = QApplication.instance() or QApplication([])
    if sys.argv[1:] == ["--offline-test"]:
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(dir=ui.SETTINGS.parent) as folder:
            window = Preview(Path(folder) / "settings.json")
            window.setAttribute(Qt.WA_DontShowOnScreen)
            window.show()
            window.version.setCurrentIndex(1)
            if window.classic is None or len(ui.THEMES) != 21:
                return 1
            for i, section in enumerate(SECTIONS):
                window.show_section(i)
                for _ in range(len(section.stages) * 10):
                    window.advance()
                window.home()
            window.version.setCurrentIndex(0)
            for key in ui.THEMES:
                window.personalize(key, "tiles", False, save=False)
                app.processEvents()
                if window.grab().isNull():
                    return 2
            window.close()
            return 0 if len(history.recent(window.db)) == 4 else 3
    window = Preview()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(run_preview())
