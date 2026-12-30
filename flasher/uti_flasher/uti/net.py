"""Связь с устройством стенда напрямую через сетевую карту ПК — мимо VPN. Общее для всех разделов.

Зачем: VPN на ПК (happ-xray) забирает трафик и сам «принимает» подключение к любому адресу, а две карты в одной
подсети Windows не различает — шлёт только через одну. Поэтому соединение открывается с привязкой к адресу карты,
сразу со всех карт, чья подсеть подходит; берётся та, где ответили. Адрес не из подсетей ПК (или 127.x) — обычный путь.

holding(ip) — на время работы с ОДНИМ устройством: все соединения идут через карту, где оно найдено. Иначе, пока оно
перезагружается, за него ответило бы второе устройство с тем же заводским адресом на другой карте.
Сайт учёта и обновления сюда не относятся.
"""

import contextlib
import select
import socket
import threading
import time

import requests
from urllib3.connection import HTTPConnection
from urllib3.connectionpool import HTTPConnectionPool
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError

CACHE = 3.0                         # секунд помнить список адресов ПК
PREFER = 0.05                       # фора карте, через которую адрес отвечал в прошлый раз, с

_lock = threading.Lock()
_ifaces = (0.0, [])
_last = {}                          # ip → адрес карты, где ответили в прошлый раз
_holds = {}                         # поток операции → закреплённая карта


def interfaces():
    """Адреса ПК (manet/netscan.Iface), с коротким кэшем: соединения открываются часто."""
    global _ifaces
    at, lst = _ifaces
    if time.monotonic() - at > CACHE or not lst:
        try:
            from manet import netscan
            lst = netscan.interfaces()
        except Exception:                        # noqa: BLE001 — нет раздела / не Windows: обычный путь
            lst = []
        _ifaces = (time.monotonic(), lst)
    return lst


def route_set(addresses):
    """Для параллельной работы каждый адрес должен однозначно вести на локальную карту."""
    from manet import netscan
    cards = netscan.interfaces()
    indices = {card.ip: card.index for card in cards}
    if len(indices) != len(cards):
        return None
    result = set()
    for ip in addresses:
        if not ip or ip in indices:
            return None
        paths = {indices[src] for src in netscan.sources(ip, cards)}
        if len(paths) != 1 or not all(paths):
            return None
        result.update(paths)
    return result or None


def candidates(ip):
    """Адреса карт для подключения к ip: закреплённая карта; иначе все подходящие, прошлая удачная — первой."""
    ifaces = interfaces()
    with _lock:
        hold = _holds.get(threading.get_ident())
        last = _last.get(ip)
    try:
        from manet import netscan
        srcs = netscan.sources(ip, ifaces)
    except Exception:                            # noqa: BLE001 — не IP (имя, эмулятор)
        if hold is not None:
            raise OSError("Не удалось проверить закреплённый маршрут")
        return []
    if ip in {i.ip for i in ifaces}:
        if hold is not None:
            raise OSError("Адрес устройства занят этим компьютером")
        return []                                # сам этот ПК
    index = {i.ip: i.index for i in ifaces}
    if hold is not None:
        srcs = [s for s in srcs if index[s] == hold]
        if not srcs:
            raise OSError("Закреплённая карта устройства недоступна для этого адреса")
    return sorted(srcs, key=lambda s: s != last)


def _connected(ip, source):
    with _lock:
        _last[ip] = source
        owner = threading.get_ident()
        if owner in _holds and _holds[owner] is None:
            _holds[owner] = next((i.index for i in interfaces() if i.ip == source), None)


@contextlib.contextmanager
def holding(ip=None):
    """Работа с одним устройством: соединения — только через его карту (уже известную по ip или первую удачную)."""
    with _lock:
        src = _last.get(ip)
        owner = threading.get_ident()
        nested, previous = owner in _holds, _holds.get(owner)
        if previous is not None or not src:
            _holds[owner] = previous
        else:
            _holds[owner] = next((i.index for i in interfaces() if i.ip == src), -1)
    try:
        yield
    finally:
        with _lock:
            if nested:
                _holds[owner] = previous
            else:
                _holds.pop(owner, None)


def create_connection(address, timeout=None, source_address=None, socket_options=None):
    """Как socket.create_connection, но через карту, на которой адрес отвечает."""
    ip, port = address[0], int(address[1])
    limit = timeout if isinstance(timeout, (int, float)) else 30.0
    srcs = [] if source_address else candidates(ip)
    waiting, error, end = {}, None, time.monotonic() + limit
    win, tried = None, False
    try:
        for src in srcs:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                for opt in socket_options or ():
                    s.setsockopt(*opt)
                s.bind((src, 0))
                s.setblocking(False)
                s.connect_ex((ip, port))
            except OSError:                      # адрес карты пропал (кабель, USB-карта) — без неё
                s.close()
                continue
            waiting[s] = src
            if not tried and len(srcs) > 1:      # прошлая удачная карта — первой, остальные следом
                win, error = _poll(waiting, min(end, time.monotonic() + PREFER), error)
            tried = True
            if win:
                break
        if not win and waiting:
            win, error = _poll(waiting, end, error)
        if win:
            _connected(ip, waiting[win])
            win.settimeout(timeout if isinstance(timeout, (int, float)) else None)
            return win
        if tried:
            raise TimeoutError("timed out") if waiting else error
    finally:
        for s in waiting:
            if s is not win:
                s.close()
    if srcs:
        raise OSError("Не удалось привязаться к сетевой карте устройства")
    # нет подходящей карты — путь выбирает Windows
    s = socket.create_connection((ip, port), limit, source_address)
    for opt in socket_options or ():
        s.setsockopt(*opt)
    s.settimeout(timeout if isinstance(timeout, (int, float)) else None)
    return s


def _poll(waiting, end, error):
    """Ждать первое удачное подключение: (сокет | None, последняя ошибка). Отказавшие закрываются и убираются."""
    while waiting:
        left = end - time.monotonic()
        if left <= 0:
            return None, error
        _r, w, x = select.select([], list(waiting), list(waiting), left)
        for s in [s for s in waiting if s in w or s in x]:      # порядок карт сохраняется
            code = s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            if not code and s in w:
                return s, error
            error = OSError(code or 10061, "подключение отклонено")
            waiting.pop(s)
            s.close()
    return None, error


# ---------------- requests ----------------

class _Conn(HTTPConnection):
    def _new_conn(self):
        try:
            return create_connection((self.host, self.port), self.timeout, self.source_address, self.socket_options)
        except (socket.timeout, TimeoutError) as e:
            raise ConnectTimeoutError(self, f"{self.host}: нет ответа") from e
        except OSError as e:
            raise NewConnectionError(self, f"{self.host}: {e}") from e


class _Pool(HTTPConnectionPool):
    ConnectionCls = _Conn


class Adapter(requests.adapters.HTTPAdapter):
    """session.mount("http://", Adapter()) — запросы к устройству через его карту."""

    def init_poolmanager(self, *a, **k):
        super().init_poolmanager(*a, **k)
        self.poolmanager.pool_classes_by_scheme = dict(self.poolmanager.pool_classes_by_scheme, http=_Pool)
