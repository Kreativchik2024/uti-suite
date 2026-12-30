"""Проверка только сохранённых адресов стенда, без поиска по подсети и без записи."""
from concurrent.futures import ThreadPoolExecutor
from ipaddress import IPv4Address
from threading import Thread

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from . import busy, net


def identify(key, ip):
    """Вернуть, что именно ответило. SSH сам по себе не подтверждает модель платы."""
    try:
        address = IPv4Address(ip)
        if not address.is_private or address.is_loopback or address.is_unspecified or address.is_reserved:
            return ""
        sources = net.candidates(ip)
        if not sources:
            return ""
        if key == "camera":
            from flasher.camera_api import camera_present
            return "Камера" if camera_present(ip) else ""
        if key == "manet":
            from manet.netscan import identify as module
            return "MANET" if any(module(ip, src, timeout=1) for src in sources) else ""
        if key == "minipc":
            from minipc.core import SSH_PORT, ssh_greeting
            with net.create_connection((ip, SSH_PORT), 1) as sock:
                return "Ответ SSH" if ssh_greeting(sock, 1) else ""
        if key == "router":
            from routerflash.core import luci_status
            return "Ответ веб-интерфейса" if luci_status(ip, timeout=1) in (200, 301, 302, 403) else ""
    except (OSError, ValueError, TimeoutError):
        pass
    return ""


def detect(allowed):
    from .diag import targets
    devices = list(dict.fromkeys((key, ip) for key, _, ip in targets(with_keys=True) if key in allowed))
    result = {key: [] for key in allowed}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [(key, ip, pool.submit(identify, key, ip)) for key, ip in devices]
        for key, ip, job in jobs:
            answer = job.result()
            if answer:
                result[key].append((answer, ip))
    return result


class Monitor(QObject):
    finished = Signal(int, object)

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.generation = 0
        self.pending = False
        self.timer = QTimer(self, interval=5000)
        self.timer.timeout.connect(self.poll)
        self.finished.connect(self.apply)
        owner.dashboard.detect.toggled.connect(self.toggle)

    def toggle(self, enabled):
        self.generation += 1
        if enabled:
            self.owner.dashboard.activity.setText("Проверяю адреса устройств…")
            self.timer.start()
            self.poll()
        else:
            self.timer.stop()
            self.owner.dashboard.show_detection(None)

    def poll(self):
        owner = self.owner
        if busy.is_busy() or owner.updates.blocked():
            owner.dashboard.detect.setChecked(False)
            return
        if self.pending or not owner.dashboard.isVisible():
            return
        generation = self.generation
        allowed = set(owner.dashboard.allowed) - owner.workspace.pages.keys()
        if not allowed:
            return
        self.pending = True

        def work():
            try:
                results = detect(allowed)
            except Exception:
                results = {}
            try:
                self.finished.emit(generation, results)
            except RuntimeError:
                pass
        Thread(target=work, daemon=True).start()

    def apply(self, generation, results):
        self.pending = False
        owner = self.owner
        if generation != self.generation or not self.timer.isActive():
            return
        if busy.is_busy() or owner.updates.blocked():
            owner.dashboard.detect.setChecked(False)
            return
        allowed = owner.dashboard.allowed - owner.workspace.pages.keys()
        current = {k: v for k, v in results.items() if k in allowed}
        owner.dashboard.show_detection(current)
        hits = [key for key, devices in current.items() for _ in devices]
        if (len(hits) != 1 or not owner.dashboard.detect.isChecked()
                or not owner.dashboard.isVisible() or owner.workspace.currentIndex() != 0
                or owner.workspace.starting or owner.workspace.last_active
                or QApplication.activeModalWidget() is not None):
            return
        owner.dashboard.detect.setChecked(False)
        owner.dashboard.requested.emit(hits[0])
