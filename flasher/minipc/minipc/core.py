"""Прошивка мини-ПК (Orange Pi): SSH → установщик nand-sata-install (терминал pyte) → проверка загрузки с eMMC.
Логика перенесена из flasher2.1 (Flet); дальше дорабатывается здесь (старый src/main.py удалён 05.12.2026).
Интерфейс — minipc/gui.py (PySide6)."""
import hashlib
import json
import os
import queue
import re
import shlex
import socket
import subprocess
import sys
import threading
import time

import paramiko
import pyte

try:                                  # связь через карту стенда, мимо VPN (uti/net.py)
    from uti.net import create_connection, holding
except ImportError:                   # раздел запущен отдельно от УТИ Флешера — путь выбирает Windows
    from contextlib import nullcontext
    create_connection, holding = socket.create_connection, lambda ip=None: nullcontext()

try:
    import winsound
except ImportError:
    winsound = None

# ----------------------------------------------------------------------------
# Конфигурация
# ----------------------------------------------------------------------------
HOST = os.environ.get("FLASHER_HOST", "192.0.2.10")
USER = os.environ.get("FLASHER_USER", "orangepi")
PASSWORD = ""        # в коде не хранится: FLASHER_PASSWORD или secret.json (DPAPI), см. load_password()
SSH_PORT = 22

FIRST_DEVICE_TIMEOUT = 10 * 60
SHUTDOWN_TIMEOUT = 180
REBOOT_TIMEOUT = 20 * 60
INSTALL_TIMEOUT = 45 * 60
NO_START_TIMEOUT = 180
SSH_ATTEMPTS = 20
SSH_RETRY_DELAY = 4
SSH_AUTH_FAILS = 8
SETTLE_DELAY = 8
INSTALL_RETRIES = 3
MAX_BOOT_RETRIES = 3
TERM_W, TERM_H = 110, 35
LOG_UI_MAX = 800
COMPACT_BREAKPOINT = 1100
IP_POLL_INTERVAL = 2.5
IP_POLL_MAX = 30.0
UI_TICK = 0.033

CONTINUE_AFTER_ERROR = True

def _data_dir():
    """Первая папка, куда реально пишется: неподписанному exe антивирус закрывает часть папок (2026-11-20)."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    exe_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else None
    for d in filter(None, (os.environ.get("MINIPC_FLASHER_HOME"), os.path.join(base, "MiniPCFlasher"),
                           os.path.join(os.path.expanduser("~"), "Documents", "MiniPCFlasher"),
                           os.path.join(exe_dir, "data", "minipc") if exe_dir else None,
                           os.path.join(os.environ.get("TEMP", base), "MiniPCFlasher"))):
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, ".w%d" % os.getpid())
            open(probe, "w").close()
            os.remove(probe)
            return d
        except OSError:
            continue
    return os.environ.get("TEMP", ".")


def _secret_path():
    return os.path.join(_data_dir(), "secret.json")


def load_password():
    """Пароль мини-ПК: переменная окружения FLASHER_PASSWORD, иначе secret.json станции (DPAPI). Нет — ""."""
    env = os.environ.get("FLASHER_PASSWORD")
    if env:
        return env
    from . import secrets
    try:
        with open(_secret_path(), encoding="utf-8") as f:
            return secrets.unprotect(json.load(f).get("password", ""))[0]
    except (OSError, ValueError, AttributeError):
        return ""


def save_password(pwd):
    """Запомнить пароль на этой станции (зашифрован DPAPI под текущего пользователя Windows)."""
    from . import secrets
    path = _secret_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"password": secrets.protect(pwd)}, f)
    os.replace(tmp, path)


def _known_hosts_path():
    return os.path.join(_data_dir(), "known_hosts_uti.json")


def _check_host_key(hostname, key):
    """Доверие при первом подключении (TOFU): отпечаток запоминается, дальше должен совпадать."""
    fp = hashlib.sha256(key.asbytes()).hexdigest()
    path = _known_hosts_path()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    saved = data.get(hostname)
    if saved is None:
        data[hostname] = fp
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        except OSError as e:
            raise paramiko.SSHException(f"не удалось сохранить отпечаток ключа сервера: {e}") from None
    elif saved != fp:
        raise paramiko.SSHException(f"ключ сервера изменился, возможна подмена ({hostname})")


class _TofuPolicy(paramiko.MissingHostKeyPolicy):
    def missing_host_key(self, client, hostname, key):
        _check_host_key(hostname, key)


BASE_DIR = _data_dir()
ERROR_LOG = os.path.join(BASE_DIR, "flasher_errors.log")
FLASH_LOG = os.path.join(BASE_DIR, "flasher_log.txt")

MENU_ITEM = r"Boot from eMMC"
FS_ITEM = r"\bext4\b"
FS_DETECT = r"(?s)(?=.*\bext4\b)(?=.*(btrfs|f2fs|xfs|file ?system))"
BUTTONS = r"<\s*(Yes|No|OK|Cancel|Exit|Back|Select|Power off|Reboot)\s*>"
START_PATTERNS = r"Formatting|Copying|rsync|Creating|Writing|Updating"
DONE_PATTERNS = (r"All done|Installation finished|Power off|Reboot"
                 r"|installation (is )?(complete|finished)")

RE_MENU = re.compile(MENU_ITEM, re.I)
RE_FS = re.compile(FS_DETECT, re.I)
RE_BUTTONS = re.compile(BUTTONS, re.I)
RE_START = re.compile(START_PATTERNS)
RE_DONE = re.compile(DONE_PATTERNS, re.I)
RE_YES = re.compile(r"<\s*Yes\s*>", re.I)
RE_OK = re.compile(r"<\s*OK\s*>", re.I)
RE_PCT_BRACKET = re.compile(r"\[\s*(\d{1,3})\s*%\s*\]")
RE_PCT_ANY = re.compile(r"(?<!\d)(\d{1,3})\s*%")
RE_PCT_STRIP = re.compile(r"\[?\s*\d{1,3}\s*%\s*\]?")
RE_TAG_JUNK = re.compile(r"[\(\)\[\]\*\.]+|\(.\)|\[.\]")
RE_ANY_BUTTON = re.compile(r"<[^>]+>")
RE_MARKER = re.compile(r"^\s*[>▶►*→•]")
RE_HOTKEY_CHARS = re.compile(r"[xlkmjtu]")

VERIFY_CMD = (
    'src=$(findmnt -n -o SOURCE /); '
    'real=$(readlink -f "$src" 2>/dev/null); '
    '[ -z "$real" ] && real="$src"; '
    'dev=$(basename "$real"); '
    'base=${dev%p[0-9]*}; '
    'type=$(cat /sys/block/$base/device/type 2>/dev/null); '
    'if [ -z "$type" ]; then '
    '  rem=$(cat /sys/block/$base/removable 2>/dev/null); '
    '  case "$base" in '
    '    mmcblk*) if [ "$rem" = "1" ]; then type="SD"; else type="MMC"; fi ;; '
    '    nvme*)   type="NVME" ;; '
    '    sd*)     if [ "$rem" = "1" ]; then type="USB"; else type="OTHER"; fi ;; '
    '  esac; '
    'fi; '
    'echo "$src|$base|$type"'
)

CLEANUP_SCRIPT = " ".join([
    # /var/log на Orange Pi/Armbian — маленький RAM-диск (ramlog/zram ~50 МБ).
    # nand-sata-install пишет туда свой лог, и если он забит — "No space left on device".
    # Поэтому чистим без условия -mtime: свежие ротации тоже удаляем, живые логи обнуляем.
    r'find /var/log /var/log.hdd -type f \( -name "*.gz" -o -name "*.[0-9]" -o -name "*.old" \) -delete 2>/dev/null;',
    r'find /var/log -type f \( -name "*.log" -o -name syslog -o -name messages -o -name debug \) -exec truncate -s 0 {} + 2>/dev/null;',
    r"rm -f /var/log/nand-sata-install.log 2>/dev/null;",
    # Если /var/log — tmpfs, расширяем его на время установки (для zram не сработает, это не страшно).
    r'if [ "$(findmnt -n -o FSTYPE /var/log 2>/dev/null)" = "tmpfs" ]; then mount -o remount,size=128M /var/log 2>/dev/null; fi;',
    r"journalctl --rotate 2>/dev/null;",
    r"journalctl --vacuum-size=8M 2>/dev/null;",
    r"apt-get clean 2>/dev/null;",
    
    r"rm -rf /root/.cache/pip /home/*/.cache/pip 2>/dev/null;",
    r"rm -f /home/*/dmesg_bm_core1.txt 2>/dev/null;",
    r"rm -f /home/*/source.zip 2>/dev/null;",
    
    
    r"rm -rf /var/lib/systemd/coredump/* /var/crash/* 2>/dev/null;",
    r"if ! mount 2>/dev/null | grep -q nand-sata-install; then",
    r"  umount /mnt/nand-sata-install.* 2>/dev/null;",
    r"  rm -rf /mnt/nand-sata-install.* /mnt/nand-sata-install 2>/dev/null;",
    r"fi;",
    r"sync;",
    "df -Pm / /var/log /tmp 2>/dev/null | awk 'NR>1{print \"FREE\", $6, $4}'",
])

# Минимум свободного места (МБ) на SD перед запуском установщика.
MIN_FREE_MB = {"/": 64, "/var/log": 8, "/tmp": 16}
RE_NOSPACE = b"No space left on device"

STEPS = [
    ("Подключение по SSH", "WIFI"),
    ("Проверяю источник прошивки", "SD_CARD"),
    ("Записываю на eMMC", "MEMORY"),
    ("Отключите miniPC", "POWER_SETTINGS_NEW"),
    ("Загружаюсь с eMMC", "VERIFIED"),
    ("Готово", "CHECK_CIRCLE"),
]
S_CONNECT, S_SRC, S_WRITE, S_OFF, S_BOOT, S_DONE = range(len(STEPS))

try:
    from uti.theme import C as _T               # цвета — общая тема программы (uti/theme.py)
except ImportError:                             # раздел запущен отдельно: подключаем uti из соседней папки
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "uti_flasher"))
    from uti.theme import C as _T
from . import busy_hook, identity
BG = _T["bg"]
SURFACE = _T["card"]
SURFACE_2 = _T["card2"]
BORDER = _T["border"]
TEXT = _T["text"]
TEXT_DIM = _T["info"]
MUTED = _T["muted"]
ACCENT = _T["cyan"]
ACCENT_2 = _T["violet"]
OK = _T["green"]
WARN = _T["amber"]
ERR = _T["red"]
LOG_BG = _T["log_bg"]

KIND_COLOR = {"idle": MUTED, "wait": WARN, "busy": ACCENT, "ok": OK, "err": ERR}

LOG_STYLE = {
    "normal": (MUTED, False, "·"),
    "info": (TEXT_DIM, False, "›"),
    "warn": (WARN, False, "▲"),
    "error": (ERR, True, "✖"),
    "highlight": (ACCENT, True, "◆"),
    "select": (OK, True, "▶"),
    "timer": (ACCENT, True, "⏱"),
    "section": (ACCENT_2, True, "──"),
}

SRC_VIEW = {
    "idle":     ("SD_CARD",      MUTED,  "ОЖИДАНИЕ", "Определяется при подключении", "idle"),
    "checking": ("SEARCH",       ACCENT, "ПРОВЕРКА", "Определяю носитель...",        "busy"),
    "sd":       ("CHECK_CIRCLE", OK,     "ДА ✓",     "Активна",                      "good"),
    "mmc":      ("SD_CARD",      ERR,    "НЕТ",      "Не активна",                   "bad"),
    "unknown":  ("HELP",         WARN,   "???",      "Неизвестный носитель",         "warn"),
}
BOOT_VIEW = {
    "idle":     ("STORAGE",      MUTED,  "ОЖИДАНИЕ", "Проверяется после записи",        "idle"),
    "waiting":  ("SD_CARD",      WARN,   "ЖДУ",      "Извлеките SD и включите питание", "warn"),
    "checking": ("SEARCH",       ACCENT, "ПРОВЕРКА", "Определяю носитель...",           "busy"),
    "emmc":     ("CHECK_CIRCLE", OK,     "ДА ✓",     "Активна",                         "good"),
    "sd":       ("STORAGE",      ERR,    "НЕТ",      "Не активна",                      "bad"),
    "unknown":  ("ERROR",        ERR,    "ОШИБКА",   "Не удалось определить",           "warn"),
}

def fmt_hms(seconds):
    s = max(0, int(round(seconds)))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"

def strip_borders(line):
    s = re.sub(r"[│┃┆║|─━┌┐└┘╔╗╚╝▒■▮]", " ", line)
    s = re.sub(r"q{2,}", " ", s)
    s = re.sub(r"^\s*[xlkmjtu](?=\s|$)", " ", s)
    s = re.sub(r"(?<=\s)[xlkmjtu]\s*$", "", s)
    return s.strip()

def first_tag(line):
    tokens = [t for t in strip_borders(line).split() if not RE_TAG_JUNK.fullmatch(t)]
    return tokens[0] if tokens else None

def rotate_if_big(path, limit=5_000_000):
    try:
        if os.path.exists(path) and os.path.getsize(path) > limit:
            os.replace(path, path + ".old")
    except OSError:
        pass


class Aborted(Exception):
    pass

class PreviousBoard(Exception):
    """В партии обнаружена уже обработанная плата."""


class FlashError(Exception):
    def __init__(self, msg="", count=True, retry=True):
        super().__init__(msg)
        self.count = count
        self.retry = retry

class FileLog:
    def __init__(self, path):
        rotate_if_big(path)
        self.lock = threading.Lock()
        try:
            self.f = open(path, "a", encoding="utf-8")
        except OSError:
            self.f = None

    def write(self, line):
        with self.lock:
            if not self.f:
                return
            try:
                self.f.write(line + "\n")
                self.f.flush()
            except OSError:
                pass

class Terminal:
    def __init__(self, client, abort_cb, log_cb=None):
        self.abort_cb = abort_cb
        self.log_cb = log_cb
        self.chan = client.invoke_shell(term="xterm", width=TERM_W, height=TERM_H)
        self.screen = pyte.Screen(TERM_W, TERM_H)
        self.stream = pyte.ByteStream(self.screen)
        self.closed = False
        self._text = ""
        self._dirty = True
        self._last_feed_err = 0.0
        self.nospace = False
        self._tail = b""

    def _log(self, text, tag="info"):
        if self.log_cb:
            self.log_cb(text, tag)

    def close(self):
        try:
            self.chan.close()
        except Exception:
            pass

    def pump(self):
        got = False
        try:
            while self.chan.recv_ready():
                try:
                    data = self.chan.recv(65536)
                except (socket.timeout, EOFError, OSError, paramiko.SSHException):
                    self.closed = True
                    break
                if not data:
                    self.closed = True
                    break
                # Ловим ошибку по сырому потоку: dialog может перерисовать экран
                # раньше, чем мы успеем увидеть строку в pyte.
                chunk = self._tail + data
                if RE_NOSPACE in chunk:
                    self.nospace = True
                self._tail = chunk[-len(RE_NOSPACE):]
                try:
                    self.stream.feed(data)
                except Exception as e:
                    now = time.time()
                    if now - self._last_feed_err > 10:
                        self._last_feed_err = now
                        try:
                            with open(ERROR_LOG, "a", encoding="utf-8") as f:
                                f.write(f"{time.ctime()} pump.feed: {type(e).__name__}\n")
                        except OSError:
                            pass
                got = True
        except Exception:
            self.closed = True
            return got

        if got:
            self._dirty = True

        try:
            if (self.chan.closed or self.chan.eof_received) and not self.chan.recv_ready():
                self.closed = True
        except Exception:
            self.closed = True
        return got

    def text(self):
        if self._dirty:
            self._text = "\n".join(line.rstrip() for line in self.screen.display)
            self._dirty = False
        return self._text

    def wait_quiet(self, quiet=1.0, maxwait=15):
        end = time.time() + maxwait
        last = time.time()
        while time.time() < end:
            self.abort_cb()
            if self.pump():
                last = time.time()
            elif time.time() - last >= quiet:
                return
            time.sleep(0.1)

    def wait_for(self, pattern, timeout):
        rx = re.compile(pattern, re.I)
        end = time.time() + timeout
        while time.time() < end:
            self.abort_cb()
            self.pump()
            txt = self.text()
            if rx.search(txt):
                return txt
            if self.closed:
                raise FlashError("SSH-канал закрылся.\n--- экран ---\n" + txt)
            time.sleep(0.15)
        raise FlashError(f"Не дождался на экране: {pattern!r}\n--- экран ---\n{self.text()}")

    def send(self, s):
        self.chan.send(s)

    def find_row(self, item_pattern):
        rx = re.compile(item_pattern, re.I)
        for y, line in enumerate(self.screen.display):
            if rx.search(line):
                tag = first_tag(line)
                x = None
                if tag:
                    m = re.search(r"(?<!\w)" + re.escape(tag) + r"(?!\w)", line)
                    x = m.start() if m else None
                return tag, line.rstrip(), y, x
        return None, None, None, None

    def _same_hotkey_rows(self, letter, x):
        n = 0
        for line in self.screen.display:
            tag = first_tag(line)
            if tag and tag[0].lower() == letter.lower() and line.find(tag) == x:
                n += 1
        return n

    def _dominant_attr(self, y):
        if not (0 <= y < TERM_H):
            return None
        try:
            line = self.screen.buffer[y]
        except Exception:
            return None
        counts = {}
        for x in range(TERM_W):
            try:
                c = line[x]
                key = (c.bg, c.fg, c.reverse, c.bold, c.underscore)
            except Exception:
                continue
            counts[key] = counts.get(key, 0) + 1
        if not counts:
            return None
        return max(counts.items(), key=lambda kv: kv[1])[0]

    def _highlighted(self, y):
        if not (0 <= y < TERM_H):
            return False
        line = self.screen.display[y]
        if RE_ANY_BUTTON.search(line):
            return False
        if RE_MARKER.match(line):
            return True
        me = self._dominant_attr(y)
        if me is None:
            return False
        for yy in (y - 1, y + 1):
            other = self._dominant_attr(yy)
            if other is not None and other == me:
                return False
        return True

    def _find_highlighted_row(self):
        for y in range(TERM_H):
            if not self._highlighted(y):
                continue
            line = self.screen.display[y]
            tag = first_tag(line)
            if not tag:
                continue
            rest = strip_borders(line)[len(tag):].strip()
            if len(re.findall(r"\w", rest)) >= 3:
                return y
        return None

    def _navigate_arrows(self, from_y, to_y):
        if from_y == to_y:
            return
        if to_y > from_y:
            key, steps = "\x1b[B", to_y - from_y
        else:
            key, steps = "\x1b[A", from_y - to_y
        for _ in range(steps):
            self.send(key)
            time.sleep(0.1)
            self.pump()
        self.wait_quiet(0.3, 3)

    def select_menu(self, item_pattern):
        self.wait_for(item_pattern, timeout=15)
        self.wait_quiet(0.4, 5)
        tag, row, y, x = self.find_row(item_pattern)
        self._log(f"Выбрано: {Engine.clean_row(row) or '(пункт не найден)'}", "select")
        time.sleep(0.4)
        self.pump()

        if tag and y is not None:
            if self._highlighted(y):
                pass
            else:
                cur_y = self._find_highlighted_row()
                if cur_y is not None and cur_y != y:
                    self._navigate_arrows(cur_y, y)
                else:
                    letter = tag[0]
                    same = self._same_hotkey_rows(letter, x) if x is not None else 0
                    if same <= 1:
                        self.send(letter)
                        time.sleep(0.4)
                        self.pump()
                    else:
                        self._log(
                            f"'{tag}' — хоткей неуникален ({same} шт.), "
                            f"автовыбор по букве пропущен; "
                            f"Enter подтвердит текущий пункт.",
                            "info",
                        )
        self.send("\r")
        time.sleep(0.2)
        return tag, row

    def percent(self):
        text = self.text()
        for rx in (RE_PCT_BRACKET, RE_PCT_ANY):
            last = None
            for m in rx.finditer(text):
                v = int(m.group(1))
                if 0 < v <= 100:
                    last = v
            if last is not None:
                return last
        return None

def ssh_greeting(sock, timeout):
    """TCP может принять VPN. Дождаться строки версии именно SSH-сервера."""
    deadline = time.monotonic() + timeout
    data = bytearray()
    while len(data) < 255:
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        sock.settimeout(left)
        chunk = sock.recv(255 - len(data))
        if not chunk:
            return False
        data.extend(chunk)
        if b"\n" in data:
            return bool(re.fullmatch(rb"SSH-2\.0-[!-~]+(?: [ -~]*)?\r?", data.split(b"\n", 1)[0]))
    return False


class Engine:
    """Логика прошивки мини-ПК (из flasher2.1, без изменений). Состояние читает интерфейс по таймеру:
    _status, steps, src_check, boot_check, target_percent, ip_online, critical, счётчики, время, _log_q."""

    def __init__(self, lan_options=None):
        self.last_serial = ""
        self.lan_options = lan_options
        self.lan_source = None
        self.previous_cid = ""
        self.board_result = ""
        self.confirm_reflash = None
        self.on_verified = None
        self.flash_reference = ""
        rotate_if_big(ERROR_LOG)
        self.flog = FileLog(FLASH_LOG)
        self._init_state()
        threading.Thread(target=self._check_ip_status, daemon=True).start()

    def shutdown(self):
        self._shutdown = True
        self.stop_event.set()
        with self.flog.lock:
            if self.flog.f:
                self.flog.f.close()
                self.flog.f = None

    def _init_state(self):
        self.stop_event = threading.Event()
        self.worker = None
        self.critical = False
        self.done_count = 0
        self.error_count = 0
        self.install_started = False
        self.install_nospace = False
        self.write_secs = None
        self.target_percent = 0.0
        self.display_percent = 0.0
        self._sound_lock = threading.Lock()
        self._shutdown = False
        self._ip_poll_paused = False
        self.ip_online = None
        self._is_compact = False
        self.last_error = ""                      # причина последней ошибки — для окна (красным под этапом)

        self._status = ("Готов к работе", "idle")
        self.steps = ["pending"] * len(STEPS)
        self.src_check = ("idle", "")
        self.boot_check = ("idle", "")
        self._log_q = queue.SimpleQueue()
        self._filter_events = False
        self._refilter = False
        self._view = {}

        self.session_start = None
        self.session_accum = 0.0
        self.dev_start = None
        self.last_dev_sec = 0.0
        self.device_times = []
        self.total_time = 0.0

    @property
    def running(self):
        return self.worker is not None and self.worker.is_alive()

    def set_status(self, text, kind="wait"):
        self._status = (text, kind)

    def set_step(self, idx, state):
        if state == "active" and idx in (S_SRC, S_WRITE):
            self.section(STEPS[idx][0])
        steps = list(self.steps)
        steps[idx] = state
        self.steps = steps

    def reset_steps(self):
        self.steps = ["pending"] * len(STEPS)
        self.src_check = ("idle", "")
        self.boot_check = ("idle", "")

    def fail_active_step(self):
        self.steps = ["error" if s == "active" else s for s in self.steps]

    def set_src_check(self, state, detail=""):
        self.src_check = (state, detail)

    def set_boot_check(self, state, detail=""):
        self.boot_check = (state, detail)

    def set_progress(self, value):
        self.target_percent = float(value)

    def reset_progress(self):
        self.target_percent = 0.0
        self.display_percent = 0.0

    def log(self, text, tag="normal"):
        if self._shutdown or not str(text).strip():
            return
        if PASSWORD:
            text = str(text).replace(PASSWORD, "[скрыто]")
        ts = time.strftime("%H:%M:%S")
        self._log_q.put((ts, str(text), tag))
        self.flog.write(f"{ts} [{tag}] {text}")

    def section(self, title):
        self.log(title, "section")


    def _play_tones(self, tones):
        def run():
            if not self._sound_lock.acquire(blocking=False):
                return
            try:
                if winsound:
                    for freq, ms in tones:
                        if freq is None:
                            time.sleep(ms / 1000.0)
                        else:
                            winsound.Beep(freq, ms)
            except Exception:
                pass
            finally:
                self._sound_lock.release()
        threading.Thread(target=run, daemon=True).start()

    def beep_wait(self): self._play_tones([(700, 100), (None, 80), (700, 100)])
    def beep_next(self): self._play_tones([(550, 90), (750, 90), (950, 140)])
    def beep_success(self): self._play_tones([(700, 100), (900, 100), (1100, 100), (1300, 200)])
    def beep_error(self): self._play_tones([(350, 200), (None, 100), (350, 200), (None, 100), (350, 350)])

    def check_abort(self):
        if self.stop_event.is_set() or self._shutdown:
            raise Aborted()

    def sleep(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            self.check_abort()
            time.sleep(min(0.25, max(0.0, end - time.time())))

    def request_stop(self):
        if self.critical:
            self.log("Идёт запись на eMMC - остановка сейчас может испортить образ. Дождитесь окончания.", "warn")
            return
        self.stop_event.set()
        self.log("Остановка по запросу…", "warn")

    def flush_arp(self):
        try:
            if sys.platform == "win32":
                cmd, extra = ["arp", "-d", HOST], {"creationflags": 0x08000000}
            else:
                cmd, extra = ["ip", "neigh", "flush", "to", HOST], {}
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=5, **extra)
        except Exception:
            pass

    def port_open(self, timeout=2.0):
        try:
            with self._connect_socket(timeout) as sock:
                return ssh_greeting(sock, timeout)
        except (OSError, FlashError, subprocess.TimeoutExpired):
            return False

    def _connect_socket(self, timeout):
        if self.lan_options:
            from .lan import adapter
            source = self.lan_source or adapter()[0]
            return socket.create_connection((HOST, SSH_PORT), timeout, (source, 0))
        return create_connection((HOST, SSH_PORT), timeout=timeout)

    def _check_ip_status(self):
        delay = IP_POLL_INTERVAL
        while not self._shutdown:
            if not self._ip_poll_paused and not (self.lan_options and self.running and not self.lan_source):
                settings = self.lan_options, self.lan_source
                online = self.port_open(timeout=1.0)
                if not self._ip_poll_paused and settings == (self.lan_options, self.lan_source):
                    self.ip_online = online
                if online or self.lan_options:
                    delay = IP_POLL_INTERVAL
                else:
                    delay = min(delay * 1.5, IP_POLL_MAX)
            time.sleep(delay)

    def wait_online(self, timeout, what, status=None, remind=False):
        base = status or f"Ожидание устройства {HOST}…"
        self.set_status(base, "wait")
        self.log(f"Ожидание SSH на {HOST} ({what})…", "info")
        end = None if timeout is None else time.time() + timeout
        last_beep = time.time()
        last_flush = 0.0
        while end is None or time.time() < end:
            self.check_abort()
            if time.time() - last_flush > 20:
                self.flush_arp()
                last_flush = time.time()
            if self.port_open():
                self.ip_online = True
                self.log(f"{HOST} отвечает, жду дозагрузки ({SETTLE_DELAY} с)…", "info")
                self.set_status("Плата отвечает, дозагрузка…", "busy")
                self.sleep(SETTLE_DELAY)
                self.beep_next()
                return
            if end is not None:
                rem = max(0, int(end - time.time()))
                self.set_status(f"{base}  ·  осталось {rem // 60:02d}:{rem % 60:02d}", "wait")
            if remind and time.time() - last_beep >= 45:
                self.beep_wait()
                last_beep = time.time()
            self.sleep(1.0)
        raise FlashError(f"Устройство {HOST} не появилось за {timeout // 60} мин.")

    def wait_offline(self, timeout):
        end = None if timeout is None else time.time() + timeout
        last_beep = time.time()
        while end is None or time.time() < end:
            self.check_abort()
            if not self.port_open(1.0):
                self.flush_arp()
                self.ip_online = False
                return True
            if timeout is None and time.time() - last_beep >= 45:
                self.beep_wait()
                last_beep = time.time()
            self.sleep(1.0)
        return False

    def wait_offline_or_manual(self):
        if not self.wait_offline(SHUTDOWN_TIMEOUT):
            self.log("Устройство не выключилось само - выключите питание вручную.", "warn")
            self.set_status("Выключите питание вручную", "wait")
            self.beep_wait()
            self.wait_offline(None)

    def ssh_connect(self):
        last = None
        auth_fails = 0
        for attempt in range(1, SSH_ATTEMPTS + 1):
            self.check_abort()
            client = paramiko.SSHClient()
            if self.lan_options:
                client.load_host_keys(os.path.join(self.lan_options.keys, "orangepi-sd.known_hosts"))
            else:
                client.set_missing_host_key_policy(_TofuPolicy())
            try:
                self.log(f"Подключение по SSH (попытка {attempt}/{SSH_ATTEMPTS})…", "info")
                client.connect(HOST, sock=self._connect_socket(10), port=SSH_PORT, username=USER, password=PASSWORD,
                               timeout=10, banner_timeout=20, auth_timeout=20,
                               look_for_keys=False, allow_agent=False)
                tr = client.get_transport()
                if tr:
                    tr.set_keepalive(15)
                self.log("SSH-соединение установлено.", "info")
                return client
            except paramiko.AuthenticationException as e:
                client.close()
                auth_fails += 1
                last = e
                if auth_fails >= SSH_AUTH_FAILS:
                    raise FlashError(f"Неверный логин/пароль SSH: {e}", retry=False)
                self.log(f"SSH отказал в доступе - плата ещё грузится? "
                         f"({auth_fails}/{SSH_AUTH_FAILS})", "info")
                self.sleep(SSH_RETRY_DELAY)
            except Exception as e:
                client.close()
                last = e
                self.flush_arp()
                self.log(f"Не вышло: {e}", "info")
                self.sleep(SSH_RETRY_DELAY)
        raise FlashError(f"Не удалось подключиться по SSH: {last}")

    def sudo_exec(self, client, script, timeout=120):
        cmd = "sudo -S -p '' sh -c " + shlex.quote("exec 2>&1; " + script)
        stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout)
        stdin.write(PASSWORD + "\n")
        stdin.flush()
        out = stdout.read().decode(errors="ignore")
        err = stderr.read().decode(errors="ignore")
        return stdout.channel.recv_exit_status(), out, err

    def remote_poweroff(self, client):
        try:
            stdin, _, _ = client.exec_command("sudo -S -p '' poweroff", timeout=10)
            stdin.write(PASSWORD + "\n")
            stdin.flush()
            self.sleep(2)
        except Exception as e:
            self.log(f"poweroff: {e}", "info")

    def cleanup_sd(self, client):
        self.set_status("Очистка SD-карты перед установкой…", "busy")
        self.log("Очистка SD-карты перед прошивкой…", "info")
        try:
            rc, out, err = self.sudo_exec(client, CLEANUP_SCRIPT)
            if rc == 0:
                self.log("SD-карта очищена.", "info")
            else:
                tail = (out or err).strip().splitlines()
                self.log(f"Очистка вернула код {rc}: {(tail[-1] if tail else '')[:200]}", "warn")
        except Exception as e:
            self.log(f"Не удалось очистить SD (продолжаю установку): {e}", "warn")
            return

        free = {}
        for line in (out or "").splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[0] == "FREE" and parts[2].isdigit():
                free[parts[1]] = int(parts[2])
        if free:
            self.log("Свободно: " + ", ".join(f"{m} {v} МБ" for m, v in free.items()), "info")
        low = [f"{m}: {free[m]} МБ (нужно ≥ {need})"
               for m, need in MIN_FREE_MB.items() if m in free and free[m] < need]
        if low:
            raise FlashError("Мало места на SD-карте, установщик упадёт с "
                             "'No space left on device':\n  " + "\n  ".join(low),
                             retry=False)

    def log_new_lines(self, text, seen):
        for line in text.splitlines():
            s = RE_PCT_STRIP.sub(" ", strip_borders(line))
            s = re.sub(r"\s+", " ", s).strip()
            if len(re.findall(r"\w", s)) >= 4 and s not in seen:
                seen.add(s)
                self.log(s[:200], "normal")

    @staticmethod
    def dialog_text(txt):
        best = ""
        for line in txt.splitlines():
            s = RE_PCT_STRIP.sub(" ", strip_borders(line)).strip()
            if RE_BUTTONS.search(s) or len(re.findall(r"[A-Za-zА-Яа-я]", s)) < 6:
                continue
            if len(s) > len(best):
                best = s
        return re.sub(r"\s+", " ", best)[:90]

    @staticmethod
    def clean_row(row):
        return re.sub(r"\s+", " ", strip_borders(row or "")).strip()[:90]

    def read_identity(self, client: paramiko.SSHClient) -> identity.Identity:
        try:
            _, out, _ = client.exec_command(identity.COMMAND, timeout=6)
            return identity.parse(out.read().decode("ascii", errors="replace"))
        except (OSError, EOFError, paramiko.SSHException):
            self.log("Не удалось прочитать номер мини-ПК по SSH.", "warn")
            return "", ""

    def check_source_device(self, client):
        try:
            _, out, _ = client.exec_command(VERIFY_CMD, timeout=20)
            raw = out.read().decode(errors="ignore").strip()
            self.log(f"VERIFY_RAW: {raw}", "info")

            if "|" in raw:
                parts = raw.split("|")
                src = parts[0].strip() if len(parts) > 0 else "?"
                base = parts[1].strip() if len(parts) > 1 else "?"
                kind = parts[2].strip().upper() if len(parts) > 2 else ""
            else:
                words = raw.split()
                src = words[0] if words else "?"
                base = "?"
                kind = words[-1].upper() if len(words) > 1 else ""

            self.log(f"Источник: {src} (dev={base}) → тип: {kind or 'UNKNOWN'}", "info")
            return kind, src
        except Exception as e:
            self.log(f"Ошибка проверки источника: {e}", "warn")
            return "", "?"

    def run_installer(self, client):
        self.install_started = False
        self.install_nospace = False
        self.write_secs = None
        self._ip_poll_paused = True
        term = Terminal(client, self.check_abort, self.log)
        try:
            self.set_status("Запуск установщика…", "busy")
            term.wait_quiet(0.6)

            self.cleanup_sd(client)

            self.set_step(S_WRITE, "active")
            self.log("Запуск: sudo nand-sata-install", "info")
            term.send("sudo -p 'SUDO''PASS:' nand-sata-install\r")
            txt = term.wait_for(rf"SUDOPASS:|{MENU_ITEM}", 40)
            if "SUDOPASS:" in txt and not RE_MENU.search(txt):
                term.send(PASSWORD + "\r")
                txt = term.wait_for(rf"{MENU_ITEM}|Sorry, try again|incorrect password", 40)
                if not RE_MENU.search(txt):
                    raise FlashError("sudo не принял пароль.", retry=False)

            term.wait_quiet(0.6)
            self.set_status("Выбор пункта меню: Boot from eMMC…", "busy")
            term.select_menu(MENU_ITEM)
            menu_sent, menu_tries = time.time(), 1

            last_acted = None
            fs_done = False
            fs_sent, fs_tries = 0.0, 0
            started = False
            last_pct = 0
            seen = set()
            prev_txt = None
            t0 = time.time()
            t_start = None
            last_pulse = time.time()
            self.set_status("Ожидание диалогов установщика…", "busy")

            while True:
                self.check_abort()
                now = time.time()
                if now - t0 > INSTALL_TIMEOUT:
                    raise FlashError("Таймаут установки.\n--- экран ---\n" + term.text())
                if not started and now - t0 > NO_START_TIMEOUT:
                    raise FlashError("Запись не началась - неизвестный диалог?\n--- экран ---\n"
                                     + term.text())
                term.pump()
                txt = term.text()
                has_buttons = bool(RE_BUTTONS.search(txt))

                if term.nospace and not self.install_nospace:
                    self.install_nospace = True
                    self.log("Установщик: 'No space left on device'! "
                             "Устройство будет помечено как ошибка.", "error")

                if txt != prev_txt:
                    prev_txt = txt
                    self.log_new_lines(txt, seen)
                    pct = term.percent()
                    if not has_buttons and pct is not None and pct > last_pct:
                        last_pct = pct
                        self.set_progress(pct)
                        started = True
                        self.set_status(f"Запись на eMMC: {pct}%", "busy")

                if not started and not has_buttons and RE_START.search(txt):
                    started = True
                if started and t_start is None:
                    t_start = time.time()
                    self.critical = True
                    self.install_started = True
                    self.set_status("Запись на eMMC - не отключайте питание", "err")
                    self.log("Запись началась. Не отключайте питание!", "warn")

                if term.closed:
                    if not started:
                        raise FlashError("Соединение закрылось до начала записи.\n--- экран ---\n" + txt)
                    if last_pct < 90:
                        raise FlashError(f"Соединение оборвалось на {last_pct}% - запись не завершена.")
                    self.log(f"Соединение закрылось на {last_pct}% - считаю запись завершённой, "
                             "результат покажет проверка загрузки с eMMC.", "warn")
                    self.write_secs = time.time() - t_start
                    self.set_progress(100)
                    self.set_step(S_WRITE, "done")
                    return

                if started and RE_DONE.search(txt):
                    self.log("Установщик сообщает о завершении.", "info")
                    self.write_secs = time.time() - t_start
                    break

                if started and now - last_pulse > 30:
                    self.log(f"Идёт запись: {fmt_hms(now - t_start)}", "normal")
                    last_pulse = now

                if not started:
                    if (not fs_done and menu_tries < 3 and now - menu_sent > 4
                            and RE_MENU.search(txt) and not RE_FS.search(txt)):
                        menu_tries += 1
                        self.log(f"Меню не ушло, повторяю выбор ({menu_tries}/3)…", "warn")
                        term.select_menu(MENU_ITEM)
                        menu_sent = time.time()
                        continue
                    if not fs_done and RE_FS.search(txt):
                        self.set_status("Выбор файловой системы…", "busy")
                        term.wait_quiet(0.4)
                        term.select_menu(FS_ITEM)
                        fs_sent, fs_tries, fs_done, last_acted = time.time(), 1, True, None
                        self.sleep(0.3)
                        continue
                    if fs_done and fs_tries < 3 and now - fs_sent > 4 and RE_FS.search(txt):
                        fs_tries += 1
                        self.log(f"Окно ФС не ушло, повторяю ({fs_tries}/3)…", "warn")
                        term.select_menu(FS_ITEM)
                        fs_sent = time.time()
                        continue

                if txt != last_acted:
                    if RE_YES.search(txt):
                        self.log(f"Ввод: <Yes>  ({self.dialog_text(txt)})", "select")
                        term.send("\r")
                        last_acted = txt
                        self.sleep(0.4)
                        continue
                    if not started and RE_OK.search(txt):
                        self.log(f"Ввод: <OK>  ({self.dialog_text(txt)})", "select")
                        term.send("\r")
                        last_acted = txt
                        self.sleep(0.4)
                        continue
                time.sleep(0.2)

            self.set_progress(100)
            self.set_step(S_WRITE, "done")
            self.set_status("Установка завершена, выключение…", "busy")
            term.send("\r")
            time.sleep(2)
            term.pump()
            if not term.closed:
                self.log("Отправка poweroff отдельной командой…", "info")
                self.remote_poweroff(client)
        finally:
            if term.nospace:
                self.install_nospace = True
            self.critical = False
            self._ip_poll_paused = False
            term.close()

    def flash_one_device(self):
        self.set_step(S_CONNECT, "active")
        for attempt in range(1, INSTALL_RETRIES + 1):
            client = self.ssh_connect()
            try:
                self.set_step(S_CONNECT, "done")

                self.set_step(S_SRC, "active")
                self.set_src_check("checking")
                src_kind, src_dev = self.check_source_device(client)
                if src_kind == "SD":
                    self.log(f"Загрузился с: {src_dev} (SD). Всё верно.", "info")
                    self.set_src_check("sd", src_dev)
                    self.set_step(S_SRC, "done")
                elif src_kind == "MMC":
                    self.log(f"Загрузился с: {src_dev} (MMC). Плата загружена с eMMC!", "error")
                    self.set_src_check("mmc", src_dev)
                    self.set_step(S_SRC, "error")
                    raise FlashError("Плата загружена с eMMC, а не с SD. Прошивка отменена.",
                                     count=False, retry=False)
                else:
                    self.log(f"Загрузился с: {src_dev} (неизвестно). Продолжаем...", "warn")
                    self.set_src_check("unknown", src_dev)
                    self.set_step(S_SRC, "done")

                before = self.read_identity(client)
                if any(before):
                    source = "S/N" if before[0] else "CID eMMC"
                    self.log(f"Мини-ПК · {source}: {before[0] or before[1]}", "section")
                self.run_installer(client)
                break
            except FlashError as e:
                if self.install_started or not e.retry or attempt == INSTALL_RETRIES:
                    raise
                self.log(f"Установщик не стартовал: {str(e).splitlines()[0]}", "warn")
                self.log(f"Повторяю подключение ({attempt}/{INSTALL_RETRIES - 1})…", "warn")
                self.steps = ["pending"] * len(STEPS)
                self.set_src_check("idle")
                self.set_step(S_CONNECT, "active")
                self.sleep(10)
                self.wait_online(120, "повторное подключение")
            finally:
                client.close()

        self.beep_next()
        self.set_step(S_OFF, "active")
        self.set_status("Отключите miniPC - жду потери связи…", "wait")
        self.log("Жду, пока устройство выключится…", "info")
        self.wait_offline_or_manual()
        self.set_step(S_OFF, "done")

        after = self.verify_boot()

        if self.install_nospace:
            raise FlashError("Во время установки было 'No space left on device'. "
                             "С eMMC плата загрузилась, но запись (fstab/конфиги) могла "
                             "быть неполной - перепрошейте это устройство.")
        try:
            return identity.confirmed(before, after)
        except ValueError as exc:
            self.set_step(S_BOOT, "error")
            raise FlashError(str(exc), retry=False) from exc

    def verify_boot(self):
        sd_boots = 0
        ssh_fails = 0
        prompt = True
        while True:
            if prompt:
                self.set_step(S_BOOT, "active")
                self.set_boot_check("waiting")
                prompt_text = "Включите питание без SD-карты" if self.lan_options else "Извлеките SD-карту и включите питание"
                self.section(prompt_text)
                self.log(f"На это {REBOOT_TIMEOUT // 60} мин.", "highlight")
                self.beep_wait()
                self.wait_online(REBOOT_TIMEOUT, "загрузка с eMMC",
                                 status=prompt_text, remind=True)

            self.set_boot_check("checking")
            self.set_status("Проверка: с какого носителя загрузилась система…", "busy")

            try:
                client = self.ssh_connect()
            except FlashError as e:
                if not e.retry:
                    raise
                ssh_fails += 1
                self.log(f"Не удалось подключиться для проверки "
                         f"({ssh_fails}/{MAX_BOOT_RETRIES}): {e}", "warn")
                if ssh_fails >= MAX_BOOT_RETRIES:
                    raise FlashError("Плата включилась, но SSH для проверки загрузки недоступен.")
                self.sleep(10)
                prompt = not self.port_open()
                continue

            kind, src = "", "?"
            try:
                kind, src = self.check_source_device(client)
                if kind == "MMC":
                    after = self.read_identity(client)
                if kind == "SD":
                    sd_boots += 1
                    self.set_boot_check("sd", f"{src} · SD")
                    self.log(f"Система загрузилась с SD-карты ({sd_boots}/{MAX_BOOT_RETRIES}). "
                             "Выключаю - извлеките карту и включите питание.", "warn")
                    self.remote_poweroff(client)
            finally:
                try:
                    client.close()
                except Exception:
                    pass

            if kind == "MMC":
                self.set_boot_check("emmc", f"{src} · MMC")
                self.set_step(S_BOOT, "done")
                self.log(f"Загрузка с eMMC подтверждена ({src}).", "select")
                return after

            if kind == "SD":
                if sd_boots >= MAX_BOOT_RETRIES:
                    raise FlashError("Система продолжает грузиться с SD-карты. "
                                     "Проверьте порядок загрузки.")
                self.wait_offline_or_manual()
                prompt = True
                continue

            self.set_boot_check("unknown", src)
            self.log(
                f"Не удалось определить носитель ({src}). "
                f"Проверьте вручную: findmnt / и cat /sys/block/*/device/type",
                "warn",
            )
            raise FlashError("Загрузка с eMMC не подтверждена.", retry=False)

    def report_device(self, elapsed):
        n = len(self.device_times)
        num = self.done_count + self.error_count
        write = f"  (запись на eMMC: {fmt_hms(self.write_secs)})" if self.write_secs else ""
        self.log(f"Устройство №{num}: {fmt_hms(elapsed)}{write}", "timer")
        self.log(f"Всего потрачено на прошивку: {fmt_hms(self.total_time)}", "timer")
        self.log(f"Среднее на 1 устройство: {fmt_hms(self.total_time / n)} ({n} шт.)", "timer")

    def flash_logic(self):
        first = True
        self.previous_cid = ""
        while True:
            self.check_abort()
            self.reset_steps()
            self.reset_progress()
            self.section(f"Устройство №{self.done_count + self.error_count + 1}")

            if not self.lan_options:
                try:
                    self.wait_online(FIRST_DEVICE_TIMEOUT if first else None,
                                     "первое устройство" if first else "следующее устройство")
                except FlashError as e:
                    e.count = False
                    raise
            with holding(HOST):                    # до отключения платы — только через её сетевую карту
                self.dev_start = None if self.lan_options and not first else time.time()
                first = False
                self.last_error = ""
                self.write_secs = None
                try:
                    if self.lan_options:
                        from .lan import install
                        self.last_serial, source = install(self, self.lan_options)
                    else:
                        self.last_serial, source = self.flash_one_device()
                except PreviousBoard:
                    self.reset_steps()
                    self.set_status("Внимание: на плате уже есть прошивка! Замените плату.", "wait")
                    self.board_result = "Плата уже прошита!"
                    self.beep_wait()
                    self.log("Мини-ПК уже прошит. Подключите следующую заводскую плату.", "warn")
                    try:
                        self.wait_offline(None)
                    finally:
                        self.board_result = ""
                    continue
                except FlashError as e:
                    self.last_error = str(e)
                    self.dev_start = None
                    self.fail_active_step()
                    if self.lan_options or not CONTINUE_AFTER_ERROR:
                        raise
                    if getattr(e, "count", True):
                        self.error_count += 1
                    self.set_status("Ошибка на устройстве - отключите его", "err")
                    self.log(f"ОШИБКА: {e}", "error")
                    self.beep_error()
                    self.log("Отключите это устройство и подключите следующее.", "warn")
                    self.wait_offline(None)
                    continue

                elapsed = time.time() - self.dev_start
                self.dev_start = None
                self.last_dev_sec = elapsed
                self.device_times.append(elapsed)
                self.total_time += elapsed
                self.done_count += 1
                self.set_step(S_DONE, "done")

                self.set_status("Готово - отключите устройство", "ok")
                self.beep_success()
                self.log("Прошивка завершена: загрузка с eMMC подтверждена", "success")
                if not self.last_serial:
                    self.log("Номер мини-ПК не подтверждён. Запись на сайт пропущена.", "warn")
                else:
                    self.log(f"Мини-ПК · {source}: {self.last_serial}", "select")
                    if self.on_verified:
                        try:
                            self.on_verified(self.last_serial, source)
                        except Exception as exc:
                            self.log(f"Не удалось сохранить запись для сайта: {type(exc).__name__}", "error")
                self.report_device(elapsed)
                if self.lan_options:
                    self.log("Отключите мини-ПК и подключите следующий без SD. Завершить сеанс — «Стоп».", "info")
                else:
                    self.log("Отключите устройство и подключите следующее (с SD-картой).", "warn")
                self.wait_offline(None)
                self.lan_source = None
                self.log("Устройство отключено. Жду следующее…", "info")

    def start_check(self, options):
        if self.running:
            return
        self.stop_event.clear()
        self.reset_progress()
        self.reset_steps()
        self.previous_cid = ""
        self.lan_options = options
        self.board_result = "Проверяю плату"
        self.set_status("Поиск платы для проверки", "wait")
        self.worker = threading.Thread(target=self._check_board, args=(options,), daemon=True)
        self.worker.start()

    def _check_board(self, options):
        from . import integrity
        busy_hook.enter()
        try:
            self.section("Проверка платы · без прошивки")
            with holding(HOST):
                count = integrity.verify(self, options)
            self.check_abort()
            self.set_progress(100)
            self.set_status(f"{self.matched_image} · совпало файлов: {count}", "ok")
            self.board_result = "Проверка пройдена"
            self.log(f"Проверка пройдена: eMMC, MBR и {count} файлов · {self.matched_image}.", "success")
        except Aborted:
            self.board_result = "Проверка отменена"
            self.set_status(self.board_result, "wait")
            self.log(self.board_result, "warn")
        except Exception as exc:
            reason = str(exc) if isinstance(exc, FlashError) else type(exc).__name__
            self.set_status(reason, "err")
            self.board_result = "Проверка не пройдена"
            self.log(f"Проверка платы: {reason}", "error")
        finally:
            self.lan_source = None
            busy_hook.leave()

    def start_preparation(self, options):
        if self.running:
            return
        self.board_result = ""
        self.stop_event.clear()
        self.lan_options = options
        self.reset_steps()
        self.reset_progress()
        self.last_error = ""
        self.set_status("Подготовка IMG", "busy")
        self.set_step(S_SRC, "active")
        self.worker = threading.Thread(target=self._prepare_image, args=(options,), daemon=True)
        self.worker.start()

    def _prepare_image(self, options):
        from . import prepared
        from pathlib import Path
        import ctypes

        def progress(stage, percent):
            self.set_status(stage, "busy")
            self.set_src_check("checking", stage)
            self.set_progress(percent)

        busy_hook.enter()
        try:
            started = time.monotonic()
            self.section("Подготовка комплекта LAN")
            for value in (options.image, options.work, options.kit):
                if not Path(value).is_absolute() or ctypes.windll.kernel32.GetDriveTypeW(Path(value).anchor) not in (2, 3):
                    raise FlashError("Укажите пути на локальном диске.")
            plan = prepared.build(Path(options.image), Path(options.work), Path(options.kit),
                                  self.check_abort, progress)
            from . import fingerprints, site
            site.prepared_reference(fingerprints.for_plan(Path(options.image), plan), self.log)
            self.check_abort()
            self.set_progress(100)
            self.set_step(S_SRC, "done")
            self.set_src_check("sd", f"IMG · {len(plan.parts)} частей")
            self.log(f"Проверено {len(plan.parts)} частей за {time.monotonic()-started:.1f} с · "
                     f"{plan.parts[0].parent}", "timer")
            self.set_status("IMG готов · нажмите «Старт»", "ok")
        except Aborted:
            self.reset_steps()
            self.reset_progress()
            self.set_status("Подготовка отменена", "wait")
        except Exception as exc:
            self.last_error = str(exc)
            self.reset_steps()
            self.log(f"Ошибка подготовки IMG: {exc}", "error")
            self.set_status("Ошибка подготовки IMG", "err")
        finally:
            busy_hook.leave()

    def start_process(self):
        if self.running:
            self.log("Процесс уже запущен.", "warn")
            return
        global PASSWORD
        PASSWORD = PASSWORD or load_password()
        if not PASSWORD:
            self.log("Не задан пароль мини-ПК — введите его при запуске (или FLASHER_PASSWORD).", "error")
            return
        self.stop_event.clear()
        self.board_result = ""
        self.critical = False
        self.last_serial = ""
        self.write_secs = None
        self.last_error = ""
        self.session_start = time.time()
        self.dev_start = None
        self.reset_steps()
        self.reset_progress()
        self._log_q.put((None, None, "__clear__"))
        self.section("Запуск процесса прошивки")
        if self.device_times:
            self.log(f"Ранее прошито: {len(self.device_times)} шт., среднее "
                     f"{fmt_hms(self.total_time / len(self.device_times))}", "info")
        self.worker = threading.Thread(target=self._worker, daemon=True)
        self.worker.start()

    def _worker(self):
        busy_hook.enter()
        try:
            self.flash_logic()
        except Aborted:
            self.set_status("Остановлено", "wait")
            self.log("Остановлено пользователем.", "warn")
        except FlashError as e:
            self.last_error = str(e)
            if getattr(e, "count", True):
                self.error_count += 1
            self.fail_active_step()
            self.set_status("Критическая ошибка", "err")
            self.log(f"ОШИБКА: {e}", "error")
            self.beep_error()
        except Exception as e:
            self.last_error = type(e).__name__
            self.error_count += 1
            self.fail_active_step()
            self.set_status("Критическая ошибка", "err")
            self.log(f"Неожиданная ошибка: {self.last_error}", "error")
            self.beep_error()
        finally:
            busy_hook.leave()
            self.critical = False
            self._ip_poll_paused = False
            self.lan_source = None
            self.dev_start = None
            if self.session_start is not None:
                self.session_accum += time.time() - self.session_start
                self.session_start = None

