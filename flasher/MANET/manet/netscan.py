"""Сеть ПК и поиск модуля связи с неизвестным IP (только чтение).

Почему не хватало простого перебора: у ПК стенда несколько сетевых карт с адресами в одной подсети
(192.0.2.10 и 192.0.2.10) — Windows шлёт запросы только через одну, и модуль на второй «не отвечает».
VPN на ПК (2026-12-07, happ-xray) ещё хуже: забирает весь трафик и сам «отвечает» за любой адрес — и на ping,
и на подключение к порту 80. Поэтому адрес пробуется сначала напрямую с каждой карты (привязка к её адресу, мимо
VPN), потом обычным путём. Карта, через которую модуль
ответил, запоминается в api.SOURCES — дальше проверка идёт через неё же.

Перебираются подсети /24 всех карт стенда. Рабочая сеть не перебирается: 10.x и карты со шлюзом по умолчанию
(кроме подсетей модулей — заводской и узлов).
"""

import ctypes
import ipaddress
import socket
import struct
import sys
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor

from . import api

Iface = namedtuple("Iface", "ip prefix index")          # адрес ПК, длина маски, номер карты
THREADS = 256
CONNECT_TIMEOUT = 1.0


# ---------------- карты, шлюзы, соседи (iphlpapi) ----------------

def _table(func, row_size):
    """Таблица iphlpapi (DWORD число строк + строки) → список bytes; нет функции или данных → []."""
    if sys.platform != "win32":
        return []
    fn = getattr(ctypes.WinDLL("iphlpapi"), func)
    size = ctypes.c_ulong(0)
    fn(None, ctypes.byref(size), 0)
    for _ in range(3):                                   # таблица могла вырасти между вызовами
        buf = ctypes.create_string_buffer(max(size.value, 4))
        rc = fn(buf, ctypes.byref(size), 0)
        if rc == 0:
            n = struct.unpack_from("<I", buf.raw, 0)[0]
            return [buf.raw[4 + i * row_size: 4 + (i + 1) * row_size] for i in range(n)]
        if rc != 122:                                    # не ERROR_INSUFFICIENT_BUFFER
            break
    return []


def interfaces():
    """Адреса IPv4 этого ПК с масками (без 127.x и 169.254.x)."""
    out = []
    for r in _table("GetIpAddrTable", 24):
        ip = socket.inet_ntoa(r[0:4])
        index = struct.unpack_from("<I", r, 4)[0]
        prefix = bin(struct.unpack_from("<I", r, 8)[0]).count("1")
        if not ip.startswith(("0.", "127.", "169.254.")) and prefix:
            out.append(Iface(ip, prefix, index))
    return out or [Iface(ip, 24, 0) for ip in api.local_ipv4()]


def iface_name(index):
    """Имя карты как в Windows («Ethernet 2»); не узнать — «карта N»."""
    try:
        lib, luid = ctypes.WinDLL("iphlpapi"), ctypes.c_uint64(0)
        buf = ctypes.create_unicode_buffer(257)
        if lib.ConvertInterfaceIndexToLuid(ctypes.c_ulong(index), ctypes.byref(luid)) == 0                 and lib.ConvertInterfaceLuidToAlias(ctypes.byref(luid), buf, ctypes.c_size_t(257)) == 0 and buf.value:
            return buf.value
    except (OSError, AttributeError):
        pass
    return f"карта {index}"


def gateway_indexes():
    """Номера карт со шлюзом по умолчанию (офис, интернет)."""
    return {struct.unpack_from("<I", r, 16)[0] for r in _table("GetIpForwardTable", 56)
            if r[0:4] == b"\0\0\0\0" and r[4:8] == b"\0\0\0\0"}


def neighbours():
    """Таблица ARP: {ip: MAC} — кого ПК уже видел в своих сетях."""
    out = {}
    for r in _table("GetIpNetTable", 24):
        n = struct.unpack_from("<I", r, 4)[0]
        mac = r[8:8 + min(n, 6)]
        if n == 6 and struct.unpack_from("<I", r, 20)[0] != 2 and any(mac) and mac != b"\xff" * 6 and not mac[0] & 1:
            out[socket.inet_ntoa(r[16:20])] = mac.hex(":").upper()
    return out


# ---------------- подсети и пути ----------------

def net24(ip):
    return ip.rsplit(".", 1)[0]


def parse_net(text):
    """«192.0.2», «192.0.2.0», «192.0.2.0/24» → «192.0.2»; пусто → None; иначе ValueError."""
    text = (text or "").strip()
    if not text:
        return None
    parts = text.split("/")[0].strip().rstrip(".").split(".")
    if len(parts) not in (3, 4) or not all(p.isdigit() and int(p) <= 255 for p in parts):
        raise ValueError(f"«{text}» — не подсеть. Пример: 192.0.2")
    return ".".join(str(int(p)) for p in parts[:3])


def sources(ip, ifaces):
    """Адреса ПК, с которых ip доступен напрямую (точная маска — раньше)."""
    a = ipaddress.ip_address(ip)
    ok = [i for i in ifaces if a in ipaddress.ip_network(f"{i.ip}/{i.prefix}", strict=False)]
    return [i.ip for i in sorted(ok, key=lambda i: -i.prefix)]


def search_nets(ifaces, gateways, module_nets, extra=None):
    """Подсети для перебора: (список «a.b.c», список подсетей модулей без адреса у ПК)."""
    nets, unreachable = [], []
    for pre in dict.fromkeys(filter(None, [extra, *module_nets])):
        (nets if sources(f"{pre}.1", ifaces) else unreachable).append(pre)
    for i in ifaces:
        if i.prefix < 30 and not i.ip.startswith("10.") and i.index not in gateways \
                and ipaddress.ip_address(i.ip).is_private:
            nets.append(net24(i.ip))
    return list(dict.fromkeys(nets)), unreachable


def port_open(ip, source=None, timeout=CONNECT_TIMEOUT, port=None):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        if source:
            s.bind((source, 0))
        s.connect((ip, port or api.HTTP_PORT or 80))
        return True
    except OSError:
        return False
    finally:
        s.close()


def identify(ip, source=None, timeout=3):
    """Настройки модуля связи по адресу или None, если там не модуль. Медленному ответу — вторая попытка."""
    for _ in range(2):
        try:
            n = api.Node(ip, timeout=timeout, source=source or "")
            if not n.version(timeout):
                return None
            c = n.config()
            return c if isinstance(c, dict) and "id" in c and "ip" in c else None
        except api.NodeError:
            continue
    return None


def route(ip, ifaces=None):
    """Найти путь к известному адресу: напрямую через каждую подходящую карту, не отвечает — обычным путём.
    Путь запоминается в api.SOURCES. True — модуль ответил."""
    api.SOURCES.pop(ip, None)
    try:
        srcs = sources(ip, interfaces() if ifaces is None else ifaces)
    except ValueError:                                   # вписали не IP
        return False
    for src in srcs:
        if port_open(ip, src) and identify(ip, src):
            api.SOURCES[ip] = src
            return True
    return identify(ip) is not None


# ---------------- поиск ----------------

Result = namedtuple("Result", "found nets unreachable")  # found: [(ip, подпись)]


def find_modules(module_nets=(), known=(), extra=None, ifaces=None, gateways=None, udp=None, hosts=range(1, 255)):
    """Все модули связи, до которых ПК может дотянуться."""
    ifaces = interfaces() if ifaces is None else ifaces
    gateways = gateway_indexes() if gateways is None else gateways
    nets, unreachable = search_nets(ifaces, gateways, module_nets, extra)
    mine = {i.ip for i in ifaces}
    if udp is None:
        udp = api.discover(1.5, [i.ip for i in ifaces])
    # сосед из ARP в сети карты стенда, но вне её /24 (маска /16): перебор его не накрывает
    stand = [i for i in ifaces if i.index not in gateways and not i.ip.startswith("10.")]
    office = [i for i in ifaces if i not in stand]
    arp = [ip for ip in neighbours() if sources(ip, stand) and not sources(ip, office)]
    ips = [ip for ip in dict.fromkeys(filter(None, [*known, *udp, *arp, *(f"{n}.{h}" for n in nets for h in hosts)]))
           if ip not in mine]
    found = {}
    for ip in ips:
        api.SOURCES.pop(ip, None)

    def scan(jobs):
        """jobs: [(ip, карта | None)] → дополнить found."""
        with ThreadPoolExecutor(THREADS) as ex:
            opened = [j for j, ok in zip(jobs, ex.map(lambda j: port_open(*j), jobs)) if ok]
        with ThreadPoolExecutor(16) as ex:
            for (ip, src), cfg in zip(opened, ex.map(lambda j: identify(*j), opened)):
                if cfg and ip not in found:
                    found[ip] = cfg
                    if src:
                        api.SOURCES[ip] = src

    if ips:                                              # напрямую с каждой карты; потом — как решит Windows
        scan([(ip, s) for ip in ips for s in sources(ip, ifaces)])
        scan([(ip, None) for ip in ips if ip not in found])
    # кого найденные модули видят по радио: адрес может быть вне перебранных подсетей
    peers = []
    for ip in list(found):
        try:
            peers += [n.get("ip") for n in api.Node(ip, timeout=3).status().get("nodeInfos") or []]
        except (api.NodeError, AttributeError):
            pass
    peers = [p for p in dict.fromkeys(filter(None, peers)) if p not in found and p not in ips and p not in mine]
    if peers:
        scan([(p, None) for p in peers])
    order = sorted(found, key=lambda a: tuple(int(x) for x in a.split(".")))
    return Result([(ip, f"{ip} · {found[ip].get('name') or '?'} / ID {found[ip].get('id')}") for ip in order],
                  nets, unreachable)
