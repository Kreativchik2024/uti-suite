"""«Масс-пингер»: кто на связи в сети — сетка адресов в одном окне (вместо десятка окон ping -t).

Зелёная клетка — отвечает, красная — отвечал и пропал, тёмная — не отвечал. Справа — список ответивших: что за
устройство (модуль связи — имя и номер узла), задержка, потери, MAC. Только чтение: ICMP-запросы и, для новых
адресов, один запрос «ты модуль связи?». Работает и при открытом разделе.
Запросы идут напрямую через сетевую карту: VPN на ПК отвечает на ping за любой адрес, и «на связи» были бы все.
Сеть и карты ПК — manet/netscan.py.

Оболочка запускает отдельный MassPing. Этот модуль в сборку не входит.
"""

import ctypes
import re
import socket
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QHBoxLayout, QHeaderView,
                               QLabel, QMenu, QPushButton, QScrollArea, QSplitter, QTableWidget, QTableWidgetItem,
                               QToolTip, QVBoxLayout, QWidget)

from . import sound, theme
from .paths import setup

setup()

from manet import netscan                                             # noqa: E402

MAX_HOSTS = 1024
PERIOD = 2.0                        # секунд между кругами
TIMEOUT_MS = 800
LOST_AFTER = 2                      # столько пропусков подряд — «пропал» (один потерянный пакет — не тревога)


# ---------------- адреса ----------------

def parse_hosts(text):
    """«192.0.2», «192.0.2.10-60», «192.0.2.10», через запятую → список адресов. Ошибка — ValueError."""
    out = []
    for part in re.split(r"[,;\s]+", re.sub(r"\s*[-–—]\s*", "-", text.strip())):
        if not part:
            continue
        m = re.fullmatch(r"(\d+\.\d+\.\d+)(?:\.(?:(\d+)(?:-(\d+))?|x|\*|0/24))?\.?", part)
        if not m:
            raise ValueError(f"Не понял «{part}». Примеры: 192.0.2 или 192.0.2.10-60")
        net, lo, hi = m.group(1), m.group(2), m.group(3)
        a, b = (1, 254) if lo is None else (int(lo), int(hi or lo))
        if any(int(x) > 255 for x in net.split(".")) or not 0 < a <= b <= 254:
            raise ValueError(f"«{part}»: адреса — от 1 до 254, начало не больше конца")
        out += [f"{net}.{i}" for i in range(a, b + 1)]
    out = list(dict.fromkeys(out))
    if not out:
        raise ValueError("Укажите сеть, например 192.0.2")
    if len(out) > MAX_HOSTS:
        raise ValueError(f"Слишком много адресов: {len(out)}, можно до {MAX_HOSTS}")
    return out


# ---------------- ICMP (без прав администратора) ----------------

_icmp = None


def _api():
    global _icmp
    if _icmp is None:
        lib = ctypes.WinDLL("iphlpapi")
        p, u = ctypes.c_void_p, ctypes.c_uint32
        lib.IcmpCreateFile.restype = p
        lib.IcmpCloseHandle.argtypes = [p]
        lib.IcmpSendEcho2Ex.argtypes = [p, p, p, p, u, u, p, ctypes.c_uint16, p, p, u, u]
        lib.IcmpSendEcho2Ex.restype = u
        _icmp = lib
    return _icmp


def ping(ip, source=None, timeout_ms=TIMEOUT_MS):
    """Задержка в мс или None. source — адрес карты ПК (None — путь выбирает Windows)."""
    lib = _api()
    h = lib.IcmpCreateFile()
    if not h or h == ctypes.c_void_p(-1).value:
        return None
    try:
        dst = struct.unpack("<I", socket.inet_aton(ip))[0]
        src = struct.unpack("<I", socket.inet_aton(source))[0] if source else 0
        data = b"UTIFlasher ping."
        buf = ctypes.create_string_buffer(256)
        n = lib.IcmpSendEcho2Ex(h, None, None, None, src, dst, data, len(data), None, buf, len(buf), timeout_ms)
        if not n:
            return None
        addr, status, rtt = struct.unpack_from("<III", buf.raw, 0)
        return rtt if status == 0 and addr == dst else None        # «узел недоступен» присылает не он сам
    finally:
        lib.IcmpCloseHandle(h)


# ---------------- состояние адреса ----------------

class Host:
    __slots__ = ("ip", "sent", "got", "miss", "rtt", "seen", "name", "mac", "asked", "lost", "source")

    def __init__(self, ip):
        self.ip, self.sent, self.got, self.miss = ip, 0, 0, 0
        self.rtt, self.seen, self.name, self.mac, self.asked = None, None, "", "", False
        self.source = None                                         # карта ПК, через которую отвечает
        self.lost = 0                                              # пропуски после первого ответа

    def update(self, rtt, now=None):
        """Учесть ответ. Возвращает "up" / "down" при смене состояния, иначе None."""
        before = self.state
        self.sent += 1
        if rtt is None:
            self.miss += 1
            self.lost += bool(self.got)
        else:
            self.got += 1
            self.miss, self.rtt, self.seen = 0, rtt, now or time.time()
        after = self.state
        if after == before:
            return None
        return "up" if after == "on" else ("down" if after == "lost" else None)

    @property
    def state(self):
        if not self.got:
            return "off"
        return "lost" if self.miss >= LOST_AFTER else "on"

    def loss_pct(self):
        n = self.got + self.lost
        return round(100 * self.lost / n) if n else 0


class Scanner(threading.Thread):
    """Круги пинга в фоне; после каждого круга — on_round(события), события: [(ip, "up" | "down")]."""

    def __init__(self, hosts, source, on_round, send=ping, period=PERIOD):
        super().__init__(daemon=True)
        self.hosts, self.source, self.on_round, self.send, self.period = hosts, source, on_round, send, period
        self.stop = threading.Event()
        ifaces = netscan.interfaces()
        self.mine = {i.ip for i in ifaces}
        self.cards = {h.ip: [source] if source else netscan.sources(h.ip, ifaces) or [None] for h in hosts}

    def run(self):
        with ThreadPoolExecutor(min(256, max(1, len(self.hosts)))) as ex, ThreadPoolExecutor(8) as names:
            while not self.stop.is_set():
                t0 = time.time()
                events = []
                for h, rtt in zip(self.hosts, ex.map(self._ping, self.hosts)):
                    ev = h.update(rtt)
                    if ev:
                        events.append((h.ip, ev))
                    if ev == "up":
                        h.asked = False                            # вернулся — мог быть уже другой модуль
                if self.stop.is_set():
                    break
                macs = netscan.neighbours()
                for h in self.hosts:
                    if h.state == "on":
                        h.mac = macs.get(h.ip, h.mac)
                        if not h.asked:
                            h.asked = True
                            names.submit(self._identify, h)
                self.on_round(events)
                self.stop.wait(max(0.1, self.period - (time.time() - t0)))

    def _ping(self, h):
        """Через карту, где отвечал в прошлый раз, затем через остальные карты этой сети."""
        for src in sorted(self.cards[h.ip], key=lambda s: s != h.source):
            if self.stop.is_set():
                return None
            rtt = self.send(h.ip, src)
            if rtt is not None:
                h.source = src
                return rtt
        return None

    def _identify(self, h):
        if self.stop.is_set():
            return
        if h.ip in self.mine:
            h.name = "Этот компьютер"
            return
        cfg = netscan.identify(h.ip, h.source, timeout=2) if netscan.port_open(h.ip, h.source) else None
        h.name = f"Модуль связи {cfg.get('name') or ''} · ID {cfg.get('id')}" if cfg else ""


# ---------------- сетка ----------------

class Grid(QWidget):
    """Клетки адресов: число — последний октет. Наведение — подробности, двойной клик — открыть в браузере."""
    picked = Signal(str)
    CELL_W, CELL_H, GAP = 42, 30, 4

    def __init__(self):
        super().__init__()
        self.hosts, self.selected = [], ""
        self.setMouseTracking(True)

    def set_hosts(self, hosts):
        self.hosts = hosts
        self._fit()

    def cols(self):
        return max(1, (self.width() + self.GAP) // (self.CELL_W + self.GAP))

    def _fit(self):
        rows = -(-len(self.hosts) // self.cols())
        self.setMinimumHeight(rows * (self.CELL_H + self.GAP))
        self.update()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._fit()

    def sizeHint(self):
        return QSize(16 * (self.CELL_W + self.GAP), 16 * (self.CELL_H + self.GAP))

    def _at(self, pos):
        c, r = int(pos.x()) // (self.CELL_W + self.GAP), int(pos.y()) // (self.CELL_H + self.GAP)
        i = r * self.cols() + c
        return self.hosts[i] if 0 <= c < self.cols() and 0 <= i < len(self.hosts) else None

    def paintEvent(self, _ev):
        c = theme.C
        look = {"on": (c["btn_ok"], c["on_status"]), "lost": (c["btn_bad"], c["on_status"]), "off": (c["card2"], c["muted"])}
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cols = self.cols()
        for i, h in enumerate(self.hosts):
            r = QRectF((i % cols) * (self.CELL_W + self.GAP) + 1, (i // cols) * (self.CELL_H + self.GAP) + 1,
                       self.CELL_W - 2, self.CELL_H - 2)
            bg, fg = look[h.state]
            if h.ip == self.selected:
                p.setPen(QPen(QColor(c["cyan"]), 2))
            else:
                p.setPen(QPen(QColor(c["border"] if h.state == "off" else bg), 1))
            p.setBrush(QColor(bg))
            p.drawRoundedRect(r, 7, 7)
            p.setPen(QColor(fg))
            f = p.font()
            f.setBold(h.state != "off")
            p.setFont(f)
            p.drawText(r, Qt.AlignCenter, h.ip.rsplit(".", 1)[1])
        p.end()

    def mouseMoveEvent(self, ev):
        h = self._at(ev.position())
        QToolTip.showText(ev.globalPosition().toPoint(), describe(h) if h else "", self)

    def mousePressEvent(self, ev):
        h = self._at(ev.position())
        if h:
            self.selected = h.ip
            self.picked.emit(h.ip)
            self.update()

    def mouseDoubleClickEvent(self, ev):
        h = self._at(ev.position())
        if h and h.state == "on":
            open_web(h.ip)


def describe(h):
    if h.state == "off":
        return f"{h.ip}: не отвечает"
    when = time.strftime("%H:%M:%S", time.localtime(h.seen))
    head = f"{h.ip}: на связи, {h.rtt} мс" if h.state == "on" else f"{h.ip}: пропал, последний ответ в {when}"
    return "\n".join(x for x in (head, h.name, h.mac and f"MAC {h.mac}", f"потери {h.loss_pct()}%") if x)


def open_web(ip):
    QDesktopServices.openUrl(QUrl(f"http://{ip}/"))


# ---------------- окно ----------------

class PingerWindow(QWidget):
    COLUMNS = ["Адрес", "Устройство", "Задержка", "Потери", "MAC"]
    _round = Signal(object, list)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Масс-пингер")
        self.setMinimumSize(620, 420)
        self.resize(1260, 820)
        self.hosts, self.scanner = [], None
        v = QVBoxLayout(self)
        v.setContentsMargins(theme.S["lg"], theme.S["lg"], theme.S["lg"], theme.S["lg"])
        v.setSpacing(theme.S["md"])

        top = QHBoxLayout()
        top.setSpacing(theme.S["sm"])
        top.addWidget(QLabel("Сеть"))
        self.net = QComboBox()
        self.net.setEditable(True)
        self.net.setMinimumWidth(200)
        self.net.setToolTip("192.0.2 — вся сеть; 192.0.2.10-60 — часть; можно несколько через запятую")
        self.net.lineEdit().returnPressed.connect(self.start)
        top.addWidget(self.net, 1)
        top.addWidget(QLabel("Карта ПК"))
        self.card = QComboBox()
        self.card.setToolTip("Авто — через все карты этой сети. Можно выбрать одну, к которой подключено устройство")
        top.addWidget(self.card)
        self.btn = QPushButton("Начать")
        self.btn.setObjectName("start")
        self.btn.setMinimumWidth(130)
        self.btn.clicked.connect(self.toggle)
        top.addWidget(self.btn)
        v.addLayout(top)

        bar = QHBoxLayout()
        bar.setSpacing(theme.S["sm"])
        self.chip_on, self.chip_lost = QLabel(), QLabel()
        for c in (self.chip_on, self.chip_lost):
            c.setObjectName("chip")
            bar.addWidget(c)
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        bar.addWidget(self.note, 1)
        self.beep = QCheckBox("Звук при появлении и пропаже")
        bar.addWidget(self.beep)
        v.addLayout(bar)

        self.grid = Grid()
        self.grid.picked.connect(self._select_row)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(self.grid)
        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setStretchLastSection(True)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.cellDoubleClicked.connect(lambda r, _c: open_web(self.table.item(r, 0).text()))
        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(area)
        self.split.addWidget(self.table)
        self.split.setSizes([540, 690])
        v.addWidget(self.split, 1)

        self._round.connect(self._show_round)
        self._names = QTimer(self, interval=700, timeout=self._fill)   # имена устройств приходят между кругами
        self._load_cards()
        self._chips()
        self.note.setText("Двойной клик по адресу — открыть в браузере, правый клик в списке — скопировать")

    def _load_cards(self):
        ifaces = netscan.interfaces()
        gw = netscan.gateway_indexes()
        stand = sorted(ifaces, key=lambda i: (i.index in gw, i.ip.startswith("10."), i.ip))   # сети стенда — первыми
        self.net.addItems(list(dict.fromkeys(netscan.net24(i.ip) for i in stand if i.prefix < 30)))
        self.card.addItem("Авто", None)
        for i in stand:
            self.card.addItem(i.ip, i.ip)

    # ---- пуск / стоп ----
    def toggle(self):
        self.halt() if self.scanner else self.start()

    def start(self):
        try:
            ips = parse_hosts(self.net.currentText())
        except ValueError as e:
            self.note.setText(str(e))
            theme.set_tone(self.note, "warn")
            return
        self.halt()
        self.hosts = [Host(ip) for ip in ips]
        self.grid.set_hosts(self.hosts)
        theme.set_tone(self.note, "")
        self.note.setText(f"Опрашиваю {len(ips)} адресов…")
        self.btn.setText("Остановить")
        sc = None

        def done(events):
            try:
                self._round.emit(sc, events)
            except RuntimeError:                                   # окно уже удалено
                pass
        sc = self.scanner = Scanner(self.hosts, self.card.currentData(), done)
        sc.start()
        self._names.start()
        self._fill()

    def halt(self):
        if self.scanner:
            self.scanner.stop.set()
            self.scanner = None
        self._names.stop()
        self.btn.setText("Начать")

    def closeEvent(self, ev):
        self.halt()
        super().closeEvent(ev)

    # ---- показ ----
    def _show_round(self, sc, events):
        if sc is not self.scanner:                                 # круг прошлого запуска
            return
        first = all(h.sent <= 1 for h in self.hosts)
        if self.beep.isChecked() and not first:
            if any(e == "down" for _, e in events):
                sound.error()
            elif events:
                sound.connected()
        for ip, e in events if not first else []:
            self.note.setText(f"{time.strftime('%H:%M:%S')}  {ip} " + ("на связи" if e == "up" else "пропал"))
            theme.set_tone(self.note, "ok" if e == "up" else "warn")
        if first:
            self.note.setText("Слежу, обновление каждые 2 секунды")
        self._fill()

    def _chips(self):
        on = sum(h.state == "on" for h in self.hosts)
        lost = sum(h.state == "lost" for h in self.hosts)
        self.chip_on.setText(f"На связи: {on}")
        theme.set_state(self.chip_on, "tone", "ok" if on else "off")
        self.chip_lost.setText(f"Пропало: {lost}")
        theme.set_state(self.chip_lost, "tone", "err" if lost else "off")

    def _fill(self):
        self._chips()
        self.grid.update()
        seen = [h for h in self.hosts if h.state != "off"]
        self.table.setRowCount(len(seen))
        for r, h in enumerate(seen):
            on = h.state == "on"
            vals = [h.ip, h.name or "—", f"{h.rtt} мс" if on else "пропал", f"{h.loss_pct()}%", h.mac or "—"]
            for c, val in enumerate(vals):
                it = self.table.item(r, c)
                if it is None:
                    it = QTableWidgetItem()
                    self.table.setItem(r, c, it)
                if it.text() != val:
                    it.setText(val)
                it.setForeground(QColor(theme.C["text"] if on else theme.C["red"]))

    def _select_row(self, ip):
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0).text() == ip:
                self.table.selectRow(r)
                return
        self.table.clearSelection()

    def _menu(self, pos):
        it = self.table.itemAt(pos)
        if it is None:
            return
        ip, mac = self.table.item(it.row(), 0).text(), self.table.item(it.row(), 4).text()
        m = QMenu(self)
        m.addAction("Открыть в браузере", lambda: open_web(ip))
        m.addAction("Скопировать IP", lambda: QApplication.clipboard().setText(ip))
        if mac != "—":
            m.addAction("Скопировать MAC", lambda: QApplication.clipboard().setText(mac))
        m.exec(self.table.viewport().mapToGlobal(pos))
