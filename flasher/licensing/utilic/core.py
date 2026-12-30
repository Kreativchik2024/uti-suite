"""Ядро лицензий: код компьютера, формат ключа, проверка подписи, хранение, защита от перевода часов.

Ключ (84 байта → base32, группы по 5 знаков через «-»):
    версия 1 | хеш компьютера 10 | разделы 1 (биты) | выдан 2 | действует до 2 (дни от 2026-01-01) |
    номер ключа 4 | подпись Ed25519 64 (над первыми 20 байтами)
"""

import base64
import ctypes
import hashlib
import json
import logging
import os
import struct
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .pubkey import PUBLIC_KEY_HEX
from . import local

VERSION = 1
EPOCH = date(2026, 1, 1)
MODULES = {"camera": 1, "manet": 2, "minipc": 4}
TITLES = {"camera": "Камера", "manet": "Модуль связи", "minipc": "Мини-ПК"}
CLOCK_TOLERANCE = 2 * 3600          # перевод часов назад больше чем на 2 ч — блокировка
_PAYLOAD = struct.Struct(">B10sBHHI")   # 20 байт


class LicenseError(RuntimeError):
    pass


def module_title(m):
    return TITLES.get(m, m)


@dataclass
class License:
    machine: str
    modules: list
    issued: date
    until: date
    serial: int

    def days_left(self, today=None):
        return (self.until - (today or date.today())).days

    def describe(self):
        serial = f" · ключ №{self.serial}" if self.serial else ""
        return (f"{', '.join(module_title(m) for m in self.modules)} · до {self.until:%d.%m.%Y} "
                f"(осталось {max(self.days_left(), 0)} дн.){serial}")


# ---------------- код компьютера ----------------

def _machine_guid():
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                           winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
        return winreg.QueryValueEx(k, "MachineGuid")[0]
    except OSError:
        return ""


def _volume_serial(root="C:\\"):
    if os.name != "nt":
        return ""
    serial = ctypes.c_uint32()
    ok = ctypes.windll.kernel32.GetVolumeInformationW(ctypes.c_wchar_p(root), None, 0, ctypes.byref(serial),
                                                      None, None, None, 0)
    return f"{serial.value:08X}" if ok else ""


def machine_hash():
    """10 байт: Windows MachineGuid + серийник системного диска (меняются при переустановке Windows)."""
    raw = f"uti-flasher|{_machine_guid()}|{_volume_serial()}".encode()
    return hashlib.sha256(raw).digest()[:10]


def _b32(b):
    return base64.b32encode(b).decode().rstrip("=")


def machine_code(h=None):
    """Код компьютера для оператора: 16 знаков, 4 группы — XXXX-XXXX-XXXX-XXXX."""
    s = _b32(h or machine_hash())
    return "-".join(s[i:i + 4] for i in range(0, 16, 4))


def code_to_hash(code):
    s = code.replace("-", "").replace(" ", "").upper()
    if len(s) != 16:
        raise LicenseError("код компьютера — 16 знаков (XXXX-XXXX-XXXX-XXXX)")
    try:
        return base64.b32decode(s)
    except ValueError:
        raise LicenseError("в коде компьютера недопустимые знаки") from None


# ---------------- ключ ----------------

def pack_payload(mhash, modules, issued, until, serial):
    bits = 0
    for m in modules:
        bits |= MODULES[m]
    return _PAYLOAD.pack(VERSION, mhash, bits, (issued - EPOCH).days, (until - EPOCH).days, serial)


KEY_CHARS = len(base64.b32encode(bytes(_PAYLOAD.size + 64)).decode().rstrip("="))   # 135 знаков без «-»
_CYR_TO_LAT = str.maketrans("АВЕКМНОРСТХУ", "ABEKMHOPCTXY")


def format_key(raw):
    s = _b32(raw)
    return "-".join(s[i:i + 5] for i in range(0, len(s), 5))


def parse_key(key, public_key_hex=None):
    """Проверка подписи и разбор. Возвращает License (без проверки компьютера и срока)."""
    # кириллица, похожая на латиницу (ключ переписан руками / автозамена), — в латиницу
    s = "".join(ch for ch in key.upper().translate(_CYR_TO_LAT) if ch.isalnum())
    if len(s) == 16:
        raise LicenseError("это код компьютера, а не ключ. Код отправьте владельцу программы, а сюда вставьте "
                           f"полученный от него ключ — он длинный ({KEY_CHARS} знаков, группы по 5)")
    if len(s) != KEY_CHARS:
        raise LicenseError(f"ключ неполный: {len(s)} знаков из {KEY_CHARS} — скопируйте его целиком "
                           "(в «Выдаче ключей» — кнопка «Копировать ключ»)")
    try:
        raw = base64.b32decode(s + "=" * (-len(s) % 8))
    except ValueError:
        raise LicenseError("ключ повреждён: недопустимые знаки (в ключе только латинские буквы и цифры 2–7)") from None
    if len(raw) != _PAYLOAD.size + 64:
        raise LicenseError("ключ повреждён — скопируйте его целиком")
    payload, sig = raw[:_PAYLOAD.size], raw[_PAYLOAD.size:]
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex or PUBLIC_KEY_HEX)).verify(sig, payload)
    except InvalidSignature:
        raise LicenseError("ключ не подлинный (подпись не сходится)") from None
    ver, mhash, bits, issued, until, serial = _PAYLOAD.unpack(payload)
    if ver != VERSION:
        raise LicenseError(f"ключ для другой версии программы ({ver})")
    return License(machine=machine_code(mhash), modules=[m for m, b in MODULES.items() if bits & b],
                   issued=EPOCH + timedelta(days=issued), until=EPOCH + timedelta(days=until), serial=serial)


# ---------------- хранение и часы ----------------

log = logging.getLogger("utilic")


def _license_home():
    """UTI_LICENSE_HOME работает только при запуске из исходников; в собранной программе игнорируется."""
    if getattr(sys, "frozen", False):
        return None
    return os.environ.get("UTI_LICENSE_HOME") or None


def state_dirs():
    """Где может лежать ключ — по порядку. Неподписанному exe антивирус бывает закрывает запись в часть
    папок (2026-11-20: UTIFlasher.exe — PermissionError в %LOCALAPPDATA%\\UTIFlasher, хотя папка своя)."""
    if _license_home():
        return [_license_home()]
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    exe_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else None
    return [d for d in (os.path.join(base, "UTIFlasher"),
                        os.path.join(os.path.expanduser("~"), "Documents", "UTIFlasher"),
                        os.path.join(exe_dir, "data") if exe_dir else None,
                        os.path.join(os.environ.get("TEMP", base), "UTIFlasher")) if d]


def _writable(d):
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, f".w{os.getpid()}")
        with open(probe, "w") as f:
            f.write("1")
        os.remove(probe)
        return True
    except OSError:
        return False


_STATE_DIR = None


def state_dir():
    """Папка для записи (первая, куда реально пишется)."""
    global _STATE_DIR
    if _STATE_DIR and (_license_home() in (None, _STATE_DIR)):
        return _STATE_DIR
    for d in state_dirs():
        if _writable(d):
            _STATE_DIR = d
            return d
    d = state_dirs()[0]
    os.makedirs(d, exist_ok=True)
    return d


def _key_path():
    return os.path.join(state_dir(), "license.key")


def _find_key():
    """Ключ из первой папки, где он есть (запись могла уйти в запасную)."""
    for d in state_dirs():
        p = os.path.join(d, "license.key")
        try:
            with open(p, encoding="utf-8") as f:
                key = local.reveal(f.read().strip())
            if key:
                return key
        except OSError:
            continue
    return None


def _clock_path():
    return os.path.join(state_dir(), "license.state")


def _reg_clock(value=None):
    """Самое позднее время запуска — ещё и в реестре (удаление файла не обнуляет защиту)."""
    if os.name != "nt" or _license_home():
        return 0
    try:
        import winreg
        k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\UTIFlasher")
        if value is not None:
            winreg.SetValueEx(k, "s", 0, winreg.REG_QWORD, int(value))
            return value
        return int(winreg.QueryValueEx(k, "s")[0])
    except OSError:
        return 0


def _clock_check(now=None, key_installed=False):
    """Часы не должны уходить назад относительно самого позднего запуска; запоминаем максимум."""
    now = int(now if now is not None else time.time())
    seen = 0
    for d in state_dirs():
        try:
            with open(os.path.join(d, "license.state"), encoding="utf-8") as f:
                seen = max(seen, int(json.load(f).get("s", 0)))
        except (OSError, ValueError):
            pass
    seen = max(seen, _reg_clock())
    if not seen and key_installed:
        # ключ есть, а следов времени нет (файл и реестр пусты) — не норма, но не блокируем: только журнал
        log.warning("ключ установлен, но файл состояния времени и запись в реестре отсутствуют; "
                    "записано текущее время")
    if seen and now < seen - CLOCK_TOLERANCE:
        raise LicenseError(f"часы компьютера переведены назад (было {datetime.fromtimestamp(seen):%d.%m.%Y %H:%M}) — "
                           "верните правильное время")
    if now > seen:
        try:
            with open(_clock_path(), "w", encoding="utf-8") as f:
                json.dump({"s": now}, f)
        except OSError:
            pass
        _reg_clock(now)


def install_key(key):
    """Проверить ключ (подпись, компьютер, срок), активировать на сервере и сохранить. Возвращает License.
    Допуск выдаётся только после ответа сервера (online.activate): без связи — ошибка, ключ не сохраняется."""
    from . import online
    validate(key)
    online.activate(key)
    local.write(_key_path(), local.protect(key.strip()) + "\n")
    return current()


def validate(key, today=None):
    lic = parse_key(key)
    if lic.machine != machine_code():
        raise LicenseError(f"ключ выдан для другого компьютера ({lic.machine}), а этот — {machine_code()}")
    if lic.until < (today or date.today()):
        raise LicenseError(f"срок ключа истёк {lic.until:%d.%m.%Y} — нужен новый ключ")
    return lic


def current():
    """Лицензия этого компьютера по онлайн-токену (или LicenseError). Часы и срок проверяются всегда."""
    from . import online
    key = _find_key()
    _clock_check(key_installed=bool(key))
    until, modules = online.status()
    return License(machine=machine_code(), modules=[m for m in modules if m in MODULES], issued=None,
                   until=until, serial=0)


def check(module):
    """Разрешён ли раздел на этом компьютере. License или LicenseError."""
    lic = current()
    if module not in lic.modules:
        raise LicenseError(f"раздел «{module_title(module)}» не разрешён этим ключом "
                           f"(разрешено: {', '.join(module_title(m) for m in lic.modules) or 'ничего'})")
    return lic


def frozen():
    return getattr(sys, "frozen", False)
