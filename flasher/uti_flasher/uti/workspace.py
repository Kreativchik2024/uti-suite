"""Вкладки разделов 2.0. Сами разделы сохраняют свои проверки и обработку остановки."""
import threading

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtWidgets import QFrame, QMessageBox, QScrollArea, QTabBar, QTabWidget

from . import busy, counters, net, session
from .workflow import Flow


def running(widget):
    worker = getattr(widget, "worker", None)
    engine = getattr(widget, "eng", None)
    thread = vars(widget).get("thread")
    return bool(any(task is not None and task.isRunning() for task in
                    (worker, getattr(widget, "_fw_check", None), getattr(widget, "_fw", None),
                     getattr(widget, "_disc", None)))
                or (engine and (engine.running or engine.critical))
                or (isinstance(thread, threading.Thread) and thread.is_alive())
                or getattr(widget, "viewing", False) or getattr(getattr(widget, "reader", None), "busy", False))


def routes(key, widget):
    """Все известные адреса до и после настройки. Неизвестный путь не разрешает параллельную запись."""
    if key == "camera":
        from flasher.gui.workers import FLASHED_IP
        addresses = {*widget.s.ip_order(), FLASHED_IP}
    elif key == "router":
        addresses = {widget.s.flash_ip, widget.s.done_ip}
    elif key == "manet":
        addresses = {widget.t.factory_ip, f"{widget.t.net_prefix}.1"}
    else:
        from minipc.core import HOST
        if widget.options.lan:
            return None  # режим LAN сам перенастраивает Ethernet
        addresses = {HOST}
    return net.route_set(addresses)


def active_threads(widget):
    for value in tuple(vars(widget).values()):
        for task in value if isinstance(value, (tuple, list)) else (value,):
            if isinstance(task, QThread) and task.isRunning():
                return True
            if isinstance(task, threading.Thread) and task.is_alive():
                return True
    return False


class SectionPage(QScrollArea):
    """Доступное место отдаём разделу, прокрутка появляется только ниже минимума компоновки."""
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def showEvent(self, event):
        super().showEvent(event)
        self.fit()

    def fit(self):
        widget = self.widget()
        if widget is None:
            return
        size = self.maximumViewportSize()
        if hasattr(widget, "_apply_low") and hasattr(widget, "LOW_H"):
            widget._apply_low(size.height() < widget.LOW_H)
        if hasattr(widget, "btn_max") and hasattr(widget, "_apply_compact"):
            widget._apply_compact(size.width() < 1400)
        minimum = widget.minimumSizeHint().expandedTo(widget.minimumSize())
        if minimum.height() > size.height():
            size.setWidth(size.width() - self.verticalScrollBar().sizeHint().width())
        if minimum.width() > size.width():
            size.setHeight(size.height() - self.horizontalScrollBar().sizeHint().height())
        widget.resize(size.expandedTo(minimum))


class Workspace(QTabWidget):
    def __init__(self, owner, home):
        super().__init__(owner)
        self.owner = owner
        self.pages = {}
        self.claims = {}
        self.starting = set()
        self.retired = []
        self.setDocumentMode(True)
        self.setObjectName("stationTabs")
        self.tabBar().setObjectName("stationBar")
        self.setTabsClosable(True)
        self.setTabBarAutoHide(True)
        self.addTab(home, "Главная")
        for side in (QTabBar.LeftSide, QTabBar.RightSide):
            self.tabBar().setTabButton(0, side, None)
        self.tabCloseRequested.connect(self.close_index)
        self.currentChanged.connect(self._changed)
        self.pulse = QTimer(self, interval=500)
        self.pulse.timeout.connect(self.update_status)
        self.last_active = set()

    def _changed(self, index):
        if index == 0:
            self.owner.refresh()

    def attach(self, key, widget):
        page = SectionPage()
        page.setFrameShape(QFrame.NoFrame)
        widget.setParent(page, Qt.Widget)
        if key == "camera":
            for name in ("btn_min", "btn_max", "btn_close"):
                if hasattr(widget, name):
                    getattr(widget, name).hide()
        page.setWidget(widget)
        self.pages[key] = page
        page.flow = Flow(key, widget)
        widget.station_guard = lambda **kwargs: self.guard(key, **kwargs)
        self.addTab(page, counters.SECTION_TITLES[key])
        self.setCurrentWidget(page)
        self.owner.interface.setEnabled(False)
        self.owner.interface.setToolTip("Для смены интерфейса закройте вкладки разделов")
        self.pulse.start()
        self.update_status()

    def guard(self, key, *, exclusive=False):
        if key not in self.pages or self.owner.updates.blocked():
            QMessageBox.warning(self, "Запуск", "Раздел закрыт или требуется обновление программы.")
            return False
        page = self.pages[key]
        if not self.owner.authorize(key) or self.pages.get(key) is not page or self.owner.updates.blocked():
            return False
        if key in self.starting or (running(page.widget()) and not exclusive):
            return False
        others = [k for k, p in self.pages.items() if k != key and (k in self.starting or running(p.widget()))]
        mine = None
        try:
            mine = None if exclusive else routes(key, page.widget())
            separate = bool(mine and others) and all(
                self.claims.get(k) and mine.isdisjoint(self.claims[k])
                and routes(k, self.pages[k].widget()) == self.claims[k] for k in others)
        except (AttributeError, OSError, ValueError, KeyError):
            separate = False
        if (not others and not busy.is_busy()) or separate:
            self.owner.dashboard.detect.setChecked(False)
            self.claims[key] = frozenset(mine) if mine else None
            self.starting.add(key)
            # До возврата в цикл Qt поток может ещё не сообщать isRunning().
            QTimer.singleShot(0, self, lambda: self.starting.discard(key))
            return True
        QMessageBox.warning(self, "Сетевые карты", "Нельзя подтвердить раздельные сетевые карты. "
                            "Дождитесь завершения операции или подключите устройства к разным адаптерам.")
        return False

    def update_status(self):
        active = set()
        for key, page in self.pages.items():
            if page.isVisible():
                page.fit()
            if running(page.widget()):
                active.add(key)
            elif key not in self.starting:
                self.claims.pop(key, None)
            if key == "minipc" and hasattr(page.widget(), "eng"):
                engine = page.widget().eng
                if engine.dev_start is not None and engine.running:
                    stage = "Запись eMMC" if engine.critical else "Обработка платы"
                    if page.flow.stage != stage:
                        page.flow.on_stage(stage, "active")
                elif page.flow.stage and engine.dev_start is None and not engine.critical:
                    page.flow.finish()
            name = counters.SECTION_TITLES[key]
            dashboard = self.owner.dashboard
            if key in dashboard.allowed:
                status = "На паузе" if page.flow.waiting else "В работе" if key in active else "Открыт"
                dashboard.states[key].setText(status)
                dashboard.states[key].setToolTip(f"{page.flow.stage} {page.flow.serial}".strip())
            suffix = " · пауза" if page.flow.waiting else " · в работе" if key in active else ""
            self.setTabText(self.indexOf(page), name + suffix)
            self.setTabToolTip(self.indexOf(page), f"{name} · {page.flow.stage} {page.flow.serial}".strip())
        for button in (self.owner.btn_login, self.owner.btn_logout, self.owner.btn_key, self.owner.btn_theme):
            button.setEnabled(not active and not busy.is_busy())
        if self.last_active != active and self.currentIndex() == 0:
            self.owner.refresh_counters()
        if active and self.owner.dashboard.detect.isChecked():
            self.owner.dashboard.detect.setChecked(False)
        self.last_active = active
        for page in self.retired[:]:
            if not active_threads(page.widget()):
                self.retired.remove(page)
                page.deleteLater()
        if not self.pages and not self.retired:
            self.pulse.stop()

    def close_index(self, index):
        if index <= 0:
            return False
        page = self.widget(index)
        key = next(k for k, p in self.pages.items() if p is page)
        widget = page.widget()
        reader = getattr(widget, "reader", None)
        if key in self.starting or running(widget) or (reader and reader.isVisible()):
            self.setCurrentIndex(index)
            QMessageBox.information(self, "Раздел занят", "Завершите операцию и закройте считыватель перед закрытием вкладки.")
            return False
        if not widget.close():
            return False
        for timer in widget.findChildren(QTimer):
            timer.stop()
        session.unsubscribe_owner(widget)
        if reader is not None:
            session.unsubscribe_owner(reader)
        widget.station_guard = lambda **kwargs: False
        self.claims.pop(key, None)
        del self.pages[key], self.owner.modules[key]
        dashboard = self.owner.dashboard
        dashboard.set_access(key, key in dashboard.allowed)
        dashboard.states[key].setToolTip("")
        self.removeTab(index)
        self.retired.append(page)
        self.owner.interface.setEnabled(not self.pages)
        if not self.pages:
            self.owner.interface.setToolTip("")
        self.update_status()
        return True

    def close_all(self):
        if self.starting or busy.is_busy() or any(running(p.widget()) for p in self.pages.values()):
            return False
        return all(self.close_index(i) for i in range(self.count() - 1, 0, -1))
