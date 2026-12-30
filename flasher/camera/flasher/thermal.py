"""
Прошивка тепловизионного модуля — протокол восстановлен из V6Tools.exe (VSTUpgradeWorker, шаг Upgrade).

Транспорт: USB Type-C (COM 115200 8N1) или по сети через камеру (TCP порт 4903 после
включения Comm[ProtocolName=Thermal].TransEnable). Протокол одинаковый:
  "~\\xFFYSUPDT" → "~BOOTMEN"/"~IINBOOT";  "~CMRAPPL" → "~PREPROK";  "~ER00000" → "~ERSSUCC";
  кадры 1030 байт (':' + смещение 3B LE + 1024 данных (хвост 0xFF) + сумма16 LE) → "~DATASUC";
  "~FRAMEND" → "~UCAPPLS". Передаётся весь .img вместе с 24-байтовым заголовком.
"""

import os
import re
import struct
import time
import zlib
from datetime import date

from .camera_api import CameraError, create_connection
from requests import RequestException

FRAME_DATA = 1024
NET_PORT = 4903
USB_VID, USB_PID = 0x0603, 0x0805
REQUEST_TRIES = 500
HANDSHAKE_TRIES = 3                 # повторы шагов до стирания (безопасно)
SETTLE_AFTER_TRANS = 3.0            # c: камера переключает свой порт к тепловизору
T_REQUEST, T_TYPE, T_ERASE, T_FRAME, T_FINISH = 0.04, 3, 10, 10, 60
NET_FRAME_TIMEOUT = 20             # c: по сети (радио) кадр ждём дольше, чем по USB — канал медленнее/с задержками
FRAME_RETRIES = 3                  # повторов одного кадра при обрыве/искажении (защита радиоканала от «кирпича»)
IMAGE_TYPES = {2: ("APP", b"~CMRAPPL", b"~UCAPPLS", b"~UCAPPLF"),
               3: ("ENV", b"~CMRENVI", b"~UCENVIS", b"~UCENVIF"),
               4: ("FONT", b"~CMRFONT", b"~UCFONTS", b"~UCFONTF")}
REQ_UPGRADE = bytes([0x7E, 0xFF]) + b"YSUPDT"


class ThermalError(RuntimeError):
    erased = False                      # True — сбой после стирания модуля (он без программы)


def upgrade_via_usb(port, data, kind, log=print, progress=None, stop=None):
    """Прошивка по кабелю USB Type-C (COM-порт модуля). Загрузчик модуля отвечает и тогда,
    когда программа в нём стёрта — так поднимается тепловизор после сорвавшейся прошивки по сети."""
    try:
        link = SerialLink(port)
    except Exception as e:                       # noqa: BLE001 — порт занят / пропал
        raise ThermalError(f"Не открыть порт тепловизора {port}: {e}")
    try:
        upgrade(link, data, kind, log, progress, stop)
    except OSError as e:
        raise ThermalError(f"Связь с тепловизором по USB оборвалась: {e}") from e
    finally:
        link.close()


# ----------------------------- файл ------------------------------------
def load_image(path):
    """Проверяет .img как V6Tools: заголовок 24 байта (тип 0x3000|N, длина, CRC32)."""
    if not path or not os.path.exists(path):
        raise ThermalError(f"Нет файла прошивки тепловизора: {path}")
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 24 or len(data) > 4 * 1024 * 1024:
        raise ThermalError(f"Странный размер файла прошивки тепловизора: {len(data)} байт")
    w0, _, _, length, _, crc = struct.unpack_from("<6I", data, 0)
    kind = w0 & 0xFFFF
    if (w0 >> 16) & 0xF000 != 0x3000 or kind not in IMAGE_TYPES:
        raise ThermalError(f"Это не прошивка тепловизора (заголовок {w0:#010x})")
    if 24 + length != len(data):
        raise ThermalError(f"Длина в заголовке ({length}) не совпадает с размером файла")
    if zlib.crc32(data[24:]) & 0xFFFFFFFF != crc:
        raise ThermalError("CRC32 не совпадает — файл прошивки тепловизора повреждён")
    return data, kind


def _build_date(value):
    if not re.fullmatch(r"20[0-9]{6}", value):
        return ""
    try:
        date.fromisoformat(value)
    except ValueError:
        return ""
    return value


def _version_target(path):
    name = os.path.basename(path or "")
    full = re.search(r"(?:^|[_-])V(\d+(?:\.[A-Za-z0-9]+)+)$", os.path.splitext(name)[0], re.I)
    if full:
        return "V" + full.group(1)
    short = re.fullmatch(r"[1-9]\d{0,2}fps[_-](\d{8})\.img", name, re.I)
    return _build_date(short.group(1)) if short else ""


def version_from_name(path):
    return _version_target(path).removeprefix("V") or os.path.splitext(os.path.basename(path or ""))[0]


def expected_version(path: str) -> str:
    """Что сверяем: полная версия либо только дата сборки из имени файла."""
    target = _version_target(path)
    return f"дата сборки {target}" if target.isdigit() else target


def version_matches(path, actual):
    """Версия модуля (как отдаёт камера, «V1.00.0.R.20260703») та же, что в имени файла прошивки?
    None — сравнить нельзя: в имени файла нет версии или камера её не отдала."""
    expected = _version_target(path)
    actual = (actual or "").strip().lstrip("Vv")
    if expected.isdigit():
        match = re.fullmatch(r"\d+(?:\.[A-Za-z0-9]+){2,}\.(\d{8})", actual)
        if not match or not _build_date(match.group(1)):
            return None
        return match.group(1) == expected
    return expected[1:] == actual if expected and actual else None


def frames(data):
    for n, off in enumerate(range(0, len(data), FRAME_DATA)):
        chunk = data[off:off + FRAME_DATA].ljust(FRAME_DATA, b"\xFF")
        head = bytes([0x3A, off & 0xFF, (off >> 8) & 0xFF, (off >> 16) & 0xFF])
        s = (sum(head) + sum(chunk)) & 0xFFFF
        yield n, head + chunk + bytes([s & 0xFF, s >> 8])


# ----------------------------- транспорт ------------------------------------
class _Expect:
    request_timeout = T_REQUEST        # ожидание ответа на запрос режима прошивки
    last = b""                         # последние полученные байты — для журнала при сбое

    def drain(self, wait=0.2):
        """Выбросить всё, что уже пришло (запоздалые ответы, трафик камеры). wait=0 — без ожидания."""
        end = time.time() + wait
        while True:
            if not self._read():
                if time.time() >= end:
                    return
                time.sleep(0.02)

    def expect(self, timeout, *answers):
        """Ждёт, пока во входящих байтах появится один из ответов. 1..N — какой, 0 — тайм-аут."""
        buf = b""
        self.last = b""
        end = time.time() + timeout
        while True:
            chunk = self._read()
            if chunk:
                buf += chunk
                self.last = buf[-64:]
                for i, a in enumerate(answers, 1):
                    if a in buf:
                        return i
            if time.time() >= end:
                return 0
            time.sleep(0.005)


class TcpLink(_Expect):
    # По сети через камеру запросы режима раз в 40 мс (как V6Tools по USB) копятся у камеры, пока модуль
    # перезагружается, и пачкой приходят в загрузчик — наша команда типа тонет в хвосте (~ERRFILE/тишина).
    request_timeout = 0.3

    def __init__(self, ip, port=NET_PORT):
        self.frame_timeout = NET_FRAME_TIMEOUT      # читаем из глобала: тесты могут его уменьшить
        self.sock = create_connection((ip, port), timeout=5)
        self.sock.setblocking(False)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def _read(self):
        try:
            chunk = self.sock.recv(65536)
        except (BlockingIOError, InterruptedError):
            return b""
        if chunk == b"":
            raise ThermalError("Камера закрыла соединение с тепловизором")
        return chunk

    def send(self, data, clear=True):
        if clear:
            while self._read():
                pass
        self.sock.setblocking(True)
        self.sock.settimeout(5)
        try:
            self.sock.sendall(data)
        finally:
            self.sock.setblocking(False)


class SerialLink(_Expect):
    def __init__(self, port, baudrate=115200):
        import serial
        self.s = serial.Serial()
        self.s.port, self.s.baudrate = port, baudrate
        self.s.bytesize, self.s.parity, self.s.stopbits = 8, serial.PARITY_NONE, serial.STOPBITS_ONE
        self.s.timeout, self.s.write_timeout = 0, 5
        self.s.dtr = self.s.rts = False        # как .NET SerialPort по умолчанию
        self.s.open()

    def close(self):
        try:
            self.s.close()
        except Exception:
            pass

    def _read(self):
        n = self.s.in_waiting
        return self.s.read(n) if n else b""

    def send(self, data, clear=True):
        if clear:
            self.s.reset_input_buffer()
        self.s.write(data)
        self.s.flush()


def find_usb_port():
    import serial.tools.list_ports
    for p in serial.tools.list_ports.comports():
        if p.vid == USB_VID and p.pid == USB_PID:
            return p.device
    return None


# ----------------------------- прошивка ----------------------------------
def upgrade(link, data, kind, log=print, progress=None, stop=None):
    """Прошивает модуль по уже открытому link. progress(pct) — 0..100.
    stop (threading.Event) учитывается только ДО стирания: после него запись доводится до конца."""
    name, type_cmd, ok_ans, fail_ans = IMAGE_TYPES[kind]
    total = (len(data) + FRAME_DATA - 1) // FRAME_DATA
    progress = progress or (lambda p: None)

    def stopped():
        return stop is not None and stop.is_set()

    time.sleep(0.5)
    # Шаги до стирания безопасно повторять: модуль ещё ничего не потерял. Иногда (≈1 раз из 4
    # по сети) модуль отвечает ~ERRFILE на тип прошивки — команда приходит искажённой, пока камера
    # переключает свой порт к тепловизору. Повтор той же процедуры проходит.
    last = ""
    for attempt in range(1, HANDSHAKE_TRIES + 1):
        if attempt > 1:
            log(f"Тепловизор: {last} — повтор {attempt} из {HANDSHAKE_TRIES}")
            time.sleep(1.5)
            link.drain()
        log("Тепловизор: перевод в режим прошивки")
        for _ in range(REQUEST_TRIES):
            if stopped():
                raise ThermalError("Остановлено до начала прошивки тепловизора")
            link.send(REQ_UPGRADE)
            r = link.expect(link.request_timeout, b"~BOOTMEN", b"~IINBOOT")
            if r == 1:
                log("Тепловизор перезапускается в загрузчик")
                time.sleep(1)
            elif r == 2:
                break
        else:
            raise ThermalError("Тепловизор не перешёл в режим прошивки (нет ~IINBOOT)")

        # команда типа — СРАЗУ после ~IINBOOT, как в V6Tools: загрузчик ждёт команду недолго и
        # уходит обратно в обычный режим (на повторе модуль снова «перезапускается в загрузчик»)
        link.drain(0)
        link.send(type_cmd)
        r = link.expect(T_TYPE, b"~PREPROK", b"~ERRFILE")
        if r == 0:                                   # тишина — пока модуль, возможно, ещё в загрузчике
            log(f"Тепловизор: нет ответа на тип прошивки, получено {link.last!r} — повтор команды")
            link.drain(0)
            link.send(type_cmd)
            r = link.expect(2, b"~PREPROK", b"~ERRFILE")
        if r == 1:
            break
        last = "не принял тип прошивки" + (" (~ERRFILE)" if r == 2 else " (нет ответа)")
        log(f"Тепловизор: ответ модуля {link.last!r}")
    else:
        raise ThermalError(f"Тепловизор {last} — {HANDSHAKE_TRIES} попытки подряд")
    if stopped():
        raise ThermalError("Остановлено до стирания тепловизора")

    log("Тепловизор: стирание")
    link.erased = True                    # с этого момента модуль без программы, пока не дописан
    link.send(b"~ER00000")
    r = link.expect(T_ERASE, b"~ERSSUCC", b"~ERSFAIL")
    if r != 1:
        raise ThermalError("Стирание тепловизора не удалось" + (" (~ERSFAIL)" if r == 2 else " (нет ответа)"))

    if stopped():
        log("«Стоп» нажат во время прошивки тепловизора — запись будет доведена до конца")
    log(f"Тепловизор: запись {len(data)} байт ({total} кадров)")
    ftimeout = getattr(link, "frame_timeout", None) or T_FRAME
    for n, frame in frames(data):
        link.send(frame)
        r = link.expect(ftimeout, b"~DATASUC", b"~DATAERR")
        # Защита канала: кадр несёт своё смещение, поэтому повтор того же кадра безопасен —
        # модуль пишет по смещению. Пока ~DATASUC не получен (обрыв/помеха радио), повторяем.
        tries = 0
        while r != 1 and tries < FRAME_RETRIES:
            tries += 1
            log(f"Тепловизор, кадр {n + 1}/{total}: "
                f"{'нет ответа' if r == 0 else '~DATAERR'} — повтор {tries}/{FRAME_RETRIES}")
            link.send(frame, clear=False)       # не чистим приём: вдруг ~DATASUC пришёл с опозданием
            r = link.expect(ftimeout, b"~DATASUC", b"~DATAERR")
        if r != 1:
            raise ThermalError(f"Тепловизор, кадр {n + 1}/{total}: " +
                               ("ошибка данных (~DATAERR)" if r == 2 else "нет ответа") +
                               f" после {FRAME_RETRIES} повторов")
        progress((n + 1) * 100 // total)

    link.send(b"~FRAMEND")
    r = link.expect(T_FINISH, ok_ans, fail_ans)
    if r != 1:
        raise ThermalError("Тепловизор не подтвердил запись" + (f" ({fail_ans.decode()})" if r == 2 else ""))
    log("Тепловизор прошит")


def _thermal_comm(cam, table=None):
    if table is None:
        table = cam.get_config("Comm")
    rows = table if isinstance(table, list) else [table]
    row = next((r for r in rows if r.get("ProtocolName") == "Thermal"), None)
    if row is None:
        raise ThermalError("В настройках камеры нет порта тепловизора (Comm/Thermal)")
    return table, row


def set_thermal_trans(cam, enable):
    """Comm[ProtocolName=Thermal].TransEnable — прозрачный канал к тепловизору. Возвращает прежнее значение."""
    table, row = _thermal_comm(cam)
    old = bool(row.get("TransEnable"))
    if old != enable:
        row["TransEnable"] = enable
        cam.set_config("Comm", table)
    return old


GET_FW_VERSION = bytes.fromhex("A9 00 03 09 01 02 B8")


def parse_version(data):
    """V6 GetFWVersion: A9, длина тела (BE), 09 01 02, ASCII, сумма байтов."""
    if len(data) < 8 or data[0] != 0xA9 or data[3:6] != GET_FW_VERSION[3:6]:
        return None
    if int.from_bytes(data[1:3], "big") != len(data) - 4 or sum(data[:-1]) % 256 != data[-1]:
        return None
    text = data[6:-1].strip(b"\r\n\x00 ")
    if re.fullmatch(rb"V\d+(?:\.[A-Za-z0-9]+){2,}\.\d{8}", text):
        return text.decode("ascii")
    return None


def read_version(cam, sleep=None, *, comm=None):
    """Опрос приложения ночника через LAN. Не посылает команд загрузчика."""
    sleep = sleep or time.sleep
    table, row = _thermal_comm(cam, comm)
    restore = not row.get("TransEnable")
    try:
        if restore:
            enabled = dict(row, TransEnable=True)
            cam.set_config("Comm", [enabled if r is row else r for r in table] if isinstance(table, list) else enabled)
            sleep(SETTLE_AFTER_TRANS)
        link = TcpLink(_host(cam.ip), _thermal_port(cam.ip))
        try:
            link.send(GET_FW_VERSION, clear=False)
            end = time.monotonic() + 3
            buf = b""
            while time.monotonic() < end:
                buf += link._read()
                while buf:
                    pos = buf.find(b"\xa9")
                    buf = buf[pos:] if pos >= 0 else b""
                    if len(buf) < 3:
                        break
                    size = int.from_bytes(buf[1:3], "big") + 4
                    if 8 <= size <= 128:
                        if len(buf) < size:
                            break
                        version = parse_version(buf[:size])
                        if version:
                            return version
                    buf = buf[1:]
                sleep(0.025)
            raise ThermalError("Ночник не подтвердил версию по LAN. Повторите проверку")
        finally:
            link.close()
    finally:
        if restore:
            for attempt in range(3):
                try:
                    set_thermal_trans(cam, False)
                    if not _thermal_comm(cam)[1].get("TransEnable"):
                        break
                except (CameraError, RequestException, ThermalError, OSError):
                    pass
                time.sleep(0.3)
            else:
                raise ThermalError("Не удалось подтвердить выключение прозрачного канала тепловизора")


def upgrade_via_camera(cam, data, kind, log=print, progress=None, stop=None, relogin=None):
    """Прошивка через камеру по сети. cam — уже вошедший Camera. В конце возвращает TransEnable как было."""
    old = set_thermal_trans(cam, True)
    log("Прозрачный канал к тепловизору включён")
    try:
        time.sleep(SETTLE_AFTER_TRANS)      # при 1 c модуль иногда получал искажённую команду (~ERRFILE)
        try:
            link = TcpLink(_host(cam.ip), _thermal_port(cam.ip))
        except OSError as e:
            raise ThermalError(f"Камера не принимает соединение с тепловизором (порт {NET_PORT}): {e}")
        try:
            upgrade(link, data, kind, log, progress, stop)
        except (ThermalError, OSError) as e:
            # обрыв сети (камера перезагрузилась и т. п.) — тоже ThermalError; erased — модуль
            # уже стёрт: по сети его, как правило, уже не поднять (камера рвёт канал), нужен Type-C
            err = e if isinstance(e, ThermalError) else ThermalError(f"Связь с камерой оборвалась: {e}")
            err.erased = getattr(link, "erased", False)
            if err is e:
                raise
            raise err from e
        finally:
            link.close()
    finally:
        try:
            if relogin:
                relogin()                       # сессия могла истечь за время прошивки
            if not old:
                set_thermal_trans(cam, False)
                log("Прозрачный канал выключен (как было)")
        except Exception as e:
            log(f"⚠ Не удалось вернуть настройку прозрачного канала: {e}")


# для тестов эмулятор камеры живёт на 127.0.0.1:<порт>, а тепловизор — на соседнем порту
THERMAL_PORT_OVERRIDE = {}


def _host(ip):
    return ip.rsplit(":", 1)[0] if ip.count(":") == 1 else ip


def _thermal_port(ip):
    return THERMAL_PORT_OVERRIDE.get(ip, NET_PORT)
