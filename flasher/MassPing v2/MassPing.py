import base64
import csv
import ctypes
import ipaddress
import json
import math
import os
import platform
import queue
import re
import select
import socket
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar, Optional

# Исходный список адресов (используется как дефолтный)
DEFAULT_IPS = []
DEFAULT_LABELS = {}
DEFAULT_ALPHA = 0.85
MAX_LABEL_LEN = 20  # Максимальная длина подписи (окно не расширяется)
PANEL_WIDTH = 300   # Фиксированная ширина содержимого окна
ALL_CATEGORY = "Все"
FOUND_CATEGORY = "Найденные"  # Устройства, найденные на сетевой карте (не сохраняются)
MAX_CATEGORIES = 10  # Всего категорий, включая «Все»

# Параметры задержки между пингами (в миллисекундах)
PING_DELAY_MIN = 200      # Минимум ползунка
PING_DELAY_MAX = 5000     # Максимум ползунка
PING_DELAY_STEP = 50      # Шаг ползунка
PING_DELAY_DEFAULT = 1000  # Задержка по умолчанию

SLOW_MS_DEFAULT = 100        # Отклик выше порога — жёлтый
FAIL_THRESHOLD_DEFAULT = 3   # Неудач подряд до статуса «нет связи»
PROBE_TIMEOUT = 1.0          # Таймаут одной проверки, секунды
HISTORY_LEN = 60             # Результатов для статистики в подсказке

# Настройки и журнал хранятся в папке пользователя
HOME_DIR = Path.home() / ".massping"


def _writable(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe_file = folder / f".write_test_{os.getpid()}"
        probe_file.write_bytes(b"ok")
        probe_file.unlink()
        return True
    except OSError:
        return False


def choose_dir() -> Path:
    """~/.massping, а если антивирус не даёт туда писать — data рядом с exe."""
    if _writable(HOME_DIR) or not getattr(sys, "frozen", False):
        return HOME_DIR
    spare = Path(sys.executable).parent / "data" / "massping"
    if not _writable(spare):
        return HOME_DIR
    try:  # Прежний список адресов — забрать с собой
        if not (spare / "settings.json").exists():
            (spare / "settings.json").write_bytes((HOME_DIR / "settings.json").read_bytes())
    except OSError:
        pass
    return spare


SETTINGS_DIR = choose_dir()
SETTINGS_FILE = SETTINGS_DIR / "settings.json"
LOG_FILE = SETTINGS_DIR / "log.csv"
LOG_MAX_BYTES = 1_000_000  # Больше — старый журнал уходит в log.old.csv

IS_WINDOWS = platform.system().lower() == "windows"
IS_MAC = platform.system().lower() == "darwin"
APP_VERSION = "2.3"
__author__ = "Смирнов Александр"


_HOST_RE = re.compile(
    r"^(?=.{1,253}$)[A-Za-z0-9_][A-Za-z0-9_-]{0,62}(?:\.[A-Za-z0-9_-]{1,63})*\.?$"
)


def split_target(target: str) -> tuple[str, Optional[int]]:
    """'host:порт' -> ('host', порт); 'host' -> ('host', None)."""
    host, sep, port = target.rpartition(":")
    return (host, int(port)) if sep else (target, None)


def parse_target(text: str) -> str:
    """Проверяет адрес вида IP, имя, IP:порт или имя:порт.

    Возвращает нормализованную строку или бросает ValueError.
    """
    text = text.strip()
    host, port = text, None
    if ":" in text:
        host, _, port_s = text.rpartition(":")
        if not port_s.isdigit() or not 1 <= int(port_s) <= 65535:
            raise ValueError(text)
        port = int(port_s)
    try:
        host = str(ipaddress.IPv4Address(host))
    except ValueError:
        # Только цифры и точки, но не IPv4 (например 192.0.2) — ошибка
        if not _HOST_RE.match(host) or host.replace(".", "").isdigit():
            raise ValueError(text) from None
        host = host.lower().rstrip(".")
    return f"{host}:{port}" if port else host


def target_key(target: str):
    """Ключ сортировки: сначала IP по порядку, затем имена по алфавиту."""
    host, port = split_target(target)
    try:
        return (0, int(ipaddress.IPv4Address(host)), "", port or 0)
    except ValueError:
        return (1, 0, host, port or 0)


def resource_path(name: str) -> Path:
    """Путь к ресурсу (иконке) и в скрипте, и внутри PyInstaller-exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base / "assets" / name


def save_settings(settings: dict):
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(
        json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8",
    )


def clamp_delay(value) -> int:
    """Приводит задержку к диапазону ползунка и кратности шага."""
    try:
        ms = int(float(value))
    except (TypeError, ValueError):
        ms = PING_DELAY_DEFAULT
    ms = min(PING_DELAY_MAX, max(PING_DELAY_MIN, ms))
    steps = round((ms - PING_DELAY_MIN) / PING_DELAY_STEP)
    return PING_DELAY_MIN + steps * PING_DELAY_STEP


def _int_in(value, lo, hi, default):
    """Целое в [lo, hi] или default."""
    try:
        v = int(float(value))
    except (TypeError, ValueError):
        return default
    return v if lo <= v <= hi else default


def _clean_targets(items, allowed=None) -> list:
    """Корректные адреса из списка (некорректные пропускаются)."""
    out = set()
    if isinstance(items, (list, tuple)):
        for item in items:
            try:
                target = parse_target(str(item))
            except ValueError:
                continue
            if allowed is None or target in allowed:
                out.add(target)
    return sorted(out, key=target_key)


def _parse_categories(data: dict, ips: list) -> dict:
    """Читает категории из JSON; «Все» всегда присутствует."""
    cats = {ALL_CATEGORY: list(ips)}
    raw = data.get("categories", {})
    if not isinstance(raw, dict):
        return cats
    allowed = set(ips)
    for name, items in raw.items():
        name = str(name).strip()
        if not name or name in (ALL_CATEGORY, FOUND_CATEGORY):
            continue
        valid = _clean_targets(items, allowed)
        if valid and len(cats) < MAX_CATEGORIES:
            cats[name] = valid
    if ALL_CATEGORY in raw:
        all_ips = _clean_targets(raw[ALL_CATEGORY], allowed)
        if all_ips:
            cats[ALL_CATEGORY] = all_ips
    return cats


# Кто бежит по дорожке — выбирается в настройках
RUNNERS = {"raccoon": "Енот", "horse": "Лошадка"}
RUNNER_DEFAULT = "raccoon"


def default_settings() -> dict:
    ips = sorted(DEFAULT_IPS, key=target_key)
    return {
        "ips": ips,
        "alpha": DEFAULT_ALPHA,
        "delay": PING_DELAY_DEFAULT,
        "labels": dict(DEFAULT_LABELS),
        "categories": {ALL_CATEGORY: list(ips)},
        "slow_ms": SLOW_MS_DEFAULT,
        "fail_threshold": FAIL_THRESHOLD_DEFAULT,
        "runner": RUNNER_DEFAULT,
        "find": "",
        "notify": True,
        "sound": True,
        "window": None,
        "locked": False,
        "active_cat": ALL_CATEGORY,
    }


def load_settings() -> dict:
    """Читает настройки; если файла нет или он повреждён — создаёт дефолтные."""
    if SETTINGS_FILE.exists():
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("не объект")
            ips = _clean_targets(data["ips"])
            if not ips:
                raise ValueError("пустой список")
            labels = {
                t: str(text).strip()[:MAX_LABEL_LEN]
                for t, text in data.get("labels", {}).items()
                if t in ips and str(text).strip()
            }
            window = data.get("window")
            if not (isinstance(window, list) and len(window) == 2
                    and all(isinstance(v, int) for v in window)):
                window = None
            return {
                "ips": ips,
                "alpha": min(1.0, max(0.2, float(data.get("alpha", DEFAULT_ALPHA)))),
                "delay": clamp_delay(data.get("delay", PING_DELAY_DEFAULT)),
                "labels": labels,
                "categories": _parse_categories(data, ips),
                "slow_ms": _int_in(data.get("slow_ms"), 1, 10000, SLOW_MS_DEFAULT),
                "fail_threshold": _int_in(data.get("fail_threshold"), 1, 20,
                                          FAIL_THRESHOLD_DEFAULT),
                "runner": data["runner"] if data.get("runner") in list(RUNNERS) else RUNNER_DEFAULT,
                "find": data["find"] if isinstance(data.get("find"), str) else "",
                "notify": bool(data.get("notify", True)),
                "sound": bool(data.get("sound", True)),
                "window": window,
                "locked": bool(data.get("locked", False)),
                "active_cat": str(data.get("active_cat", ALL_CATEGORY)),
            }
        except (ValueError, KeyError, TypeError, OSError, AttributeError):
            # Повреждённый файл — сохраняем копию и пересоздаём дефолтные
            try:
                SETTINGS_FILE.replace(SETTINGS_FILE.with_suffix(".json.bak"))
            except OSError:
                pass
    settings = default_settings()
    try:
        save_settings(settings)
    except OSError:
        pass  # Папка закрыта антивирусом — работаем без сохранения
    return settings


SETTINGS = load_settings()
SORTED_IPS = SETTINGS["ips"]          # Все адреса (общий список)
LABELS = SETTINGS["labels"]           # адрес -> подпись
CATEGORIES = SETTINGS["categories"]   # имя -> список адресов; «Все» всегда есть


def persist():
    """Сохраняет текущие SETTINGS на диск (ошибки записи не роняют программу)."""
    try:
        save_settings(SETTINGS)
    except OSError:
        pass


def ensure_log() -> Path:
    """Создаёт журнал с заголовком; слишком большой — переносит в log.old.csv."""
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    if LOG_FILE.exists() and LOG_FILE.stat().st_size > LOG_MAX_BYTES:
        LOG_FILE.replace(LOG_FILE.with_name("log.old.csv"))
    if not LOG_FILE.exists():
        # utf-8-sig и «;» — чтобы Excel сразу открыл с кириллицей и колонками
        with LOG_FILE.open("w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f, delimiter=";").writerow(
                ["Время", "Адрес", "Подпись", "Событие", "Подробности"])
    return LOG_FILE


def log_event(target: str, event: str, details: str = ""):
    try:
        ensure_log()
        with LOG_FILE.open("a", newline="", encoding="utf-8") as f:
            csv.writer(f, delimiter=";").writerow([
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                target, LABELS.get(target, ""), event, details,
            ])
    except OSError:
        pass


def open_path(path):
    """Открывает файл или ссылку программой по умолчанию."""
    try:
        if IS_WINDOWS:
            os.startfile(str(path))  # noqa: S606
        elif IS_MAC:
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError:
        pass


def fmt_duration(seconds: float, full: bool = False) -> str:
    """45с, 12м, 3ч, 2д; full=True — с второй единицей (12м 30с)."""
    sec = max(0, int(seconds))
    if sec < 60:
        return f"{sec}с"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m}м {s}с" if full and s else f"{m}м"
    h, m = divmod(m, 60)
    if h < 24:
        return f"{h}ч {m}м" if full and m else f"{h}ч"
    d, h = divmod(h, 24)
    return f"{d}д {h}ч" if full and h else f"{d}д"


def fmt_rtt(rtt: float) -> str:
    return "<1 мс" if rtt < 1 else f"{rtt:.0f} мс"


class HostState:
    """Состояние одного адреса. Пишет только его поток пинга."""

    def __init__(self):
        self.online: Optional[bool] = None  # None — ещё не определено
        self.fails = 0                      # Неудач подряд
        self.rtt: Optional[float] = None    # Последний отклик, мс
        self.since = time.time()            # Когда установился текущий статус
        self.history: deque = deque(maxlen=HISTORY_LEN)  # мс или None
        self.addr: Optional[str] = None     # IP, в который разрешилось имя
        self.error = ""                     # Причина последней неудачи
        self.source: Optional[str] = None   # Карта ПК, через которую отвечает
        self.near = True                    # У ПК есть адрес в этой сети
        self.version = 0                    # Растёт с каждым результатом


host_states: dict[str, HostState] = {}
# Адреса, которые сейчас мониторятся (потоки сверяются с этим множеством)
active_ips: set = set()
# Адреса, для которых сейчас жив поток пинга
monitored_ips: set = set()
# Временно приостановленные пользователем (не сохраняются)
paused_targets: set = set()
# Защищает active_ips/monitored_ips от гонки «удалили и сразу вернули»
ips_lock = threading.Lock()
# Параметры, которые потоки читают на каждой итерации
ping_config = {
    "delay_ms": SETTINGS["delay"],
    "slow_ms": SETTINGS["slow_ms"],
    "fail_threshold": SETTINGS["fail_threshold"],
}
# Смены статуса (kind, адрес, длительность прошлого статуса) для главного потока
events: queue.Queue = queue.Queue()

# Время отклика: «time=12 ms», «время=1мс», «время<1мс»; запасной вариант —
# число с единицей прямо перед TTL (любой язык Windows)
_RTT_PATTERNS = [
    re.compile(r"(?:time|время)\s*([=<])\s*(\d+(?:[.,]\d+)?)"),
    re.compile(r"([=<])\s*(\d+(?:[.,]\d+)?)\s*[^\W\d_]*\s+ttl="),
]


def _decode(raw: bytes) -> str:
    if IS_WINDOWS:
        try:
            return raw.decode("oem", errors="ignore").lower()  # cp866 и т.п.
        except LookupError:
            pass
    return raw.decode("utf-8", errors="ignore").lower()


# Сетевые карты ПК. VPN на этом ПК может «отвечать» за любой адрес (и на ping, и на
# подключение к порту), поэтому проверка идёт с привязкой к адресу карты — мимо VPN.

_ifaces_lock = threading.Lock()
_ifaces_cache: tuple[float, list, set] = (-100.0, [], set())
IFACES_TTL = 5.0  # Секунд: карту могли включить или сменить адрес


def _ip_table(func: str, row_size: int) -> list:
    """Таблица iphlpapi: число строк (DWORD) + строки."""
    fn = getattr(ctypes.WinDLL("iphlpapi"), func)
    size = ctypes.c_ulong(0)
    fn(None, ctypes.byref(size), 0)
    for _ in range(3):  # Таблица могла вырасти между вызовами
        buf = ctypes.create_string_buffer(max(size.value, 4))
        code = fn(buf, ctypes.byref(size), 0)
        if code == 0:
            raw = buf.raw
            count = struct.unpack_from("<I", raw, 0)[0]
            return [raw[4 + i * row_size:4 + (i + 1) * row_size] for i in range(count)]
        if code != 122:  # Не ERROR_INSUFFICIENT_BUFFER
            break
    return []


def interfaces() -> tuple[list, set]:
    """([(адрес ПК, длина маски, номер карты)], {номера карт со шлюзом})."""
    global _ifaces_cache
    if not IS_WINDOWS:
        return [], set()
    with _ifaces_lock:
        if time.monotonic() - _ifaces_cache[0] > IFACES_TTL:
            cards = []
            for row in _ip_table("GetIpAddrTable", 24):
                ip = socket.inet_ntoa(row[0:4])
                index, mask = struct.unpack_from("<II", row, 4)
                if mask and not ip.startswith(("0.", "127.", "169.254.")):
                    cards.append((ip, bin(mask).count("1"), index))
            gateways = {
                struct.unpack_from("<I", row, 16)[0]
                for row in _ip_table("GetIpForwardTable", 56) if not any(row[0:8])
            }
            _ifaces_cache = (time.monotonic(), cards, gateways)
        return _ifaces_cache[1], _ifaces_cache[2]


def routes(addr: str) -> tuple[list, bool]:
    """(адреса карт, через которые проверять; есть ли у ПК адрес в этой сети).

    Сначала карты той же сети (точная маска — раньше), иначе карты со шлюзом.
    Карты /30–/32 — туннели VPN, через них не проверяем. None — путь выберет Windows.
    """
    cards, gateways = interfaces()
    ip = ipaddress.ip_address(addr)
    if not cards or ip.is_loopback:
        return [None], True
    if any(addr == c[0] for c in cards):
        return [None], True  # Этот же компьютер
    near = [c for c in cards if c[1] < 30
            and ip in ipaddress.ip_network(f"{c[0]}/{c[1]}", strict=False)]
    if near:
        return [c[0] for c in sorted(near, key=lambda c: -c[1])], True
    # По одному адресу на карту со шлюзом
    via = {c[2]: c[0] for c in reversed(cards) if c[2] in gateways and c[1] < 30}
    return list(via.values()) or [None], False


_icmp: Any = None


def _icmp_api():
    global _icmp
    if _icmp is None:
        lib = ctypes.WinDLL("iphlpapi")
        ptr, u32 = ctypes.c_void_p, ctypes.c_uint32
        lib.IcmpCreateFile.restype = ptr
        lib.IcmpCloseHandle.argtypes = [ptr]
        lib.IcmpSendEcho2Ex.argtypes = [ptr, ptr, ptr, ptr, u32, u32, ptr,
                                        ctypes.c_uint16, ptr, ptr, u32, u32]
        lib.IcmpSendEcho2Ex.restype = u32
        _icmp = lib
    return _icmp


def icmp_ping(addr: str, source: Optional[str]) -> Optional[float]:
    """Ping средствами Windows без запуска ping.exe; source — адрес карты ПК."""
    lib = _icmp_api()
    handle = lib.IcmpCreateFile()
    if not handle or handle == ctypes.c_void_p(-1).value:
        return None
    try:
        dst = struct.unpack("<I", socket.inet_aton(addr))[0]
        src = struct.unpack("<I", socket.inet_aton(source))[0] if source else 0
        data = b"MassPing"
        buf = ctypes.create_string_buffer(256)
        count = lib.IcmpSendEcho2Ex(handle, None, None, None, src, dst, data, len(data),
                                    None, buf, len(buf), int(PROBE_TIMEOUT * 1000))
        if not count:
            return None
        who, status, rtt = struct.unpack_from("<III", buf.raw, 0)
        if status != 0 or who != dst:
            return None  # «Узел недоступен» присылает шлюз, а не сам хост
        return float(rtt) if rtt else 0.5  # 0 — быстрее 1 мс
    finally:
        lib.IcmpCloseHandle(handle)


# Чем проверять: None — ещё не ясно, "api" — ping напрямую, "exe" — системным ping.exe,
# "tcp" — обычным подключением (открыт порт или отказ — устройство живо).
# Антивирус может молча глушить ping у неподписанной программы, а подключения пропускать.
TCP_PORTS = (80, 22, 443, 554)
ping_method: dict[str, Optional[str]] = {"use": None}


def ping_host(addr: str, source: Optional[str] = None) -> Optional[float]:
    """1 пакет ICMP. Возвращает отклик в мс или None, если ответа нет."""
    if not IS_WINDOWS:
        return ping_exe(addr)
    if ping_method["use"] == "tcp":
        rtt = tcp_alive(addr, source)
        if rtt is not None:
            return rtt
    elif ping_method["use"] != "exe":
        rtt = icmp_ping(addr, source)
        if rtt is not None:
            if source:  # Ответ самого ПК ничего не доказывает
                ping_method["use"] = "api"
            return rtt
        if ping_method["use"] == "api":
            return None
    rtt = ping_exe(addr, source)
    if rtt is not None:
        if source and ping_method["use"] != "api":
            ping_method["use"] = "exe"
        return rtt
    if ping_method["use"] is None and source:
        rtt = tcp_alive(addr, source)
        if rtt is not None and ping_method["use"] is None:
            ping_method["use"] = "tcp"
        return rtt
    return None


def tcp_alive(addr: str, source: Optional[str] = None) -> Optional[float]:
    """Отклик в мс, если адрес принял подключение или отказал в нём; иначе None."""
    started = time.perf_counter()
    waiting = []
    try:
        for port in TCP_PORTS:  # Все порты сразу, чтобы не ждать каждый по секунде
            s = socket.socket()
            waiting.append(s)
            s.setblocking(False)
            try:
                if source:
                    s.bind((source, 0))
                s.connect_ex((addr, port))
            except OSError:
                continue
        left = list(waiting)
        while left:
            rest = PROBE_TIMEOUT - (time.perf_counter() - started)
            if rest <= 0:
                return None
            _, ready, failed = select.select([], left, left, rest)
            for s in set(ready) | set(failed):
                code = s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
                if code in (0, 10061, 111):  # Подключились или «отказано» — отвечает само устройство
                    return (time.perf_counter() - started) * 1000
                left.remove(s)
        return None
    except OSError:
        return None
    finally:
        for s in waiting:
            s.close()


def ping_exe(addr: str, source: Optional[str] = None) -> Optional[float]:
    """То же через программу ping; source — адрес карты ПК (Windows: ping -S)."""
    # Таймаут 1 с: Windows -w и macOS -W — в мс, Linux -W — в секундах
    param_count = "-n" if IS_WINDOWS else "-c"
    param_timeout = "-w" if IS_WINDOWS else "-W"
    timeout_val = "1000" if IS_WINDOWS or IS_MAC else "1"

    command = ["ping", param_count, "1", param_timeout, timeout_val, addr]
    if source and IS_WINDOWS:
        command[1:1] = ["-S", source]
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,  # У программы без консоли своего stdin нет
        "stdout": subprocess.PIPE, "stderr": subprocess.DEVNULL,
    }
    if IS_WINDOWS:
        # Не показывать мелькающее окно консоли при каждом пинге
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    started = time.perf_counter()
    result = subprocess.run(command, check=False,
                            timeout=PROBE_TIMEOUT + 4, **kwargs)
    elapsed = (time.perf_counter() - started) * 1000
    if result.returncode != 0:
        return None
    # Windows может вернуть 0 при "Destination host unreachable" от шлюза.
    # Настоящий ответ хоста всегда содержит "TTL=" — проверяем его.
    output = _decode(result.stdout)
    if "ttl=" not in output:
        return None
    for pattern in _RTT_PATTERNS:
        match = pattern.search(output)
        if match:
            value = float(match.group(2).replace(",", "."))
            return value / 2 if match.group(1) == "<" else value
    return elapsed  # Формат не распознан — хотя бы примерное время


def tcp_probe(addr: str, port: int, source: Optional[str] = None) -> float:
    """Время установки TCP-соединения в мс; OSError, если порт недоступен."""
    started = time.perf_counter()
    with socket.create_connection((addr, port), timeout=PROBE_TIMEOUT,
                                  source_address=(source, 0) if source else None):
        pass
    return (time.perf_counter() - started) * 1000


def resolve(host: str) -> str:
    try:
        return str(ipaddress.IPv4Address(host))
    except ValueError:
        return socket.gethostbyname(host)


def probe(target: str, st: HostState) -> tuple[Optional[float], str]:
    """Одна проверка адреса: (отклик в мс или None, причина неудачи)."""
    host, port = split_target(target)
    try:
        st.addr = resolve(host)
    except OSError:
        return None, "имя не найдено (DNS)"
    sources, near = routes(st.addr)
    st.near = near
    if st.online and st.source in sources:
        sources = [st.source]  # На связи — только его карта: пропажа видна быстрее
    # Карта, через которую отвечал в прошлый раз, — первой
    error = ""
    for source in sorted(sources, key=lambda s: s != st.source):
        if port:
            try:
                rtt = tcp_probe(st.addr, port, source)
            except ConnectionRefusedError:
                error = f"порт {port} закрыт"
                continue
            except OSError:
                error = error or f"порт {port} не отвечает"
                continue
        else:
            rtt = ping_host(st.addr, source)
            if rtt is None:
                error = "нет ответа на ping"
                continue
        st.source = source
        return rtt, ""
    if not near and ipaddress.ip_address(st.addr).is_private:
        error += f"; у ПК нет адреса в сети {st.addr.rsplit('.', 1)[0]}.x"
    return None, error


def record_result(target: str, st: HostState, rtt: Optional[float], error: str):
    """Учитывает результат проверки и сообщает о смене статуса."""
    now = time.time()
    st.history.append(rtt)
    if rtt is not None:
        st.rtt, st.fails, st.error = rtt, 0, ""
        if st.online is not True:
            if st.online is False:
                events.put(("up", target, now - st.since))
            st.online, st.since = True, now
    else:
        st.fails += 1
        st.error = error
        # Одна потерянная посылка ещё не падение — ждём N подряд
        if st.fails >= ping_config["fail_threshold"] and st.online is not False:
            if st.online is True:
                events.put(("down", target, now - st.since))
            st.online, st.since = False, now
    st.version += 1


def monitor_host(target: str):
    """Фоновый поток непрерывной проверки одного адреса.

    Задержка и пороги берутся из ping_config на каждой итерации.
    """
    st = host_states[target]
    while True:
        with ips_lock:
            if target not in active_ips:
                monitored_ips.discard(target)  # Даём запустить поток заново
                return
        if target in paused_targets:
            time.sleep(0.3)
            continue
        try:
            rtt, error = probe(target, st)
        except Exception:  # noqa: BLE001 — любой сбой = хост недоступен
            rtt, error = None, "ошибка проверки"
        if target not in paused_targets:  # Могли приостановить во время проверки
            record_result(target, st, rtt, error)
        time.sleep(ping_config["delay_ms"] / 1000)  # мс -> секунды


def start_monitoring(targets):
    """Задаёт список мониторинга и запускает потоки для новых адресов."""
    with ips_lock:
        active_ips.clear()
        active_ips.update(targets)
        for target in targets:
            host_states.setdefault(target, HostState())
            if target not in monitored_ips:
                monitored_ips.add(target)
                threading.Thread(
                    target=monitor_host, args=(target,), daemon=True,
                ).start()


FIND_OFF, FIND_ALL = "", "*"   # SETTINGS["find"]: выключен, все карты или имя карты
WORK_NET = "192.0.2."        # Рабочая сеть — не перебирать никогда
FIND_PAUSE = 15.0              # Секунд между обходами сети
FIND_THREADS = 256             # Windows ждёт молчащий адрес около 3 с
FORGET_AFTER = 90.0            # Столько не видно — устройство убирается из найденных
PROXY_LIMIT = 16               # Один MAC на стольких адресах — это шлюз отвечает за всех


def card_name(index: int) -> str:
    """Имя карты как в Windows («Ethernet 2»)."""
    try:
        lib, luid = ctypes.WinDLL("iphlpapi"), ctypes.c_uint64(0)
        buf = ctypes.create_unicode_buffer(257)
        if (lib.ConvertInterfaceIndexToLuid(ctypes.c_ulong(index), ctypes.byref(luid)) == 0
                and lib.ConvertInterfaceLuidToAlias(ctypes.byref(luid), buf, ctypes.c_size_t(257)) == 0
                and buf.value):
            return buf.value
    except (OSError, AttributeError):
        pass
    return f"карта {index}"


def find_cards() -> dict:
    """Карты, где можно искать: {имя: [(адрес ПК, длина маски)]}.

    Все подсети карты, кроме рабочей (WORK_NET). Карты со шлюзом по умолчанию (офис, интернет)
    и /30–/32 (туннели VPN) не годятся.
    """
    cards, gateways = interfaces()
    out: dict[str, list] = {}
    for ip, prefix, index in cards:
        if (prefix < 30 and index not in gateways and not ip.startswith(WORK_NET)
                and ipaddress.ip_address(ip).is_private):
            out.setdefault(card_name(index), []).append((ip, prefix))
    return out


def find_targets(choice: str) -> list:
    """[(адрес, адрес карты ПК)] для обхода. Сеть больше /24 — только своя /24."""
    if choice == FIND_OFF:
        return []
    own = {c[0] for c in interfaces()[0]}
    out = {}
    for name, addresses in find_cards().items():
        if choice not in (FIND_ALL, name):
            continue
        seen = set()  # У карты бывает несколько адресов в одной сети
        for ip, prefix in addresses:
            net = ipaddress.ip_network(f"{ip}/{max(prefix, 24)}", strict=False)
            if net in seen:
                continue
            seen.add(net)
            for host in net.hosts():
                if str(host) not in own:
                    out[(str(host), ip)] = None
    return list(out)


def arp(addr: str, source: str) -> Optional[str]:
    """MAC устройства или None. Отвечает любое включённое, даже если ping у него закрыт."""
    mac, size = ctypes.create_string_buffer(8), ctypes.c_ulong(6)
    dst, src = (ctypes.c_uint32(struct.unpack("<I", socket.inet_aton(a))[0]) for a in (addr, source))
    if ctypes.WinDLL("iphlpapi").SendARP(dst, src, mac, ctypes.byref(size)) or size.value != 6:
        return None
    raw = mac.raw[:6]
    return raw.hex(":").upper() if any(raw) else None


class Finder:
    """Фоновый поиск устройств, подключённых к сетевой карте."""

    def __init__(self):
        self.found: dict[str, tuple[str, float]] = {}  # адрес -> (MAC, когда видели)
        self.version = 0               # Растёт, когда меняется список найденных
        self.status = ""               # Что показать, пока список пуст
        self._choice = FIND_OFF
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def set(self, choice: str):
        """Включает, выключает поиск или меняет карту."""
        if choice == self._choice:
            return
        with self._lock:
            self._choice = choice
            self.found = {}
            self.version += 1
            self.status = "Ищу устройства…" if choice else ""
        self._wake.set()
        if choice and self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def _run(self):
        while True:
            self._wake.clear()
            choice = self._choice
            if choice:
                try:
                    self.scan(choice)
                except Exception as e:  # noqa: BLE001 — сбой обхода не должен остановить поиск
                    self.status = f"Поиск не удался: {type(e).__name__}"
            self._wake.wait(FIND_PAUSE if choice else None)

    def scan(self, choice: str):
        """Один обход: новые появляются сразу, пропавшие убираются в конце."""
        targets = find_targets(choice)
        macs: dict[str, set] = {}

        def check(item):
            if self._choice != choice:
                return                 # Карту сменили — этот обход больше не нужен
            mac = arp(*item)
            if mac:
                self._add(choice, item[0], mac, macs)

        if targets:
            with ThreadPoolExecutor(FIND_THREADS) as pool:
                list(pool.map(check, targets))
        self._forget(choice)
        self.status = "Устройств не найдено" if targets else "Карта не подключена или не подходит"

    def _add(self, choice: str, addr: str, mac: str, macs: dict):
        with self._lock:
            if self._choice != choice:
                return
            same = macs.setdefault(mac, set())
            same.add(addr)
            if len(same) > PROXY_LIMIT:
                for extra in same:
                    self.version += self.found.pop(extra, None) is not None
                return
            if addr not in self.found:
                self.version += 1
            self.found[addr] = (mac, time.monotonic())

    def _forget(self, choice: str):
        now = time.monotonic()
        with self._lock:
            if self._choice != choice:
                return
            for addr, (mac, seen) in list(self.found.items()):
                st = host_states.get(addr)
                if st and st.online and addr not in paused_targets:
                    self.found[addr] = (mac, now)
                elif now - seen > FORGET_AFTER:
                    del self.found[addr]
                    self.version += 1

    def mac(self, target: str) -> Optional[str]:
        item = self.found.get(target)
        return item[0] if item else None

    def no_ping(self, target: str, st: Optional[HostState]) -> bool:
        """Устройство в сети есть, но на ping не отвечало ни разу."""
        item = self.found.get(target)
        return bool(item and st and st.online is False
                    and time.monotonic() - item[1] < FORGET_AFTER
                    and all(r is None for r in list(st.history)))


finder = Finder()


TRAY_COLORS = {
    "green": (0xA6, 0xE3, 0xA1),
    "yellow": (0xF9, 0xE2, 0xAF),
    "red": (0xF3, 0x8B, 0xA8),
    "grey": (0x6C, 0x70, 0x86),
}


def make_dot_ico(rgb, size: int = 32) -> bytes:
    """ICO-файл с цветным кругом (32 бит, сглаженные края)."""
    red, green, blue = rgb
    center, radius = (size - 1) / 2, size / 2 - 1.5
    pixels = bytearray()
    for y in range(size):
        for x in range(size):
            dist = ((x - center) ** 2 + (y - center) ** 2) ** 0.5
            alpha = max(0.0, min(1.0, radius + 0.5 - dist))
            pixels += bytes((blue, green, red, int(alpha * 255)))
    and_mask = bytes(((size + 31) // 32) * 4 * size)
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0,
                         len(pixels) + len(and_mask), 0, 0, 0, 0)
    image = header + bytes(pixels) + and_mask
    return (struct.pack("<HHH", 0, 1, 1)
            + struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(image), 22)
            + image)


SM_CXSMICON = 49
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x10
GWL_EXSTYLE = -20
WS_EX_APPWINDOW = 0x00040000
WS_EX_TOOLWINDOW = 0x00000080

if IS_WINDOWS:
    import winsound
    from ctypes import wintypes as wt

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    LRESULT = wt.LPARAM
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
            ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
            ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH),
            ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT),
            ("uFlags", wt.UINT), ("uCallbackMessage", wt.UINT),
            ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
            ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD),
            ("szInfo", wt.WCHAR * 256), ("uVersion", wt.UINT),
            ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
            ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wt.HICON),
        ]

    _user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _user32.DefWindowProcW.restype = LRESULT
    _user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    _user32.RegisterClassW.restype = wt.ATOM
    _user32.CreateWindowExW.argtypes = [
        wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
    ]
    _user32.CreateWindowExW.restype = wt.HWND
    _user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND,
                                    wt.UINT, wt.UINT]
    _user32.GetMessageW.restype = wt.BOOL
    _user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
    _user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
    _user32.DispatchMessageW.restype = LRESULT
    _user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _user32.PostQuitMessage.argtypes = [ctypes.c_int]
    _user32.CreatePopupMenu.restype = wt.HMENU
    _user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t,
                                    wt.LPCWSTR]
    _user32.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, wt.HWND,
                                       ctypes.c_void_p]
    _user32.TrackPopupMenu.restype = ctypes.c_int
    _user32.DestroyMenu.argtypes = [wt.HMENU]
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
    _user32.SetForegroundWindow.argtypes = [wt.HWND]
    _user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT,
                                   ctypes.c_int, ctypes.c_int, wt.UINT]
    _user32.LoadImageW.restype = wt.HANDLE
    _user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    _user32.RegisterWindowMessageW.argtypes = [wt.LPCWSTR]
    _user32.RegisterWindowMessageW.restype = wt.UINT
    _shell32.Shell_NotifyIconW.argtypes = [wt.DWORD,
                                           ctypes.POINTER(NOTIFYICONDATAW)]
    _shell32.Shell_NotifyIconW.restype = wt.BOOL
    _kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
    _kernel32.GetModuleHandleW.restype = wt.HMODULE


def screen_bounds(root: tk.Tk) -> tuple[int, int, int, int]:
    """(x, y, ширина, высота) всего рабочего стола, с учётом всех мониторов."""
    if IS_WINDOWS:
        gsm = _user32.GetSystemMetrics
        width, height = gsm(78), gsm(79)  # SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN
        if width and height:
            return gsm(76), gsm(77), width, height
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


class TrayIcon:
    """Иконка в трее Windows через Shell_NotifyIcon (без сторонних библиотек).

    Невидимое окно со своим потоком принимает клики по иконке;
    команды для интерфейса складываются в очередь commands.
    """

    WM_TRAY = 0x8000 + 1  # WM_APP + 1
    NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
    NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10
    MENU: ClassVar = [
        (1, "Показать / скрыть", "toggle"),
        (2, "Открыть журнал", "log"),
        (0, None, None),
        (3, "Выход", "quit"),
    ]

    def __init__(self, icon_dir: Path):
        self.commands: queue.Queue = queue.Queue()
        self.ok = False
        self.hwnd = None
        self._icon_dir = icon_dir
        self._icons: dict = {}
        self._color: Optional[str] = None
        self._tip = "MassPing"
        self._msg_taskbar = -1
        ready = threading.Event()
        threading.Thread(target=self._run, args=(ready,), daemon=True).start()
        ready.wait(3)

    def _run(self, ready: threading.Event):
        try:
            hinst = _kernel32.GetModuleHandleW(None)
            self._wndproc = WNDPROC(self._wnd_proc)  # Держим ссылку
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._wndproc
            wc.hInstance = hinst
            wc.lpszClassName = f"MassPingTray{os.getpid()}"
            if not _user32.RegisterClassW(ctypes.byref(wc)):
                raise OSError("RegisterClassW")
            self.hwnd = _user32.CreateWindowExW(
                0, wc.lpszClassName, "MassPing tray", 0, 0, 0, 0, 0,
                None, None, hinst, None,
            )
            if not self.hwnd:
                raise OSError("CreateWindowExW")
            # Сообщение, которое Explorer шлёт после перезапуска панели задач
            self._msg_taskbar = _user32.RegisterWindowMessageW("TaskbarCreated")
            self._make_icons()
            self.ok = self._notify(self.NIM_ADD, color="grey", tip=self._tip)
        except Exception:  # noqa: BLE001 — без трея программа работает дальше
            self.ok = False
        finally:
            ready.set()
        if not self.ok:
            return
        msg = wt.MSG()
        while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            _user32.TranslateMessage(ctypes.byref(msg))
            _user32.DispatchMessageW(ctypes.byref(msg))

    def _make_icons(self):
        self._icon_dir.mkdir(parents=True, exist_ok=True)
        size = _user32.GetSystemMetrics(SM_CXSMICON) or 16
        for name, rgb in TRAY_COLORS.items():
            path = self._icon_dir / f"tray_{name}.ico"
            path.write_bytes(make_dot_ico(rgb))
            self._icons[name] = _user32.LoadImageW(None, str(path), IMAGE_ICON, size, size, LR_LOADFROMFILE)

    def _notify(self, action, color=None, tip=None, title="", text="",
                warn=False) -> bool:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        if action == self.NIM_ADD:
            nid.uFlags |= self.NIF_MESSAGE
            nid.uCallbackMessage = self.WM_TRAY
        if color:
            nid.uFlags |= self.NIF_ICON
            nid.hIcon = self._icons.get(color)
            self._color = color
        if tip is not None:
            nid.uFlags |= self.NIF_TIP
            nid.szTip = tip[:127]
            self._tip = tip
        if text:
            nid.uFlags |= self.NIF_INFO
            nid.szInfo = text[:255]
            nid.szInfoTitle = title[:63]
            nid.dwInfoFlags = 2 if warn else 1  # NIIF_WARNING / NIIF_INFO
        return bool(_shell32.Shell_NotifyIconW(action, ctypes.byref(nid)))

    def _wnd_proc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == self.WM_TRAY:
                event = lparam & 0xFFFF
                if event == 0x0202:    # WM_LBUTTONUP
                    self.commands.put("toggle")
                elif event == 0x0205:  # WM_RBUTTONUP
                    self._show_menu()
                return 0
            if msg == self._msg_taskbar:  # Explorer перезапущен — вернуть иконку
                self._notify(self.NIM_ADD, color=self._color or "grey",
                             tip=self._tip)
                return 0
            if msg == 0x0002:  # WM_DESTROY
                _user32.PostQuitMessage(0)
                return 0
        except Exception:  # noqa: BLE001, S110
            pass
        return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _show_menu(self):
        menu = _user32.CreatePopupMenu()
        for cid, text, _ in self.MENU:
            if cid:
                _user32.AppendMenuW(menu, 0, cid, text)          # MF_STRING
            else:
                _user32.AppendMenuW(menu, 0x800, 0, None)        # MF_SEPARATOR
        point = wt.POINT()
        _user32.GetCursorPos(ctypes.byref(point))
        _user32.SetForegroundWindow(self.hwnd)  # Иначе меню не закрывается
        # TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_NONOTIFY
        cmd = _user32.TrackPopupMenu(menu, 0x0100 | 0x0002 | 0x0080,
                                     point.x, point.y, 0, self.hwnd, None)
        _user32.PostMessageW(self.hwnd, 0, 0, 0)
        _user32.DestroyMenu(menu)
        for cid, _, name in self.MENU:
            if cid and cid == cmd:
                self.commands.put(name)

    def update(self, color: str, tip: str):
        """Цвет и подсказка иконки (вызывается только при изменении)."""
        if self.ok and (color != self._color or tip != self._tip):
            self._notify(self.NIM_MODIFY, color=color, tip=tip)

    def balloon(self, title: str, text: str, warn: bool):
        if self.ok:
            self._notify(self.NIM_MODIFY, title=title, text=text, warn=warn)

    def close(self):
        if self.ok:
            self._notify(self.NIM_DELETE)
            self.ok = False
            _user32.PostMessageW(self.hwnd, 0x0010, 0, 0)  # WM_CLOSE


TRACK_W, TRACK_H = 150, 30     # Дорожка в строке адреса, пикселей
RUNNER_W, RUNNER_H = 30, 22      # Картинка бегуна
RUNNER_X = 26                   # Где на дорожке стоит бегун (левый край)
GROUND_Y = TRACK_H - 2         # Линия земли
JUMP_HALF = 22                 # За сколько пикселей до барьера начинается прыжок
HURDLE_GAP = 2 * JUMP_HALF + 4  # Ближе барьеры не ставятся: иначе не приземлиться
DEN_W = 36                  # Ширина домика (бак или стойло)
DEN_X = RUNNER_X - 3         # Где домик останавливается
GALLOP_FRAMES = 8
ANIM_MS = 40                   # Кадр анимации

# Окрас: (шерсть, дальние лапы, тёмное, светлое)
RACCOON_COATS = [
    ((0x9A, 0xA0, 0xB4), (0x6A, 0x6F, 0x82), (0x45, 0x43, 0x55), (0xF0, 0xF1, 0xF8)),  # серый
    ((0xB5, 0x93, 0x78), (0x7D, 0x64, 0x50), (0x55, 0x40, 0x38), (0xFB, 0xEE, 0xDC)),  # бурый
    ((0xC9, 0xCD, 0xDA), (0x8B, 0x90, 0xA2), (0x54, 0x55, 0x6A), (0xFF, 0xFF, 0xFF)),  # серебристый
    ((0xD0, 0x8E, 0x62), (0x92, 0x60, 0x40), (0x5C, 0x3B, 0x34), (0xFF, 0xE9, 0xCF)),  # рыжий
]
RACCOON_EYE = (0xFF, 0xFF, 0xFF)
APPLE = (0xF3, 0x8B, 0xA8)


class RunnerTrack:
    """Дорожка одного адреса: где барьеры, домик и бегун. Без окна — только расчёт.

    mode: "run" — есть связь, "stall" — нет связи (домой),
    "wait" — ещё не определено, "pause" — приостановлен.
    """

    def __init__(self, parked: bool = False, kind: str = RUNNER_DEFAULT):
        self.kind = kind          # Кто бежит — ключ RUNNERS
        self.mode = "stall" if parked else "wait"
        self.hurdles: list = []   # [x середины, высота, "slow" | "lost"]
        self.den: Optional[float] = DEN_X if parked else None
        self.dist = 0.0           # Пройдено — от него зависят ноги и кочки
        self.clock = 0.0

    @property
    def parked(self) -> bool:
        return self.mode == "stall" and self.den == DEN_X

    @property
    def moving(self) -> bool:
        return self.mode == "run" or (self.mode == "stall" and not self.parked)

    def result(self, rtt: Optional[float], slow: float):
        """Новая проверка: медленный или потерянный ответ ставит барьер впереди."""
        if self.mode != "run" or (rtt is not None and rtt <= slow):
            return
        height = 9.0 if rtt is None else 4 + 5 * min(1.0, (rtt - slow) / (3 * slow))
        kind = "lost" if rtt is None else "slow"
        last = self.hurdles[-1] if self.hurdles else None
        if last and last[0] > TRACK_W + 4 - HURDLE_GAP:
            # Барьер рядом уже есть — он становится выше, а не двоится
            if height > last[1] and last[0] > RUNNER_X + RUNNER_W / 2 + JUMP_HALF:
                last[1] = height
            if kind == "lost":
                last[2] = kind
            return
        self.hurdles.append([TRACK_W + 4.0, height, kind])

    def step(self, dt: float, mode: str, rtt: Optional[float] = None,
             slow: float = SLOW_MS_DEFAULT):
        """Прошло dt секунд."""
        self.clock += dt
        self.mode = mode
        if mode == "stall" and (self.den is None or self.den < DEN_X):
            # Домик появляется справа, за последним барьером
            last = self.hurdles[-1][0] if self.hurdles else 0
            self.den = max(TRACK_W + 4.0, last + HURDLE_GAP)
        if not self.moving:
            return
        if mode == "stall":
            speed = 80.0                       # Домой — бегом
        else:                                  # Чем меньше отклик, тем резвее
            speed = 58.0 - 26.0 * min(1.0, (rtt or 0) / max(1, slow))
        shift = speed * dt
        if mode == "stall":
            shift = min(shift, self.den - DEN_X)
        self.dist += shift
        for hurdle in self.hurdles:
            hurdle[0] -= shift
        self.hurdles = [h for h in self.hurdles if h[0] > -8]
        if self.den is not None:
            self.den -= shift
            if mode == "stall" and self.den - DEN_X < 0.01:
                self.den = DEN_X
            elif self.den < -DEN_W - 6:
                self.den = None

    def pose(self) -> tuple:
        """(кадр, на сколько пикселей бегун над землёй)."""
        lift, rising = 0.0, True
        for x, height, _kind in self.hurdles:
            d = x - (RUNNER_X + RUNNER_W / 2)
            if abs(d) < JUMP_HALF:
                lift = (3 + height * 0.45) * (1 - (d / JUMP_HALF) ** 2)
                rising = d > 0
        if lift > 1:
            return ("up" if rising else "down"), lift
        if self.moving:
            return f"run{int(self.dist / 5) % GALLOP_FRAMES}", lift
        if self.kind == "horse":       # Стоит: изредка кивает; на паузе щиплет траву
            if self.mode == "pause":
                return ("graze" if self.clock % 5 < 3.8 else "stand"), 0.0
            return ("nod" if self.clock % 4 > 3.5 else "stand"), 0.0
        # Енот изредка моргает; на паузе грызёт яблоко, без связи выглядывает из бака
        if self.mode == "pause":
            return ("eat1" if self.clock % 4 < 2.4 and self.clock % 0.6 < 0.3 else "eat0"), 0.0
        if self.parked:
            return ("peek_blink" if self.clock % 4 > 3.8 else "peek"), 1.0
        return ("nod" if self.clock % 4 > 3.8 else "stand"), 0.0


def raccoon_shapes(frame: str) -> list:
    """Енот из «капсул» (x1, y1, r1, x2, y2, r2, слой) — снизу вверх по слоям.

    Слои: 0 — шерсть, 1 — дальние лапы, 2 — тёмное (маска, кольца хвоста, лапки),
    3 — светлое (морда, брови), 4 — глаз, 5 — яблоко.
    """
    shapes = []
    if frame.startswith("peek"):                   # Выглядывает из бака — мордой к нам
        for side in (-1, 1):
            shapes += [
                (15 + side * 3.5, 4.2, 1.9, 15 + side * 4.3, 2.4, 1.2, 0),       # Уши
                (15 + side * 3.8, 3.6, 0.9, 15 + side * 4.1, 2.8, 0.6, 2),
            ]
        shapes.append((13.2, 7.0, 4.2, 16.8, 7.0, 4.2, 0))
        for side in (-1, 1):
            shapes += [
                (15 + side * 1.8, 4.4, 0.6, 15 + side * 4.6, 5.2, 0.6, 3),       # Брови
                (15 + side * 2.5, 7.0, 1.7, 15 + side * 4.8, 8.0, 1.4, 2),       # Маска
                (15 + side * 6.8, 11.2, 1.2, 15 + side * 8.2, 11.2, 1.2, 0),     # Лапки на краю
            ]
            if frame == "peek":                    # Во втором кадре моргает
                shapes.append((15 + side * 2.5, 7.0, 0.72, 15 + side * 2.5, 7.0, 0.72, 4))
        shapes += [(15, 9.6, 1.4, 15, 10.4, 1.4, 3), (14.7, 9.4, 0.8, 15.3, 9.4, 0.8, 2)]
        return shapes

    pitch = {"up": -0.3, "down": 0.26}.get(frame, 0.0)
    # Лапы: (угол бедра, сгиб) — задняя дальняя, задняя, передняя дальняя, передняя
    if frame.startswith("run"):
        phase = int(frame[3:]) * 2 * math.pi / GALLOP_FRAMES
        legs = []
        for shift in (0.7, 0.0, 3.1, 2.4):
            a = phase + shift
            legs.append((0.8 * math.sin(a), 1.2 * max(0.0, math.cos(a))))
        pitch = 0.07 * math.sin(phase)
    elif frame == "up":
        legs = [(-0.7, 0.2), (-0.9, 0.2), (1.2, 0.5), (1.0, 0.4)]
    elif frame == "down":
        legs = [(-0.5, 0.6), (-0.7, 0.6), (0.8, 0.2), (0.6, 0.1)]
    else:
        legs = [(0.2, 0.1), (-0.08, 0.1), (0.16, 0.05), (-0.04, 0.0)]

    cos_p, sin_p = math.cos(pitch), math.sin(pitch)

    def turn(x, y):
        dx, dy = x - 14, y - 12
        return 14 + dx * cos_p - dy * sin_p, 12 + dx * sin_p + dy * cos_p

    def part(x1, y1, r1, x2, y2, r2, layer):
        shapes.append((*turn(x1, y1), r1, *turn(x2, y2), r2, layer))

    def leg(x, y, hip, bend, layer):
        x, y = turn(x, y)
        kx, ky = x + 3.4 * math.sin(hip), y + 3.4 * math.cos(hip)
        low = hip - bend
        fx, fy = kx + 3.0 * math.sin(low), ky + 3.0 * math.cos(low)
        shapes.append((x, y, 1.9, kx, ky, 1.3, layer))
        shapes.append((kx, ky, 1.2, fx, fy, 0.9, 2))
        shapes.append((fx, fy, 0.9, fx + 0.9, fy + 0.1, 0.8, 2))

    def tail(points):
        """Пушистый хвост: тёмные и светлые кольца, кончик тёмный."""
        for i, b in enumerate(points):
            r = (1.6, 1.9, 2.1, 2.0, 1.5)[i]
            part(*b, r, *b, r, 3 if i % 2 else 2)

    def head(x, y):
        """Голова боком, (x, y) — её середина."""
        part(x - 2.0, y - 2.6, 1.5, x - 2.5, y - 4.2, 1.0, 0)      # Уши
        part(x - 2.1, y - 3.0, 0.7, x - 2.4, y - 4.0, 0.5, 2)
        part(x + 1.0, y - 2.8, 1.2, x + 1.0, y - 4.2, 0.8, 0)
        part(x - 0.6, y, 3.6, x + 1.0, y + 0.3, 3.1, 0)
        part(x - 1.6, y + 2.0, 1.2, x + 1.0, y + 2.3, 1.0, 3)      # Щека
        part(x + 2.2, y + 1.5, 1.6, x + 4.6, y + 1.9, 1.0, 3)      # Морда
        part(x + 0.4, y - 1.6, 0.8, x + 3.0, y - 1.0, 0.6, 3)      # Бровь
        part(x - 1.6, y + 0.9, 1.1, x + 2.8, y + 0.4, 1.3, 2)      # Маска
        part(x + 5.2, y + 1.4, 0.8, x + 5.2, y + 1.4, 0.8, 2)      # Нос
        if frame != "nod":
            part(x + 1.7, y + 0.3, 0.65, x + 1.7, y + 0.3, 0.65, 4)

    if frame.startswith("eat"):                    # Пауза: сидит и грызёт яблоко
        bite = 0.7 if frame == "eat1" else 0.0
        tail([(7.6, 18.8), (5.6, 18.6), (3.8, 17.4), (2.6, 15.5), (2.4, 13.4)])
        part(12.0, 16.4, 4.3, 14.2, 11.6, 3.2, 0)
        part(12.6, 19.6, 1.5, 17.0, 20.2, 0.9, 2)                  # Задняя лапа
        head(16.6, 7.2 + bite)
        part(22.0, 12.2, 1.9, 22.0, 12.2, 1.9, 5)
        part(14.8, 13.2, 1.4, 18.4, 14.4, 1.1, 0)
        part(18.4, 14.4, 1.1, 21.0, 13.2, 0.9, 2)                  # Передняя лапа
        return shapes

    leg(9.6, 13.8, *legs[0], 1)
    leg(18.2, 13.8, *legs[2], 1)
    if frame.startswith("run"):                    # Хвост на бегу покачивается
        w = 0.9 * math.sin(int(frame[3:]) * 2 * math.pi / GALLOP_FRAMES)
        tail([(6.2, 10.2), (4.4, 9.2 + w / 4), (3.0, 7.6 + w / 2), (2.4, 5.6 + w * 0.8), (2.6, 3.6 + w)])
    elif frame in ("up", "down"):
        tail([(6.4, 10.4), (4.6, 9.8), (3.2, 8.4), (2.6, 6.5), (2.6, 4.6)])
    else:
        tail([(6.0, 11.6), (4.4, 12.8), (3.4, 14.6), (2.9, 16.6), (2.6, 18.6)])
    part(10.0, 11.4, 4.2, 17.4, 12.0, 3.4, 0)      # Туловище
    leg(9.4, 13.8, *legs[1], 0)
    leg(17.8, 13.8, *legs[3], 0)
    head(22.0, 9.6 if frame == "nod" else 8.8)
    return shapes


# Масти: (туловище, дальние ноги, грива и хвост)
HORSE_COATS = [
    ((0xD0, 0x8B, 0x5B), (0x8F, 0x5E, 0x3D), (0x6B, 0x41, 0x2A)),  # гнедая
    ((0xE9, 0xD5, 0xB0), (0xA8, 0x98, 0x7A), (0xFF, 0xF6, 0xE0)),  # соловая
    ((0xB9, 0xC0, 0xD8), (0x7D, 0x84, 0x9C), (0xE8, 0xEB, 0xF7)),  # серая
    ((0xDB, 0x78, 0x42), (0x97, 0x50, 0x2B), (0xF4, 0xC0, 0x82)),  # рыжая
]
HORSE_EYE = (0x1E, 0x1E, 0x2E)


def horse_shapes(frame: str) -> list:
    """Лошадка из «капсул» (x1, y1, r1, x2, y2, r2, слой) — снизу вверх по слоям.

    Слои: 0 — туловище, 1 — дальние ноги, 2 — грива и хвост, 3 — глаз.
    """
    pitch = {"up": -0.22, "down": 0.2}.get(frame, 0.0)
    # Ноги: (угол бедра, сгиб) — задняя дальняя, задняя, передняя дальняя, передняя
    if frame.startswith("run"):
        phase = int(frame[3:]) * 2 * math.pi / GALLOP_FRAMES
        legs = []
        for shift in (0.7, 0.0, 3.1, 2.4):
            a = phase + shift
            legs.append((0.8 * math.sin(a), 1.3 * max(0.0, math.cos(a))))
        pitch = 0.06 * math.sin(phase)
    elif frame == "up":
        legs = [(-0.75, 0.25), (-0.95, 0.2), (1.1, 1.9), (0.9, 1.8)]
    elif frame == "down":
        legs = [(0.1, 1.3), (-0.1, 1.4), (0.95, 0.3), (0.75, 0.2)]
    else:
        legs = [(0.16, 0.1), (-0.08, 0.1), (0.14, 0.05), (-0.04, 0.0)]

    cos_p, sin_p = math.cos(pitch), math.sin(pitch)

    def turn(x, y):
        dx, dy = x - 13, y - 10.5
        return 13 + dx * cos_p - dy * sin_p, 10.5 + dx * sin_p + dy * cos_p

    shapes = []

    def part(x1, y1, r1, x2, y2, r2, layer):
        shapes.append((*turn(x1, y1), r1, *turn(x2, y2), r2, layer))

    def leg(x, y, hip, bend, layer):
        x, y = turn(x, y)
        kx, ky = x + 4.6 * math.sin(hip), y + 4.6 * math.cos(hip)
        low = hip - bend
        fx, fy = kx + 4.4 * math.sin(low), ky + 4.4 * math.cos(low)
        shapes.append((x, y, 1.7, kx, ky, 0.95, layer))
        shapes.append((kx, ky, 0.95, fx, fy, 0.75, layer))

    leg(8.6, 11.4, *legs[0], 1)
    leg(17.8, 11.4, *legs[2], 1)
    if frame in ("run0", "run1", "run2", "run3", "run4", "run5", "run6", "run7", "up", "down"):
        part(5.6, 9.0, 1.1, 2.6, 8.8, 1.2, 2)      # Хвост развевается
        part(2.6, 8.8, 1.2, 0.8, 11.0, 0.5, 2)
    else:
        part(5.4, 9.0, 1.0, 3.8, 11.5, 1.1, 2)
        part(3.8, 11.5, 1.1, 3.6, 16.0, 0.6, 2)
    part(8.2, 10.0, 3.1, 17.6, 10.1, 3.0, 0)       # Туловище
    leg(8.2, 11.4, *legs[1], 0)
    leg(17.4, 11.4, *legs[3], 0)
    # Шея и голова: холка, затылок, нос
    nape, nose = {
        "graze": ((23.2, 14.2), (25.0, 18.6)),
        "nod": ((23.6, 5.8), (26.6, 9.2)),
    }.get(frame, ((22.8, 3.9), (26.6, 6.2)))
    part(18.2, 9.2, 2.5, *nape, 1.5, 0)
    part(*nape, 1.6, *nose, 1.0, 0)
    part(nape[0] - 0.4, nape[1] - 1.0, 0.6, nape[0] - 0.2, nape[1] - 2.9, 0.35, 0)  # Ухо
    part(nape[0] - 1.3, nape[1] - 0.9, 0.9, 16.8, 7.0, 0.9, 2)                      # Грива
    ex = nape[0] + (nose[0] - nape[0]) * 0.3
    ey = nape[1] + (nose[1] - nape[1]) * 0.3 - 0.3
    part(ex, ey, 0.5, ex, ey, 0.5, 3)
    return shapes


def runner_mask(shapes: list, n: int = 4) -> list:
    """Для каждого пикселя — сколько из n×n точек занял каждый слой (сглаженные края)."""
    width, height = RUNNER_W * n, RUNNER_H * n
    grid = bytearray(b"\xff") * (width * height)
    for x1, y1, r1, x2, y2, r2, layer in shapes:
        r = max(r1, r2)
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy
        for j in range(max(0, int((min(y1, y2) - r) * n)), min(height, int((max(y1, y2) + r) * n) + 2)):
            py = (j + 0.5) / n
            for i in range(max(0, int((min(x1, x2) - r) * n)), min(width, int((max(x1, x2) + r) * n) + 2)):
                px = (i + 0.5) / n
                t = ((px - x1) * dx + (py - y1) * dy) / length2 if length2 else 0.0
                t = 0.0 if t < 0 else 1.0 if t > 1 else t
                ox, oy, rad = px - x1 - t * dx, py - y1 - t * dy, r1 + t * (r2 - r1)
                if ox * ox + oy * oy <= rad * rad:
                    grid[j * width + i] = layer
    mask = []
    for y in range(RUNNER_H):
        for x in range(RUNNER_W):
            counts = [0] * 6
            for j in range(y * n, y * n + n):
                for layer in grid[j * width + x * n:j * width + x * n + n]:
                    if layer != 0xFF:
                        counts[layer] += 1
            mask.append(counts)
    return mask


def runner_png(mask: list, colors: tuple, n: int = 4) -> bytes:
    """PNG с прозрачностью (его понимает tkinter, сторонние библиотеки не нужны)."""
    raw = bytearray()
    for i, counts in enumerate(mask):
        if i % RUNNER_W == 0:
            raw.append(0)
        total = sum(counts)
        if total:
            raw.extend(sum(c * col[k] for c, col in zip(counts, colors)) // total for k in range(3))
            raw.append(total * 255 // (n * n))
        else:
            raw.extend(bytes(4))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", RUNNER_W, RUNNER_H, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b""))


_MOVES = [f"run{i}" for i in range(GALLOP_FRAMES)] + ["up", "down", "stand", "nod"]
# Кто бежит: (рисунок, кадры, окрасы, остальные цвета по слоям)
RUNNER_ART = {
    "raccoon": (raccoon_shapes, [*_MOVES, "eat0", "eat1", "peek", "peek_blink"],
                RACCOON_COATS, (RACCOON_EYE, APPLE)),
    "horse": (horse_shapes, [*_MOVES, "graze"], HORSE_COATS, (HORSE_EYE,)),
}


class RunnerView:
    """Рисует RunnerTrack на холсте строки."""

    GROUND = "#585b70"
    TUFT = "#45475a"
    INSIDE = "#11111b"
    TIN = "#5f7f86"
    TIN_DARK = "#46616a"
    RIM = "#8fb0b5"
    WALL = "#2b2b3f"
    ROOF = "#8a4a5c"
    WOOD = "#9a7150"
    WOOD_DARK = "#6b4c35"
    _masks: ClassVar[dict] = {}

    def __init__(self, parent, bg: str, sprites: dict, colors: dict, parked: bool,
                 kind: str = RUNNER_DEFAULT):
        self.track = RunnerTrack(parked, kind)
        self.sprites, self.colors = sprites, colors
        self.version = None            # До какой проверки барьеры уже расставлены
        c = self.canvas = tk.Canvas(parent, width=TRACK_W, height=TRACK_H, bg=bg,
                                    highlightthickness=0)
        c.create_line(0, GROUND_Y, TRACK_W, GROUND_Y, fill=self.GROUND)
        self.tufts = [c.create_line(0, 0, 0, 0, fill=self.TUFT) for _ in range(5)]
        if kind == "horse":
            self._make_stable(c)
        else:
            self._make_bin(c)
        self.den_at = 0.0
        self.drawn = None
        self.draw()

    def _make_bin(self, c):
        """Мусорный бак енота."""
        # Нутро и откинутая крышка — за енотом, передняя стенка — перед ним
        w, rim = DEN_W, 19
        c.create_line(w - 3, rim, w + 2, rim - 13, fill=self.TIN_DARK, width=3, tags="den")
        c.create_oval(3, rim - 3, w - 3, rim + 3, fill=self.INSIDE, outline="", tags="den")
        self.runner = c.create_image(RUNNER_X, 0, anchor="nw")
        c.create_polygon(3, rim, w - 3, rim, w - 5, GROUND_Y, 5, GROUND_Y,
                         fill=self.TIN, outline="", tags="den")
        for x in range(10, w - 6, 5):
            c.create_line(x, rim + 2, x, GROUND_Y, fill=self.TIN_DARK, tags="den")
        c.create_line(2, rim, w - 2, rim, fill=self.RIM, width=2, tags="den")

    def _make_stable(self, c):
        """Стойло лошадки."""
        # Задняя стена и крыша — за лошадкой, дверца — перед ней
        w, top, door = DEN_W, 10, 18
        c.create_rectangle(2, top, w - 2, GROUND_Y, fill=self.WALL, outline="", tags="den")
        c.create_polygon(-1, top, w / 2, 1, w + 1, top, fill=self.ROOF, outline="", tags="den")
        self.runner = c.create_image(RUNNER_X, 0, anchor="nw")
        c.create_rectangle(2, door, w - 2, GROUND_Y, fill=self.WOOD, outline="", tags="den")
        for x in range(9, w - 4, 7):
            c.create_line(x, door + 2, x, GROUND_Y, fill=self.WOOD_DARK, tags="den")
        c.create_line(2, door, w - 2, door, fill=self.WOOD_DARK, width=2, tags="den")
        for x in (1, w - 3):
            c.create_rectangle(x, top, x + 2, GROUND_Y, fill=self.WOOD_DARK, outline="", tags="den")

    @classmethod
    def load_sprites(cls, root, kind: str) -> list:
        """Картинки всех окрасов: [{кадр: PhotoImage}]."""
        shapes, frames, coats, extra = RUNNER_ART[kind]
        if kind not in cls._masks:
            cls._masks[kind] = {f: runner_mask(shapes(f)) for f in frames}
        return [{f: tk.PhotoImage(master=root, data=base64.b64encode(runner_png(m, (*coat, *extra))),
                                  format="png")
                 for f, m in cls._masks[kind].items()} for coat in coats]

    def update(self, st: Optional[HostState], paused: bool, dt: float):
        slow = ping_config["slow_ms"]
        if st is not None:
            version, history = st.version, list(st.history)
            fresh = version - self.version if self.version is not None else 0
            self.version = version
            for rtt in history[-fresh:] if fresh > 0 else ():
                self.track.result(rtt, slow)
        if paused:
            mode = "pause"
        elif st is None or st.online is None:
            mode = "wait"
        else:
            mode = "run" if st.online else "stall"
        self.track.step(dt, mode, st.rtt if st else None, slow)
        self.draw()

    def draw(self):
        t, c = self.track, self.canvas
        frame, lift = t.pose()
        y = GROUND_Y + 1 - RUNNER_H - round(lift)
        state = (frame, y, round(t.dist), t.den is None, [(h[1], h[2]) for h in t.hurdles])
        if state == self.drawn:
            return                     # Стоит на месте — перерисовывать нечего
        self.drawn = state
        for i, tuft in enumerate(self.tufts):
            x = (i * 37 + (i % 2) * 9 - t.dist) % (TRACK_W + 12) - 8
            c.coords(tuft, x, GROUND_Y + 1, x + 4 + i % 3 * 2, GROUND_Y + 1)
        c.delete("hurdle")
        for x, height, kind in t.hurdles:
            color, top = self.colors[kind], GROUND_Y - round(height)
            x = round(x)
            for post in (x - 3, x + 3):
                c.create_line(post, top - 1, post, GROUND_Y, fill=color, tags="hurdle")
            for bar in range(top, GROUND_Y - 1, 3):
                c.create_line(x - 3, bar, x + 4, bar, fill=color, tags="hurdle")
        c.tag_lower("hurdle", self.runner)
        place = -200.0 if t.den is None else round(t.den)
        c.move("den", place - self.den_at, 0)
        self.den_at = place
        c.itemconfig(self.runner, image=self.sprites[frame])
        c.coords(self.runner, RUNNER_X, y)


class MassPingApp:
    BG = "#1e1e2e"
    FG = "#cdd6f4"
    GREEN = "#a6e3a1"
    YELLOW = "#f9e2af"
    RED = "#f38ba8"
    DIM = "#6c7086"
    ACCENT = "#89b4fa"
    BTN_BG = "#313244"

    SPINNER_FRAMES: ClassVar[list[str]] = ["|", "/", "—", "\\"]

    def __init__(self, root: tk.Tk, link=None):
        self.root = root
        self.link = link  # Связь с другими копиями и с УТИ Флешером
        self.locked = False
        self.frame_idx = 0
        self.rows = {}  # адрес -> виджеты строки
        self.sprites = {}  # Кто бежит -> картинки (рисуются при первом показе)
        self._anim_at = time.monotonic()
        self._drag_offset = None
        self.alpha = SETTINGS["alpha"]
        self.ping_delay = SETTINGS["delay"]  # Текущая задержка, мс
        # Сохранённые значения — для отката по «Отмене»
        self._saved_alpha = self.alpha
        self._saved_delay = self.ping_delay
        self.settings_open = False
        # Всплывающая подсказка над строкой
        self._tip_target = None
        self._tip_win = None
        self._tip_label = None
        self._tip_show_job = None
        self._tip_hide_job = None

        root.title("MassPing")
        root.configure(bg=self.BG)
        root.resizable(False, False)
        self._set_taskbar_icon()
        root.overrideredirect(True)  # Убрать системный заголовок окна
        root.attributes("-alpha", self.alpha)  # Полупрозрачный фон
        root.protocol("WM_DELETE_WINDOW", self.quit)

        # Сохранённое положение окна (не даём окну оказаться за экраном)
        self._pos = None
        if SETTINGS.get("window"):
            vx, vy, vw, vh = screen_bounds(root)
            x = min(max(SETTINGS["window"][0], vx), vx + vw - 80)
            y = min(max(SETTINGS["window"][1], vy), vy + vh - 40)
            self._pos = (x, y)
            root.geometry(f"+{x}+{y}")

        self.tray = TrayIcon(SETTINGS_DIR) if IS_WINDOWS else None
        if self.tray and not self.tray.ok:
            self.tray = None

        # Верхняя панель: заголовок + счётчик + кнопки
        top = tk.Frame(root, bg=self.BG)
        top.pack(fill="x", padx=10, pady=(10, 4))

        title = tk.Label(
            top, text="MassPing", bg=self.BG, fg=self.FG,
            font=("Segoe UI", 11, "bold"),
        )
        title.pack(side="left")

        close_btn = tk.Button(
            top, text="✕", bg=self.BG, fg=self.DIM,
            activebackground=self.RED, activeforeground=self.BG,
            relief="flat", bd=0, width=3, cursor="hand2",
            font=("Segoe UI", 11), command=self.quit,
        )
        close_btn.pack(side="right")

        if self.tray:
            tk.Button(
                top, text="—", bg=self.BG, fg=self.DIM,
                activebackground=self.BTN_BG, activeforeground=self.FG,
                relief="flat", bd=0, width=3, cursor="hand2",
                font=("Segoe UI", 11), command=self.toggle_visible,
            ).pack(side="right")

        self.lock_btn = tk.Button(
            top, text="🔓", bg=self.BTN_BG, fg=self.FG,
            activebackground=self.BTN_BG, activeforeground=self.FG,
            relief="flat", bd=0, width=3, cursor="hand2",
            font=("Segoe UI Emoji", 11), command=self.toggle_lock,
        )
        self.lock_btn.pack(side="right", padx=(0, 4))

        gear_btn = tk.Button(
            top, text="⚙", bg=self.BG, fg=self.DIM,
            activebackground=self.BTN_BG, activeforeground=self.FG,
            relief="flat", bd=0, width=3, cursor="hand2",
            font=("Segoe UI", 11), command=self.open_settings,
        )
        gear_btn.pack(side="right")

        self.summary = tk.Label(
            top, text="", bg=self.BG, fg=self.DIM, font=("Segoe UI", 9),
        )
        self.summary.pack(side="right", padx=(0, 8))

        # Перетаскивание окна мышью (системного заголовка больше нет)
        for widget in (top, title, self.summary):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", self._drag_end)

        # Список адресов
        self.body = tk.Frame(root, bg=self.BG)
        self.body.pack(fill="both", padx=10, pady=(0, 10))

        # Ряд кнопок категорий (виден, только если категорий больше одной)
        self.cat_bar = tk.Frame(root, bg=self.BG)
        self.active_cat = SETTINGS.get("active_cat", ALL_CATEGORY)
        finder.set(SETTINGS["find"])
        self._found_version = finder.version
        self.empty_label = None  # Надпись вместо строк, пока ничего не найдено
        self.rebuild_cat_bar()
        self.rebuild_rows()

        if SETTINGS.get("locked"):
            self.toggle_lock(save=False)

        # Фоновые потоки проверки — по одному на адрес
        self._watch()

        self._animate()
        self.refresh()

    def _set_taskbar_icon(self):
        """Иконка в панели задач: overrideredirect-окно скрыто из taskbar,
        поэтому на Windows показываем его через AppUserModelID + WS_EX_APPWINDOW."""
        ico = resource_path("massping.ico")
        if not ico.exists():
            return
        if IS_WINDOWS:
            # Отдельный AppUserModelID — Windows покажет нашу иконку, а не python
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MassPing.App")
            # Отложенно: к этому моменту окно уже пересоздано и отображено
            self.root.after(300, self._apply_appwindow)
        try:
            self.root.iconbitmap(default=str(ico))
        except tk.TclError:
            pass

    def _apply_appwindow(self):
        """Показать overrideredirect-окно в панели задач (Windows)."""
        if not IS_WINDOWS or not resource_path("massping.ico").exists():
            return
        user32 = ctypes.windll.user32
        # После overrideredirect Tk пересоздаёт окно — берём свежий HWND
        # (winfo_id — внутренний виджет, реальный toplevel — его родитель)
        hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style = (style | WS_EX_APPWINDOW) & ~WS_EX_TOOLWINDOW
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        # Перечитать стиль: скрыть/показать + SWP_FRAMECHANGED
        user32.ShowWindow(hwnd, 0)
        user32.ShowWindow(hwnd, 5)
        user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0,
                            0x0001 | 0x0002 | 0x0004 | 0x0020)

    def toggle_visible(self):
        """Свернуть в трей / развернуть из трея."""
        if self.root.state() == "withdrawn":
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", self.locked)
            self.root.after(50, self._apply_appwindow)
        else:
            self._tip_hide()
            self._save_window_pos()
            self.root.withdraw()

    def bring_up(self):
        """Показать окно поверх других: программу запустили ещё раз."""
        if self.root.state() == "withdrawn":
            self.toggle_visible()
        self.root.attributes("-topmost", True)
        self.root.lift()
        self.root.after(300, lambda: self.root.attributes("-topmost", self.locked))

    def quit(self):
        self._save_window_pos()
        if self.tray:
            self.tray.close()
        self.root.destroy()

    def _save_window_pos(self):
        if self.root.winfo_ismapped():
            self._pos = (self.root.winfo_x(), self.root.winfo_y())
        if self._pos:
            SETTINGS["window"] = list(self._pos)
            persist()

    def rebuild_cat_bar(self):
        """Пересоздаёт ряд кнопок категорий; без доп. категорий ряд скрыт."""
        for widget in self.cat_bar.winfo_children():
            widget.destroy()
        names = [*CATEGORIES, *([FOUND_CATEGORY] if SETTINGS["find"] else [])]
        if self.active_cat not in names:
            self.active_cat = ALL_CATEGORY
        if len(names) <= 1 or self.settings_open:
            self.cat_bar.pack_forget()
            return

        for name in names:
            active = name == self.active_cat
            tk.Button(
                self.cat_bar,
                text=f"{name}: {len(finder.found)}" if name == FOUND_CATEGORY else name,
                bg=self.ACCENT if active else self.BTN_BG,
                fg=self.BG if active else self.FG,
                activebackground=self.ACCENT, activeforeground=self.BG,
                relief="flat", bd=0, padx=8, pady=2, cursor="hand2",
                font=("Segoe UI", 9),
                command=lambda n=name: self.select_category(n),
            ).pack(side="left", padx=(0, 4))
        self.cat_bar.pack(fill="x", padx=10, pady=(0, 4), before=self.body)
        self.cat_bar.pack_propagate(True)

    def select_category(self, name):
        if name == self.active_cat:
            return
        self.active_cat = name
        SETTINGS["active_cat"] = name
        persist()
        self.rebuild_cat_bar()
        self.rebuild_rows()

    def current_ips(self):
        """Адреса активной категории (отсортированные)."""
        if self.active_cat == FOUND_CATEGORY:
            return sorted(finder.found, key=target_key)
        return sorted(CATEGORIES.get(self.active_cat, []), key=target_key)

    @staticmethod
    def _watch():
        """Проверять свой список и всё найденное на карте."""
        start_monitoring(sorted({*SORTED_IPS, *list(finder.found)}, key=target_key))

    def _update_found(self):
        """Список найденных изменился — новые начинаем проверять, строки обновляем."""
        if self.empty_label:
            self.empty_label.configure(text=finder.status)
        if finder.version == self._found_version:
            return
        self._found_version = finder.version
        self._watch()
        if self.settings_open:
            return                     # Обновится при закрытии настроек
        self.rebuild_cat_bar()
        if self.active_cat == FOUND_CATEGORY:
            self.rebuild_rows()
        else:
            self._fit_window()

    @staticmethod
    def _add_to_list(target: str):
        """Найденное устройство — в свой постоянный список."""
        for items in (SORTED_IPS, CATEGORIES[ALL_CATEGORY]):
            if target not in items:
                items.append(target)
                items.sort(key=target_key)
        persist()

    def rebuild_rows(self):
        """Пересоздаёт строки списка (после изменения настроек)."""
        self._tip_hide()
        for widget in self.body.winfo_children():
            widget.destroy()
        runners = {ip: row["runner"] for ip, row in self.rows.items()}
        self.rows.clear()
        self.empty_label = None

        ips = self.current_ips()
        hidden = 0
        if self.active_cat == FOUND_CATEGORY:
            fits = max(5, (self.root.winfo_screenheight() - 200) // (TRACK_H + 2))
            hidden = max(0, len(ips) - fits)
            ips = ips[:fits]
        font = tkfont.Font(family="Consolas", size=11)
        char_w = font.measure("0")
        # Ширина колонки имён — по самой длинной подписи, но в разумных пределах
        name_px = max((font.measure(LABELS.get(ip, ip)) for ip in ips),
                      default=0)
        name_px = min(name_px, PANEL_WIDTH - 110) + char_w
        name_chars = max(1, name_px // char_w)

        kind = SETTINGS["runner"]
        if kind not in self.sprites:
            self.sprites[kind] = RunnerView.load_sprites(self.root, kind)
        sprites = self.sprites[kind]

        for ip in ips:
            row = tk.Frame(self.body, bg=self.BG)
            row.pack(fill="x", pady=1)

            canvas = tk.Canvas(
                row, width=14, height=14, bg=self.BG, highlightthickness=0,
            )
            canvas.pack(side="left", padx=(0, 8))
            dot = canvas.create_oval(2, 2, 12, 12, fill=self.DIM, outline="")

            # Подпись вместо адреса, если задана (обрезается до MAX_LABEL_LEN)
            name = tk.Label(
                row, text=LABELS.get(ip, ip), bg=self.BG, fg=self.FG,
                font=("Consolas", 11), anchor="w", width=name_chars,
            )
            name.pack(side="left")

            status = tk.Label(
                row, text="", bg=self.BG, fg=self.DIM,
                font=("Consolas", 11), anchor="w", width=10,
            )
            status.pack(side="left")

            # Енот или лошадка: бежит по дорожке, прыгает через медленные и потерянные ответы
            st = host_states.get(ip)
            runner = RunnerView(
                row, self.BG, sprites[len(self.rows) % len(sprites)],
                {"slow": self.YELLOW, "lost": self.RED},
                parked=bool(st and st.online is False and ip not in paused_targets),
                kind=kind,
            )
            old = runners.get(ip)
            if old and old.track.kind == kind:  # Бежит дальше с того же места
                runner.track, runner.version = old.track, old.version
            runner.canvas.pack(side="left", padx=(4, 0))

            for widget in (row, canvas, name, status, runner.canvas):
                widget.bind("<Enter>", lambda _e, t=ip: self._tip_enter(t))
                widget.bind("<Leave>", lambda _e: self._tip_leave())
                widget.bind("<Button-3>", lambda e, t=ip: self._row_menu(e, t))

            self.rows[ip] = {
                "canvas": canvas, "dot": dot, "status": status,
                "runner": runner,
            }

        if not ips or hidden:
            note = tk.Frame(self.body, bg=self.BG)
            note.pack(fill="x", pady=4)
            label = tk.Label(
                note, text=f"…и ещё {hidden}" if hidden else finder.status,
                bg=self.BG, fg=self.DIM, font=("Segoe UI", 9), anchor="w", width=38,
            )
            label.pack(side="left")
            if not ips:
                self.empty_label = label

        self._fit_window()

    def _row_view(self, st: Optional[HostState], paused: bool, spinner: str,
                  now: float):
        """(цвет точки, текст статуса, цвет текста) для строки."""
        if paused:
            return self.DIM, "пауза", self.DIM
        if st is None or st.online is None:
            return self.DIM, spinner, self.DIM
        if st.online:
            slow = st.rtt is not None and st.rtt > ping_config["slow_ms"]
            color = self.YELLOW if slow or st.fails else self.GREEN
            text = fmt_rtt(st.rtt) if st.rtt is not None else "online"
            return color, text, color
        # Палочка крутится, пока ждём возвращения адреса
        return self.RED, f"{spinner} ↓ " + fmt_duration(now - st.since), self.RED

    def _animate(self):
        """Кадр анимации бегунов (свёрнутое окно не рисуется)."""
        now = time.monotonic()
        dt = min(0.2, now - self._anim_at)  # После подвисания — без скачка
        self._anim_at = now
        if self.root.state() != "withdrawn":
            for ip, row in self.rows.items():
                row["runner"].update(host_states.get(ip), ip in paused_targets, dt)
        self.root.after(ANIM_MS, self._animate)

    def _row_menu(self, event, target: str):
        """Меню по правому клику на строке."""
        self._tip_hide()
        host, port = split_target(target)
        menu = tk.Menu(
            self.root, tearoff=0, bg=self.BTN_BG, fg=self.FG,
            activebackground=self.ACCENT, activeforeground=self.BG, bd=0,
            font=("Segoe UI", 9),
        )
        menu.add_command(label="Копировать адрес",
                         command=lambda: self._copy(target))
        url = f"http://{target}" if port else f"http://{host}"
        menu.add_command(label=f"Открыть {url}",
                         command=lambda: webbrowser.open(url))
        if not port:
            menu.add_command(label=f"Открыть https://{host}",
                             command=lambda: webbrowser.open(f"https://{host}"))
        if IS_WINDOWS:
            menu.add_command(label="Подключиться по RDP",
                             command=lambda: self._launch(["mstsc", f"/v:{host}"]))
        menu.add_command(label="Подключиться по SSH",
                         command=lambda: self._open_ssh(host))
        menu.add_separator()
        if target not in SORTED_IPS:
            menu.add_command(label="Добавить в свой список",
                             command=lambda: self._add_to_list(target))
        paused = target in paused_targets
        menu.add_command(
            label="Возобновить проверку" if paused else "Приостановить проверку",
            command=lambda: self._toggle_pause(target),
        )
        menu.add_separator()
        menu.add_command(label="Открыть журнал",
                         command=lambda: open_path(ensure_log()))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _copy(self, text: str):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    @staticmethod
    def _launch(command: list, **kwargs):
        try:
            subprocess.Popen(command, **kwargs)
        except OSError:
            pass

    def _open_ssh(self, host: str):
        if IS_WINDOWS:
            self._launch(["ssh", host],
                         creationflags=subprocess.CREATE_NEW_CONSOLE)
        elif IS_MAC:
            open_path(f"ssh://{host}")
        else:
            self._launch(["x-terminal-emulator", "-e", "ssh", host])

    @staticmethod
    def _toggle_pause(target: str):
        if target in paused_targets:
            paused_targets.discard(target)
            st = host_states.get(target)
            if st:
                st.fails = 0
            log_event(target, "проверка возобновлена")
        else:
            paused_targets.add(target)
            log_event(target, "проверка приостановлена")

    def _tip_enter(self, target: str):
        if self._tip_hide_job:
            self.root.after_cancel(self._tip_hide_job)
            self._tip_hide_job = None
        if self._tip_target == target:
            return  # Переход между виджетами одной строки
        self._tip_hide()
        self._tip_target = target
        self._tip_show_job = self.root.after(400, self._tip_show)

    def _tip_leave(self):
        if self._tip_hide_job:
            self.root.after_cancel(self._tip_hide_job)
        self._tip_hide_job = self.root.after(60, self._tip_hide)

    def _tip_hide(self):
        for job in (self._tip_show_job, self._tip_hide_job):
            if job:
                self.root.after_cancel(job)
        self._tip_show_job = self._tip_hide_job = None
        if self._tip_win:
            self._tip_win.destroy()
        self._tip_win = self._tip_label = self._tip_target = None

    def _tip_show(self):
        self._tip_show_job = None
        if self._tip_target not in self.rows or self.settings_open:
            return
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        label = tk.Label(
            win, text="", justify="left", bg=self.BTN_BG, fg=self.FG,
            font=("Segoe UI", 9), padx=8, pady=6,
        )
        label.pack()
        self._tip_win, self._tip_label = win, label
        self._tip_update()
        win.update_idletasks()
        # Рядом с курсором, но в пределах экрана
        vx, vy, vw, vh = screen_bounds(self.root)
        px, py = self.root.winfo_pointerxy()
        x = min(px + 16, vx + vw - win.winfo_reqwidth())
        y = min(py + 12, vy + vh - win.winfo_reqheight())
        win.geometry(f"+{x}+{y}")

    def _tip_update(self):
        if self._tip_label and self._tip_target:
            self._tip_label.configure(text=self._tip_text(self._tip_target))

    @staticmethod
    def _tip_text(target: str) -> str:
        st = host_states.get(target)
        host, port = split_target(target)
        lines = []
        if target in LABELS:
            lines.append(LABELS[target])
        addr = target
        if st and st.addr and st.addr != host:
            addr += f"  →  {st.addr}"
        lines.append(addr)
        if finder.mac(target):
            lines.append(f"MAC: {finder.mac(target)}")
        lines.append(f"Проверка: TCP-порт {port}" if port
                     else "Проверка: подключением (ping закрыт)" if ping_method["use"] == "tcp"
                     else "Проверка: ping (ICMP)")
        if st and st.online and st.source:
            lines.append(f"Через карту ПК: {st.source}")
        if finder.no_ping(target, st):
            lines.append("В сети есть, но на ping не отвечает")
        if target in paused_targets:
            lines.append("Проверка приостановлена")
        if st is None or st.online is None:
            lines.append("Статус: определяется…")
        else:
            word = "online" if st.online else "нет связи"
            since = datetime.fromtimestamp(st.since)
            fmt = "%H:%M:%S" if since.date() == datetime.now().date() \
                else "%d.%m %H:%M"
            lines.append(f"Статус: {word} с {since.strftime(fmt)} "
                         f"({fmt_duration(time.time() - st.since, True)})")
            if st.error and (not st.online or st.fails):
                lines.append(f"Последняя ошибка: {st.error}")
        hist = list(st.history) if st else []
        if hist:
            ok = [r for r in hist if r is not None]
            if ok:
                lines.append(
                    f"Отклик: сейчас {fmt_rtt(st.rtt)}, "
                    f"средний {fmt_rtt(sum(ok) / len(ok))}, "
                    f"макс. {fmt_rtt(max(ok))}"
                )
            lost = len(hist) - len(ok)
            lines.append(f"Потери: {100 * lost / len(hist):.0f}% "
                         f"({lost} из {len(hist)} проверок)")
        lines.append("Правый клик — действия")
        return "\n".join(lines)

    def _fit_window(self):
        """Подгоняет размер окна под содержимое (без пустого места)."""
        self.root.update_idletasks()
        # Панель настроек требует фиксированной ширины, список — по контенту
        min_w = PANEL_WIDTH + 20 if self.settings_open else 0
        width = max(self.root.winfo_reqwidth(), min_w)
        # Ряд категорий может не влезать в одну строку — переносим на строки
        if self.cat_bar.winfo_ismapped():
            chips = self.cat_bar.winfo_children()
            avail = width - 20
            rows, used = 1, 0
            for chip in chips:
                w = chip.winfo_reqwidth() + 4
                if used and used + w > avail:
                    rows, used = rows + 1, 0
                used += w
            chip_h = max(c.winfo_reqheight() for c in chips)
            self.cat_bar.configure(height=rows * (chip_h + 4))
            self.cat_bar.pack_propagate(False)
            self._wrap_chips(chips, avail)
            self.root.update_idletasks()
        if self.root.winfo_ismapped():
            x, y = self.root.winfo_x(), self.root.winfo_y()
        elif self._pos:
            x, y = self._pos  # Окно ещё не показано или свёрнуто в трей
        else:
            x, y = self.root.winfo_x(), self.root.winfo_y()
        self.root.geometry(f"{width}x{self.root.winfo_reqheight()}+{x}+{y}")

    def _wrap_chips(self, chips, avail):
        """Раскладывает кнопки категорий по строкам вручную (place)."""
        x, y, chip_h = 0, 0, 0
        for chip in chips:
            w, h = chip.winfo_reqwidth(), chip.winfo_reqheight()
            if x and x + w > avail:
                x, y = 0, y + chip_h + 4
            chip.place(x=x, y=y)
            x += w + 4
            chip_h = max(chip_h, h)

    def _drag_start(self, event):
        self._drag_offset = (event.x_root - self.root.winfo_x(),
                             event.y_root - self.root.winfo_y())

    def _drag_move(self, event):
        if self._drag_offset:
            dx, dy = self._drag_offset
            self._pos = (event.x_root - dx, event.y_root - dy)
            self.root.geometry(f"+{self._pos[0]}+{self._pos[1]}")

    def _drag_end(self, _event):
        if self._drag_offset:
            self._drag_offset = None
            self._save_window_pos()

    def toggle_lock(self, save: bool = True):
        """Замочек: закрепить окно поверх всех остальных окон."""
        self.locked = not self.locked
        self.root.attributes("-topmost", self.locked)
        self.lock_btn.configure(
            text="🔒" if self.locked else "🔓",
            bg=self.ACCENT if self.locked else self.BTN_BG,
            fg=self.BG if self.locked else self.FG,
        )
        if save:
            SETTINGS["locked"] = self.locked
            persist()

    def _entry(self, parent, value):
        entry = tk.Entry(
            parent, width=5, bg=self.BTN_BG, fg=self.FG,
            insertbackground=self.FG, relief="flat", bd=0,
            font=("Consolas", 10), justify="center",
        )
        entry.insert(0, str(value))
        return entry

    def _check(self, parent, text, variable):
        return tk.Checkbutton(
            parent, text=text, variable=variable, bg=self.BG, fg=self.FG,
            selectcolor=self.BTN_BG, activebackground=self.BG,
            activeforeground=self.FG, bd=0, highlightthickness=0,
            font=("Segoe UI", 9), cursor="hand2",
        )

    def open_settings(self):
        """Панель настроек внутри главного окна вместо списка адресов."""
        if self.settings_open:
            self.close_settings()  # Повторный клик по шестерёнке — закрыть
            return
        self.settings_open = True
        self._tip_hide()
        self._saved_alpha = self.alpha
        self._saved_delay = self.ping_delay
        self.rebuild_cat_bar()  # Скрыть ряд категорий на время настроек

        for widget in self.body.winfo_children():
            if isinstance(widget, tk.Frame):
                widget.pack_forget()

        panel = tk.Frame(self.body, bg=self.BG)
        panel.pack(fill="both")
        self.settings_panel = panel

        tk.Label(
            panel, text="Прозрачность", bg=self.BG, fg=self.FG,
            font=("Segoe UI", 10), anchor="w",
        ).pack(fill="x")

        # Круглый ползунок на Canvas (без сторонних библиотек)
        slider_canvas = tk.Canvas(
            panel, width=PANEL_WIDTH, height=28, bg=self.BG,
            highlightthickness=0,
        )
        slider_canvas.pack(pady=(2, 0))
        self._slider_canvas = slider_canvas
        self._slider_x0, self._slider_x1 = 10, PANEL_WIDTH - 10
        self._slider_y = 14
        r = 8
        slider_canvas.create_line(
            self._slider_x0, self._slider_y, self._slider_x1, self._slider_y,
            fill=self.BTN_BG, width=6, capstyle="round",
        )
        self._slider_fill = slider_canvas.create_line(
            self._slider_x0, self._slider_y, self._slider_x1, self._slider_y,
            fill=self.ACCENT, width=6, capstyle="round",
        )
        self._slider_knob = slider_canvas.create_oval(
            self._slider_x0 - r, self._slider_y - r,
            self._slider_x0 + r, self._slider_y + r,
            fill=self.ACCENT, outline=self.FG, width=1,
        )
        self._draw_slider_knob(self.alpha)
        slider_canvas.bind("<ButtonPress-1>", self._slider_drag)
        slider_canvas.bind("<B1-Motion>", self._slider_drag)

        # Ползунок задержки между проверками (в миллисекундах)
        tk.Label(
            panel, text="Задержка между проверками", bg=self.BG, fg=self.FG,
            font=("Segoe UI", 10), anchor="w",
        ).pack(fill="x")

        delay_slider_canvas = tk.Canvas(
            panel, width=PANEL_WIDTH, height=28, bg=self.BG,
            highlightthickness=0,
        )
        delay_slider_canvas.pack(pady=(4, 0))
        self._delay_slider_canvas = delay_slider_canvas
        self._delay_x0, self._delay_x1 = 10, PANEL_WIDTH - 10
        self._delay_y = 14
        delay_slider_canvas.create_line(
            self._delay_x0, self._delay_y, self._delay_x1, self._delay_y,
            fill=self.BTN_BG, width=6, capstyle="round",
        )
        self._delay_fill = delay_slider_canvas.create_line(
            self._delay_x0, self._delay_y, self._delay_x1, self._delay_y,
            fill=self.ACCENT, width=6, capstyle="round",
        )
        self._delay_knob = delay_slider_canvas.create_oval(
            self._delay_x0 - r, self._delay_y - r,
            self._delay_x0 + r, self._delay_y + r,
            fill=self.ACCENT, outline=self.FG, width=1,
        )

        # Отображение выбранной задержки
        self._delay_text = tk.Label(
            panel, text="", bg=self.BG, fg=self.FG,
            font=("Segoe UI", 9), anchor="w",
        )
        self._delay_text.pack(fill="x", pady=(2, 0))

        self._draw_delay_slider_knob(self.ping_delay)
        delay_slider_canvas.bind("<ButtonPress-1>", self._delay_slider_drag)
        delay_slider_canvas.bind("<B1-Motion>", self._delay_slider_drag)

        # Пороги и уведомления
        opts = tk.Frame(panel, bg=self.BG)
        opts.pack(fill="x", pady=(8, 0))
        tk.Label(opts, text="Медленно от, мс", bg=self.BG, fg=self.FG,
                 font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w")
        self._slow_entry = self._entry(opts, SETTINGS["slow_ms"])
        self._slow_entry.grid(row=0, column=1, sticky="w", padx=(6, 12))
        tk.Label(opts, text="Сбоев до offline", bg=self.BG, fg=self.FG,
                 font=("Segoe UI", 9)).grid(row=0, column=2, sticky="w")
        self._fails_entry = self._entry(opts, SETTINGS["fail_threshold"])
        self._fails_entry.grid(row=0, column=3, sticky="w", padx=(6, 0))
        self._notify_var = tk.BooleanVar(value=SETTINGS["notify"])
        self._sound_var = tk.BooleanVar(value=SETTINGS["sound"])
        self._check(opts, "Уведомления", self._notify_var).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self._check(opts, "Звук", self._sound_var).grid(
            row=1, column=2, columnspan=2, sticky="w", pady=(4, 0))
        tk.Label(opts, text="Кто бежит", bg=self.BG, fg=self.FG,
                 font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w", pady=(4, 0))
        self._runner_var = tk.StringVar(value=SETTINGS["runner"])
        choice = tk.Frame(opts, bg=self.BG)
        choice.grid(row=2, column=1, columnspan=3, sticky="w", pady=(4, 0))
        for kind, title in RUNNERS.items():
            tk.Radiobutton(
                choice, text=title, value=kind, variable=self._runner_var,
                bg=self.BG, fg=self.FG, selectcolor=self.BTN_BG,
                activebackground=self.BG, activeforeground=self.FG, bd=0,
                highlightthickness=0, font=("Segoe UI", 9), cursor="hand2",
            ).pack(side="left", padx=(2, 8))

        def short(card):               # Конец имени важен: «…сети 2» и «…сети 3»
            return card if len(card) <= 14 else f"{card[:7]}…{card[-6:]}"

        # Где искать устройства: {надпись: значение SETTINGS["find"]}
        self._find_choices = {"Выключено": FIND_OFF, "Все карты стенда": FIND_ALL}
        for card, addresses in find_cards().items():
            self._find_choices[f"{short(card)}: подсетей {len(addresses)}"] = card
        if SETTINGS["find"] not in self._find_choices.values():
            self._find_choices[f"{short(SETTINGS['find'])}: отключена"] = SETTINGS["find"]
        tk.Label(opts, text="Искать устройства", bg=self.BG, fg=self.FG,
                 font=("Segoe UI", 9)).grid(row=3, column=0, sticky="w", pady=(6, 0))
        self._find_var = tk.StringVar(value=next(
            title for title, value in self._find_choices.items() if value == SETTINGS["find"]))
        find = tk.OptionMenu(opts, self._find_var, *self._find_choices)
        find.configure(
            bg=self.BTN_BG, fg=self.FG, activebackground=self.BTN_BG,
            activeforeground=self.FG, relief="flat", bd=0, highlightthickness=0,
            font=("Segoe UI", 9), anchor="w", width=22, cursor="hand2",
        )
        find["menu"].configure(
            bg=self.BTN_BG, fg=self.FG, activebackground=self.ACCENT,
            activeforeground=self.BG, bd=0, font=("Segoe UI", 9),
        )
        find.grid(row=3, column=1, columnspan=3, sticky="w", padx=(6, 0), pady=(6, 0))

        tk.Label(
            panel, text='[Категория], ниже: адрес[:порт] "подпись"',
            bg=self.BG, fg=self.FG, font=("Segoe UI", 10), anchor="w",
        ).pack(fill="x", pady=(10, 0))
        tk.Label(
            panel, text="Адрес — IP или имя; с :портом проверяется TCP",
            bg=self.BG, fg=self.DIM, font=("Segoe UI", 9), anchor="w",
        ).pack(fill="x")

        text = tk.Text(
            panel, width=1, height=10, bg=self.BTN_BG, fg=self.FG,
            insertbackground=self.FG, relief="flat", bd=0, wrap="none",
            font=("Consolas", 11), padx=8, pady=6,
        )
        text.insert("1.0", self._settings_text())
        text.pack(fill="x", pady=(4, 0))

        error = tk.Label(
            panel, text=f"До {MAX_CATEGORIES} категорий, подпись до "
                        f"{MAX_LABEL_LEN} симв.",
            bg=self.BG, fg=self.DIM, font=("Segoe UI", 9), anchor="w",
        )
        error.pack(fill="x")

        btns = tk.Frame(panel, bg=self.BG)
        btns.pack(fill="x", pady=(4, 0))

        tk.Button(
            btns, text="Сохранить", bg=self.ACCENT, fg=self.BG,
            activebackground=self.ACCENT, activeforeground=self.BG,
            relief="flat", bd=0, padx=12, pady=4, cursor="hand2",
            font=("Segoe UI", 10, "bold"),
            command=lambda: self.apply_settings(text, error),
        ).pack(side="right")

        tk.Button(
            btns, text="Отмена", bg=self.BTN_BG, fg=self.FG,
            activebackground=self.BTN_BG, activeforeground=self.FG,
            relief="flat", bd=0, padx=12, pady=4, cursor="hand2",
            font=("Segoe UI", 10), command=self.close_settings,
        ).pack(side="right", padx=(0, 8))

        tk.Button(
            btns, text="Журнал", bg=self.BTN_BG, fg=self.FG,
            activebackground=self.BTN_BG, activeforeground=self.FG,
            relief="flat", bd=0, padx=12, pady=4, cursor="hand2",
            font=("Segoe UI", 10), command=lambda: open_path(ensure_log()),
        ).pack(side="left")

        self._fit_window()

    def _draw_delay_slider_knob(self, delay):
        """Рисует круглую ручку ползунка задержки и подпись (в мс)."""
        x0, x1, y = self._delay_x0, self._delay_x1, self._delay_y
        ratio = (delay - PING_DELAY_MIN) / (PING_DELAY_MAX - PING_DELAY_MIN)
        ratio = min(1.0, max(0.0, ratio))
        x = x0 + ratio * (x1 - x0)
        self._delay_slider_canvas.coords(self._delay_fill, x0, y, x, y)
        r = 8
        self._delay_slider_canvas.coords(self._delay_knob, x - r, y - r, x + r, y + r)
        self._delay_text.configure(text=f"{delay} мс")

    def _draw_slider_knob(self, alpha):
        """Рисует круглую ручку ползунка прозрачности (значение: 0.2–1.0)."""
        x0, x1, y = self._slider_x0, self._slider_x1, self._slider_y
        ratio = (alpha - 0.2) / (1.0 - 0.2)
        ratio = min(1.0, max(0.0, ratio))
        x = x0 + ratio * (x1 - x0)
        self._slider_canvas.coords(self._slider_fill, x0, y, x, y)
        r = 8
        self._slider_canvas.coords(self._slider_knob, x - r, y - r, x + r, y + r)

    def _slider_drag(self, event):
        """Клик/перетаскивание по круглому ползунку прозрачности."""
        x = min(self._slider_x1, max(self._slider_x0, event.x))
        ratio = (x - self._slider_x0) / (self._slider_x1 - self._slider_x0)
        self._on_alpha_change(int(20 + ratio * 80))
        self._draw_slider_knob(self.alpha)

    def _on_alpha_change(self, value):
        """Применяем прозрачность к главному окну (value: 20–100)."""
        self.alpha = int(value) / 100
        self.root.attributes("-alpha", self.alpha)

    def _delay_slider_drag(self, event):
        """Клик/перетаскивание по круглому ползунку задержки."""
        x = min(self._delay_x1, max(self._delay_x0, event.x))
        ratio = (x - self._delay_x0) / (self._delay_x1 - self._delay_x0)
        # Миллисекунды, округлённые до шага ползунка
        delay = clamp_delay(
            PING_DELAY_MIN + ratio * (PING_DELAY_MAX - PING_DELAY_MIN))
        self._on_delay_change(delay)
        self._draw_delay_slider_knob(delay)

    def _on_delay_change(self, value):
        """Применяем задержку: потоки читают её на следующей итерации."""
        self.ping_delay = int(value)
        ping_config["delay_ms"] = self.ping_delay

    def close_settings(self):
        """Закрывает панель настроек без сохранения (откат ползунков)."""
        if not self.settings_open:
            return
        self.settings_open = False
        self._on_alpha_change(round(self._saved_alpha * 100))
        self._on_delay_change(self._saved_delay)
        self.rebuild_cat_bar()
        self.rebuild_rows()

    @staticmethod
    def _settings_text():
        """Сериализует категории в текст с секциями [Категория]."""
        lines = []
        for name, cat_ips in CATEGORIES.items():
            lines.append(f"[{name}]")
            for ip in sorted(cat_ips, key=target_key):
                lines.append(f'{ip} "{LABELS[ip]}"' if ip in LABELS else ip)
            lines.append("")
        return "\n".join(lines).rstrip()

    def apply_settings(self, text_widget, error_label):
        """Проверяет форму и разбирает секции [Категория] со строками
        вида: адрес или адрес "подпись"."""
        def fail(message):
            error_label.configure(text=message, fg=self.RED)

        slow = _int_in(self._slow_entry.get().strip(), 1, 10000, None)
        if slow is None:
            fail("«Медленно от»: число 1–10000 мс")
            return
        fails = _int_in(self._fails_entry.get().strip(), 1, 20, None)
        if fails is None:
            fail("«Сбоев до offline»: число 1–20")
            return

        raw = text_widget.get("1.0", "end").strip().splitlines()
        cats: dict[str, list] = {}
        labels: dict[str, str] = {}
        current = None
        for line in raw:
            line = line.strip()
            if not line:
                continue
            if line.startswith("["):
                name = line.strip("[]").strip()
                if not name or not line.endswith("]"):
                    fail("Некорректное имя категории")
                    return
                if name == FOUND_CATEGORY:
                    fail(f"Имя «{FOUND_CATEGORY}» занято поиском")
                    return
                if name in cats:
                    fail(f"Категория повторяется: {name[:16]}")
                    return
                if len(cats) >= MAX_CATEGORIES:
                    fail(f"Не больше {MAX_CATEGORIES} категорий")
                    return
                cats[name] = []
                current = name
                continue
            parts = line.split(maxsplit=1)
            try:
                ip = parse_target(parts[0])
            except ValueError:
                fail(f"Некорректный адрес: {parts[0][:20]}")
                return
            if current is None:
                current = ALL_CATEGORY  # Адреса без секции попадают во «Все»
                cats.setdefault(current, [])
            if ip not in cats[current]:
                cats[current].append(ip)
            if len(parts) > 1:
                label = parts[1].strip().strip('"').strip()
                if len(label) > MAX_LABEL_LEN:
                    fail(f"Подпись длиннее {MAX_LABEL_LEN} симв.: {ip}")
                    return
                if label:
                    labels.setdefault(ip, label)
        if not cats:
            fail("Список адресов пуст")
            return
        if ALL_CATEGORY not in cats:
            cats = {ALL_CATEGORY: [], **cats}
        # «Все» — объединение всех адресов (плюс явно указанные во «Все»)
        all_ips = set(cats[ALL_CATEGORY])
        for cat_ips in cats.values():
            all_ips.update(cat_ips)
        ips = sorted(all_ips, key=target_key)
        cats[ALL_CATEGORY] = ips
        for name in cats:
            cats[name] = sorted(set(cats[name]), key=target_key)

        # SETTINGS хранит ссылки на эти коллекции, поэтому меняем их на месте.
        SORTED_IPS[:] = ips
        LABELS.clear()
        LABELS.update({ip: t for ip, t in labels.items() if ip in all_ips})
        CATEGORIES.clear()
        CATEGORIES.update(cats)
        paused_targets.intersection_update(all_ips | set(finder.found))
        ping_config["slow_ms"] = slow
        ping_config["fail_threshold"] = fails
        self._saved_alpha = self.alpha
        self._saved_delay = self.ping_delay
        find = self._find_choices[self._find_var.get()]
        if find and find != SETTINGS["find"]:
            self.active_cat = SETTINGS["active_cat"] = FOUND_CATEGORY  # Сразу показать, что нашлось
        SETTINGS.update({
            "alpha": self.alpha,
            "delay": self.ping_delay,
            "slow_ms": slow,
            "fail_threshold": fails,
            "runner": self._runner_var.get(),
            "find": find,
            "notify": self._notify_var.get(),
            "sound": self._sound_var.get(),
        })
        persist()

        # Пересоздаём строки и запускаем потоки для новых адресов.
        # Потоки удалённых адресов завершатся сами (их нет в active_ips).
        self.settings_open = False  # rebuild_rows уберёт и панель настроек
        finder.set(find)
        self._found_version = finder.version
        self.rebuild_cat_bar()
        self.rebuild_rows()
        self._watch()

    def _handle_events(self):
        """Смены статуса из потоков: журнал + одно общее уведомление."""
        downs, ups = [], []
        while True:
            try:
                kind, target, duration = events.get_nowait()
            except queue.Empty:
                break
            name = LABELS.get(target, target)
            if kind == "down":
                log_event(target, "нет связи",
                          f"до этого online {fmt_duration(duration, True)}")
                if target in SORTED_IPS:  # Найденные на карте — только в журнал
                    downs.append(name)
            else:
                log_event(target, "связь восстановлена",
                          f"не было связи {fmt_duration(duration, True)}")
                if target in SORTED_IPS:
                    ups.append(f"{name} (не было {fmt_duration(duration)})")
        if not (downs or ups) or not SETTINGS["notify"]:
            return
        parts = []
        if downs:
            parts.append("Нет связи: " + ", ".join(downs))
        if ups:
            parts.append("Восстановлено: " + ", ".join(ups))
        title = (f"Нет связи: {downs[0]}" if len(downs) == 1
                 else f"Нет связи: {len(downs)} адр." if downs
                 else "Связь восстановлена")
        self._notify(title, "\n".join(parts), warn=bool(downs))

    def _notify(self, title: str, text: str, warn: bool):
        if SETTINGS["sound"]:
            if IS_WINDOWS:
                winsound.MessageBeep(winsound.MB_ICONHAND if warn
                                     else winsound.MB_OK)
            else:
                self.root.bell()
        if self.tray:
            self.tray.balloon(title, text, warn)
        else:
            # Без трея — подсветить счётчик на несколько секунд
            self.summary.configure(fg=self.RED if warn else self.GREEN)
            self.root.after(4000, lambda: self.summary.configure(fg=self.DIM))

    def _handle_tray_commands(self) -> bool:
        """Команды из меню трея. True — приложение закрывается."""
        if not self.tray:
            return False
        while True:
            try:
                cmd = self.tray.commands.get_nowait()
            except queue.Empty:
                return False
            if cmd == "toggle":
                self.toggle_visible()
            elif cmd == "log":
                open_path(ensure_log())
            elif cmd == "quit":
                self.quit()
                return True

    def _update_tray(self):
        if not self.tray:
            return
        down, warn, total, up = [], False, 0, 0
        for target in SORTED_IPS:
            if target in paused_targets:
                continue
            total += 1
            st = host_states.get(target)
            if st is None or st.online is None:
                continue
            if st.online:
                up += 1
                if st.fails or (st.rtt is not None
                                and st.rtt > ping_config["slow_ms"]):
                    warn = True
            else:
                down.append(LABELS.get(target, target))
        tip = f"MassPing: {up}/{total} online"
        if down:
            color = "red"
            tip += "\nНет связи: " + ", ".join(down)
        elif warn:
            color = "yellow"
        else:
            color = "green" if up else "grey"
        self.tray.update(color, tip[:127])

    def refresh(self):
        self._handle_events()
        if self._handle_tray_commands():
            return  # Окно уже закрыто
        if self.link and self.link.parent_gone():
            self.quit()  # Флешер закрыт — закрываемся и мы
            return
        if self.link and self.link.show_requested():
            self.bring_up()
        self._update_found()
        spinner = MassPingApp.SPINNER_FRAMES[self.frame_idx % len(MassPingApp.SPINNER_FRAMES)]
        now = time.time()
        online = total = 0
        for ip, row in self.rows.items():
            st = host_states.get(ip)
            paused = ip in paused_targets
            if not paused:
                total += 1
                if st and st.online:
                    online += 1
            dot_color, text, fg = self._row_view(st, paused, spinner, now)
            if not paused and finder.no_ping(ip, st):
                dot_color, text, fg = self.YELLOW, "без ping", self.YELLOW
            row["canvas"].itemconfig(row["dot"], fill=dot_color)
            row["status"].configure(text=text, fg=fg)

        self.summary.configure(text=f"{online}/{total}")
        self._update_tray()
        self._tip_update()
        self.frame_idx += 1
        self.root.after(150, self.refresh)  # Скорость вращения спиннера


class InstanceLink:
    """Одна копия программы: второй запуск показывает уже открытое окно.

    parent — номер процесса УТИ Флешера: закрыли его — закрывается и MassPing
    (иначе он держал бы файлы флешера и мешал обновлению).
    """

    EVENT = "Local\\MassPing.show"
    ALREADY_EXISTS = 183
    SYNCHRONIZE = 0x00100000

    def __init__(self, parent: int = 0, name: str = EVENT):
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateEventW.restype = k.OpenProcess.restype = ctypes.c_void_p
        k.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
        k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k.SetEvent.argtypes = [ctypes.c_void_p]
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self._k = k
        ctypes.set_last_error(0)
        self._event = k.CreateEventW(None, 0, 0, name)
        self.second = ctypes.get_last_error() == self.ALREADY_EXISTS
        self._parent = k.OpenProcess(self.SYNCHRONIZE, 0, parent) if parent else None

    def ask_show(self):
        self._k.SetEvent(self._event)

    def show_requested(self) -> bool:
        return bool(self._event) and self._k.WaitForSingleObject(self._event, 0) == 0

    def parent_gone(self) -> bool:
        return bool(self._parent) and self._k.WaitForSingleObject(self._parent, 0) == 0


def self_check(path: str):
    """Каждый адрес из списка каждым способом — в файл. Окно не открывается, только чтение."""
    lines = [f"MassPing {APP_VERSION}, exe: {getattr(sys, 'frozen', False)}, папка: {SETTINGS_DIR}, "
             f"запись: {_writable(SETTINGS_DIR)}"]
    for target in SORTED_IPS:
        host, port = split_target(target)
        try:
            addr = resolve(host)
            for source in routes(addr)[0]:
                def attempt(fn, *args):
                    try:
                        return fn(*args)
                    except Exception as e:  # noqa: BLE001 — в отчёт
                        return type(e).__name__
                lines.append(f"{target} через {source}: api={attempt(icmp_ping, addr, source)} "
                             f"ping.exe={attempt(ping_exe, addr, source)} "
                             f"tcp={attempt(tcp_alive, addr, source)}")
            lines.append(f"{target}: итог {probe(target, HostState())}, способ {ping_method['use']}")
        except Exception as e:  # noqa: BLE001 — в отчёт
            lines.append(f"{target}: {type(e).__name__}: {e}")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(parent: int = 0):
    link = InstanceLink(parent) if IS_WINDOWS else None
    if link and link.second:
        link.ask_show()
        return
    root = tk.Tk()
    MassPingApp(root, link)
    root.mainloop()


if __name__ == "__main__":
    main()
