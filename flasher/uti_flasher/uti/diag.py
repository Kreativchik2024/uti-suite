"""«Диагностика стенда» одной кнопкой: сетевые карты, адреса ПК, VPN, сайт, принтер, устройства, лицензия, диск.

Только чтение: ничего не настраивает и не прошивает. Каждая строка — что проверено, результат и что сделать.
«Скопировать отчёт» — тем же текстом для того, кто помогает с настройкой (ключей и паролей в отчёте нет).
"""

import os
import shutil
import socket
import subprocess
import threading
import tempfile
import time
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import __version__, net, theme
from .paths import setup

setup()

Row = namedtuple("Row", "group title state text")        # state: ok | warn | err | info
MARK = {"ok": "✓", "warn": "!", "err": "✕", "info": "·"}
TONE = {"ok": "ok", "warn": "warn", "err": "err", "info": ""}
NOWHERE = "192.0.2.1"                                    # TEST-NET-1: такого адреса в сетях не бывает (RFC 5737)


# ---------------- проверки: каждая возвращает список Row ----------------

def targets(*, with_keys=False):
    """[(устройство, адрес)] — где разделы ждут устройства. Нет настроек раздела — без него."""
    out = []

    def add(key, title, get):
        try:
            for n, ip in get():
                if ip:
                    row = (title.format(n), ip)
                    out.append((key, *row) if with_keys else row)
        except Exception:                                # noqa: BLE001 — раздел не настроен
            pass

    def manet():
        from manet.line import load_settings
        from manet.profile import apply
        t, gui = load_settings()
        apply(t, gui)
        return [("заводской", t.factory_ip)]

    def camera():
        from flasher import profile
        from flasher.settings import Settings
        s = Settings.load()
        profile.apply(s)
        return [("заводская", s.old_ip), ("прошитая", s.new_ip)]

    def minipc():
        from minipc import core
        return [("", core.HOST)]

    def router():
        from routerflash.core import Settings
        s = Settings.load()
        return [("новый", s.flash_ip), ("настроенный", s.done_ip)]

    add("manet", "Модуль связи {}", manet)
    add("camera", "Камера {}", camera)
    add("minipc", "Мини-ПК", minipc)
    add("router", "Роутер {}", router)
    return out


def check_cards(ifaces, gateways, names):
    """Карты и адреса ПК."""
    rows, cards = [], {}
    for i in ifaces:
        cards.setdefault(i.index, []).append(f"{i.ip}/{i.prefix}")
    for index, addrs in cards.items():
        note = " — есть шлюз по умолчанию" if index in gateways else ""
        rows.append(Row("Сеть ПК", names(index), "info", ", ".join(addrs) + note))
    return rows or [Row("Сеть ПК", "Сетевые карты", "err", "Ни одной карты с адресом — проверьте кабель и драйвер")]


def check_nets(ifaces, devices):
    """Есть ли у ПК адрес в сети каждого устройства."""
    from manet import netscan
    need = {}
    for title, ip in devices:
        need.setdefault(netscan.net24(ip), []).append(title)
    rows = []
    for pre, who in need.items():
        srcs = netscan.sources(f"{pre}.1", [i for i in ifaces if i.prefix < 31])
        who = ", ".join(who)
        if srcs:
            rows.append(Row("Сети устройств", f"{pre}.x", "ok", f"{who}. Адрес ПК: {', '.join(srcs)}"))
        else:
            rows.append(Row("Сети устройств", f"{pre}.x", "err",
                            f"{who}. У ПК нет адреса в этой сети — добавьте сетевой карте, например {pre}.250"))
    return rows


def answers_for_all(timeout=1.5):
    """VPN «принимает» подключение к адресу, которого не бывает?"""
    try:
        socket.create_connection((NOWHERE, 80), timeout).close()
        return True
    except OSError:
        return False


def check_vpn(probe=answers_for_all):
    if probe():
        return [Row("Сеть ПК", "VPN", "info", "Контрольный адрес принял TCP-соединение. "
                    "Это возможно при работе прокси или VPN. Наличие VPN не подтверждено.")]
    return [Row("Сеть ПК", "VPN", "ok", "Контрольный адрес не ответил")]


def check_devices(devices, opened=None):
    """Кто сейчас на связи. Не отвечает — не ошибка: устройство может быть не подключено."""
    def alive(target):
        ip, camera = target
        if opened is not None:
            return opened(ip)
        if camera:
            from flasher.camera_api import camera_present
            return camera_present(ip)
        for port in (80, 22):
            try:
                net.create_connection((ip, port), 1.0).close()
                return True
            except OSError:
                continue
        return False
    devices = list(devices)
    targets = [(ip, title.split(" ", 1)[0] == "Камера") for title, ip in devices]
    uniq = list(dict.fromkeys(targets))
    if not uniq:
        return [Row("Устройства", "Адреса", "warn", "Параметры с сайта не получены — откройте раздел при связи с сайтом")]
    with ThreadPoolExecutor(min(8, len(uniq))) as ex:
        up = dict(zip(uniq, ex.map(alive, uniq)))
    return [Row("Устройства", title.strip(), "ok" if up[target] else "info",
                f"{ip} — " + ("на связи" if up[target] else "не отвечает (если не подключено — это нормально)"))
            for (title, ip), target in zip(devices, targets)]


def check_site():
    from flasher.settings import Settings
    from flasher.site import Site, SiteError
    s = Settings.load()
    t0 = time.monotonic()
    try:
        r = Site(s, timeout=6).ping()
    except SiteError as e:
        hint = ("проверьте кабель офисной сети и адрес сайта" if e.offline else
                "проверьте ключ станции: кнопка «Ключ…» в главном окне")
        return [Row("Сайт и лицензия", "Сайт учёта", "err", f"{str(e).rstrip('.')}. Что сделать: {hint}")]
    ms = int((time.monotonic() - t0) * 1000)
    return [Row("Сайт и лицензия", "Сайт учёта", "ok", f"Связь есть, ключ станции принят, ответ за {ms} мс"
                + (f" ({r['server']})" if r.get("server") else ""))]


def check_license():
    from utilic import LicenseError, current
    try:
        left = current().days_left()
    except LicenseError as e:
        return [Row("Сайт и лицензия", "Лицензия", "err", f"{e}. Введите ключ: «Ключ…» в главном окне")]
    return [Row("Сайт и лицензия", "Лицензия", "warn" if left <= 7 else "ok", f"Действует, осталось {left} дн.")]


def printer_present():
    """Принтер наклеек P2 (USB) подключён? None — Windows не ответила."""
    from manet.label import CREATE_NO_WINDOW, USB_MATCH
    cmd = f"@(Get-PnpDevice -PresentOnly | Where-Object InstanceId -like '*{USB_MATCH}*').Count"
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=30,
                           creationflags=CREATE_NO_WINDOW)
        return int(r.stdout.strip()) > 0
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def check_printer(present=printer_present):
    got = present()
    if got is None:
        return [Row("Этот компьютер", "Принтер наклеек", "warn", "Не удалось узнать у Windows")]
    return [Row("Этот компьютер", "Принтер наклеек", "ok" if got else "warn",
                "Подключён" if got else "Не найден. Нужен для наклеек модулей связи — проверьте USB-кабель и питание")]


def check_disk(dirs=None):
    """Папки данных — как в counters: папка пользователя, а если она закрыта (антивирус) — data рядом с exe."""
    from . import counters
    dirs, errors = dirs or counters._dirs(), []
    for n, d in enumerate(dirs):
        try:
            os.makedirs(d, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=d, prefix=".uti-probe-") as probe:
                probe.write(b"1")
            free = shutil.disk_usage(d).free / 1024 ** 3
        except OSError as e:
            errors.append(f"{d}: запись не удалась ({e.strerror or e})")
            continue
        where = f"Данные рядом с программой: {d}. В папку пользователя не пускает антивирус или Windows — это не мешает. " \
            if n else "Запись есть, "
        return [Row("Этот компьютер", "Папка данных", "ok" if free > 2 else "warn",
                    where + ("Свободно" if n else "свободно") + f" {free:.0f} ГБ" + ("" if free > 2 else " — освободите место"))]
    return [Row("Этот компьютер", "Папка данных", "err", "; ".join(errors) + ". Разрешите программе запись в антивирусе")]


ORDER = ["Сеть ПК", "Сети устройств", "Устройства", "Сайт и лицензия", "Этот компьютер"]


def check_history():
    from . import counters, history
    state, text = history.health(counters.history_path())
    return [Row("Этот компьютер", "История операций", state, text)]


def run_all():
    """Все проверки разом → [Row] по группам. Сбой одной проверки не мешает остальным."""
    from manet import netscan
    ifaces, gateways, devices = netscan.interfaces(), netscan.gateway_indexes(), targets()
    jobs = [("Сетевые карты", lambda: check_cards(ifaces, gateways, netscan.iface_name)), ("VPN", check_vpn),
            ("Сети устройств", lambda: check_nets(ifaces, devices)), ("Устройства", lambda: check_devices(devices)),
             ("Сайт учёта", check_site), ("Лицензия", check_license), ("Принтер", check_printer), ("Диск", check_disk),
             ("История операций", check_history)]

    def one(job):
        try:
            return job[1]()
        except Exception as e:                           # noqa: BLE001
            return [Row("Этот компьютер", job[0], "warn", f"Проверить не удалось: {type(e).__name__}: {e}")]
    with ThreadPoolExecutor(len(jobs)) as ex:
        rows = [r for part in ex.map(one, jobs) for r in part]
    return sorted(rows, key=lambda r: ORDER.index(r.group))


def summary(rows):
    """(текст, тон) одной строкой."""
    err, warn = [sum(r.state == s for r in rows) for s in ("err", "warn")]
    if err:
        return f"Нужно исправить: {err}" + (f", обратить внимание: {warn}" if warn else ""), "err"
    return (f"Можно работать, обратить внимание: {warn}", "warn") if warn else ("Стенд в порядке", "ok")


def report(rows):
    lines = [f"УТИ Флешер {__version__}, диагностика {time.strftime('%d.%m.%Y %H:%M')}: {summary(rows)[0]}"]
    group = None
    for r in rows:
        if r.group != group:
            group = r.group
            lines += ["", group]
        lines.append(f"  [{MARK[r.state]}] {r.title}: {r.text}")
    return "\n".join(lines)


# ---------------- окно ----------------

class DiagDialog(QDialog):
    done = Signal(object)

    def __init__(self, parent=None, runner=run_all):
        super().__init__(parent)
        self.runner, self.rows = runner, []
        self.setWindowTitle("Диагностика стенда")
        v = QVBoxLayout(self)
        v.setContentsMargins(*[theme.S["lg"]] * 4)
        v.setSpacing(theme.S["md"])
        self.head = QLabel()
        self.head.setObjectName("stageBig")
        v.addWidget(self.head)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        v.addWidget(self.area, 1)
        row = QHBoxLayout()
        self.btn_copy = QPushButton("Скопировать отчёт")
        self.btn_copy.clicked.connect(self.copy)
        self.btn_again = QPushButton("Проверить ещё раз")
        self.btn_again.setObjectName("start")
        self.btn_again.clicked.connect(self.start)
        close = QPushButton("Закрыть")
        close.clicked.connect(self.reject)
        row.addWidget(self.btn_copy)
        row.addStretch(1)
        row.addWidget(self.btn_again)
        row.addWidget(close)
        v.addLayout(row)
        scr = (parent.screen() if parent else QGuiApplication.primaryScreen()).availableGeometry()
        self.resize(min(900, scr.width() - 60), min(760, scr.height() - 60))
        self.done.connect(self.show_rows)
        self.start()

    def start(self):
        self.btn_again.setEnabled(False)
        self.btn_copy.setEnabled(False)
        self.head.setText("Проверяю…")
        theme.set_tone(self.head, "busy")

        def work():
            try:
                rows = self.runner()
            except Exception as exc:
                rows = [Row("Этот компьютер", "Диагностика", "err",
                            f"Проверка прервана ({type(exc).__name__}). Повторите проверку.")]
            try:
                self.done.emit(rows)
            except RuntimeError:                         # окно уже закрыли
                pass
        threading.Thread(target=work, daemon=True).start()

    def show_rows(self, rows):
        self.rows = rows
        text, tone = summary(rows)
        self.head.setText(text)
        theme.set_tone(self.head, "idle" if tone == "warn" else tone)
        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, theme.S["sm"], 0)
        col.setSpacing(theme.S["sm"])
        group, lay = None, None
        for r in rows:
            if r.group != group:
                group = r.group
                card, lay = theme.card(spacing=theme.S["sm"])
                lay.addWidget(theme.caption(group))
                col.addWidget(card)
            line = QHBoxLayout()
            line.setSpacing(theme.S["md"])
            mark = QLabel(MARK[r.state])
            mark.setObjectName("chip")
            mark.setProperty("tone", TONE[r.state])
            mark.setAlignment(Qt.AlignCenter)
            mark.setFixedWidth(34)
            line.addWidget(mark, 0, Qt.AlignTop)
            title = QLabel(r.title)
            title.setObjectName("rowTitle")
            title.setWordWrap(True)
            title.setFixedWidth(190)
            line.addWidget(title, 0, Qt.AlignTop)
            text = QLabel(r.text)
            text.setWordWrap(True)
            text.setTextFormat(Qt.PlainText)
            text.setTextInteractionFlags(Qt.TextSelectableByMouse)
            line.addWidget(text, 1)
            lay.addLayout(line)
        col.addStretch(1)
        self.area.setWidget(body)
        self.btn_again.setEnabled(True)
        self.btn_copy.setEnabled(True)

    def copy(self):
        QGuiApplication.clipboard().setText(report(self.rows))
        self.btn_copy.setText("Отчёт скопирован")
