"""Настройка роутеров OpenWrt на потоке: заливка настроек из архива (sysupgrade -r) и проверка.

Замена bat-скриптов RouterMassBackup / RouterCompile / 1.bat (та же схема, с поправками):
  новый роутер отвечает на заводском адресе LAN (192.0.2.10, ssh root без пароля) →
  определение (модель, MAC, версия прошивки; при заданной ожидаемой версии — сверка) →
  заливка архива (без мусора .uci-*, с проверкой md5) → sysupgrade -r → перезагрузка →
  роутер появляется на адресе WAN (192.0.2.10) → проверка: LuCI отвечает, вход root нашим паролем,
  адрес WAN, тот же MAC, файлы /etc/config совпадают с архивом → журнал, счётчик →
  ждём, пока роутер отключат, — следующий.

Поправки к bat-версии:
  * ssh/scp не могли зависнуть на вопросе пароля: здесь вход только заданными паролями, без вопросов;
  * reboot запускается в фоне — успешная заливка больше не выглядит как «ERROR»;
  * после перезагрузки ждём, пока заводской адрес пропадёт, — роутер не заливается второй раз;
  * готовый роутер проверяется один раз и не пищит по кругу, пока его не отключат;
  * проверяется не только «LuCI отвечает», но и что настройки из архива реально на роутере;
  * ARP-таблица не чистится (нужны права администратора): наличие роутера — по TCP-портам, а не ping.

Модуль без Qt: окно (gui.py) получает события через Reporter.
"""

import hashlib
import http.client
import io
import json
import os
import re
import socket
import sys
import tarfile
import threading
import time
from dataclasses import asdict, dataclass, fields
from datetime import datetime

try:                                  # связь через карту стенда, мимо VPN (uti/net.py)
    from uti.net import create_connection, holding
except ImportError:                   # раздел запущен отдельно от УТИ Флешера — путь выбирает Windows
    from contextlib import nullcontext
    create_connection, holding = socket.create_connection, lambda ip=None: nullcontext()

STEPS = [
    ("wait", "Ожидание роутера"),
    ("identify", "Определение: модель, MAC, прошивка"),
    ("upload", "Заливка архива настроек"),
    ("restore", "Восстановление настроек"),
    ("reboot", "Перезагрузка"),
    ("verify", "Проверка"),
]
STEP_TITLES = dict(STEPS)

# файлы /etc/config, расхождение в которых — брак; в остальных — только предупреждение
# (часть служб может переписать свой файл при первом запуске)
KEY_CONFIGS = {"network", "firewall", "system", "dhcp", "dropbear", "uhttpd"}
JUNK_RE = re.compile(r"(^|/)\.[^/]*\.uci-[^/]*$")       # временные файлы uci: etc/config/.firewall.uci-XXXX
LUCI_OK = {200, 302, 403}                               # 403 — доступ ограничен, но веб-интерфейс жив
USER = "root"


class StepError(RuntimeError):
    pass


class Stopped(Exception):
    pass


_DATA_DIR_CACHE = {}


def data_dir():
    """Первая папка, куда реально пишется: неподписанному exe антивирус закрывает часть папок (2026-11-20)."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    exe_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else None
    candidates = tuple(filter(None, (os.environ.get("ROUTER_FLASHER_HOME"), os.path.join(base, "RouterFlasher"),
                                     os.path.join(exe_dir, "data", "router") if exe_dir else None,
                                     os.path.join(os.path.expanduser("~"), "Documents", "RouterFlasher"),
                                     os.path.join(os.environ.get("TEMP", base), "RouterFlasher"))))
    if candidates in _DATA_DIR_CACHE:
        return _DATA_DIR_CACHE[candidates]
    for d in candidates:
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, ".w%d_%d" % (os.getpid(), threading.get_ident()))
            open(probe, "w").close()
            try:
                os.remove(probe)
            except OSError:
                pass
            _DATA_DIR_CACHE[candidates] = d
            return d
        except OSError:
            continue
    for d in candidates:
        if os.path.isfile(os.path.join(d, "router.json")):
            _DATA_DIR_CACHE[candidates] = d
            return d
    return os.environ.get("TEMP", ".")


def _default_backup():
    """Архив по умолчанию — backup.tar.gz рядом с bat-скриптами (из исходников) или в папке данных."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in (os.path.join(data_dir(), "backup.tar.gz"), os.path.join(here, "backup.tar.gz")):
        if os.path.isfile(p):
            return p
    return ""


@dataclass
class Settings:
    flash_ip: str = "192.0.2.10"       # заводской адрес LAN нового роутера
    done_ip: str = "192.0.2.11"      # адрес WAN после заливки настроек
    backup: str = ""                    # архив настроек (sysupgrade -b)
    expected_fw: str = ""               # ожидаемая версия прошивки (часть DISTRIB_RELEASE/REVISION); пусто — не сверять
    reboot_timeout: int = 240           # сколько ждать роутер на done_ip после перезагрузки, с
    reminder_interval: int = 5          # как часто напоминать о перестановке LAN-кабеля, с
    continuous: bool = True             # на поток: после роутера ждать следующий

    @staticmethod
    def path():
        return os.path.join(data_dir(), "router.json")

    @classmethod
    def load(cls):
        s = cls()
        try:
            with open(cls.path(), encoding="utf-8") as f:
                d = json.load(f)
            for fl in fields(cls):
                if fl.name in d:
                    setattr(s, fl.name, type(getattr(s, fl.name))(d[fl.name]))
        except (OSError, ValueError, TypeError):
            pass
        if not s.backup or not os.path.isfile(s.backup):
            s.backup = s.backup or _default_backup()
        if s.expected_fw.strip().lower() in ("сверять", "не сверять"):
            s.expected_fw = ""
        return s

    def save(self):
        tmp = self.path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path())


def _secret_path():
    return os.path.join(data_dir(), "secret.json")


def load_password():
    """Пароль root настроенного роутера (тот, что в архиве): ROUTER_PASSWORD или secret.json (DPAPI)."""
    env = os.environ.get("ROUTER_PASSWORD")
    if env:
        return env
    from . import secrets
    try:
        with open(_secret_path(), encoding="utf-8") as f:
            return secrets.unprotect(json.load(f).get("password", ""))[0]
    except (OSError, ValueError, AttributeError):
        return ""


def save_password(pwd):
    from . import secrets
    tmp = _secret_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"password": secrets.protect(pwd)}, f)
    os.replace(tmp, _secret_path())


@dataclass
class Backup:
    data: bytes                 # очищенный архив (без .uci-*)
    md5: str
    configs: dict               # имя файла /etc/config → md5 содержимого
    junk: int                   # сколько мусорных файлов выкинуто
    files: int                  # сколько файлов осталось


def load_backup(path):
    """Прочитать архив настроек, выкинуть временные файлы uci (.firewall.uci-XXXX) и посчитать md5
    файлов /etc/config — с ними сверяется роутер после заливки."""
    if not path or not os.path.isfile(path):
        raise StepError(f"Нет архива настроек: {path or 'не выбран'}")
    try:
        src = tarfile.open(path, "r:gz")
    except (tarfile.TarError, OSError) as e:
        raise StepError(f"Архив настроек не читается ({e})") from None
    out = io.BytesIO()
    configs, junk, files = {}, 0, 0
    with src, tarfile.open(fileobj=out, mode="w:gz") as dst:
        for member in src.getmembers():
            name = member.name.lstrip("./")
            if JUNK_RE.search(name):
                junk += 1
                continue
            if not member.isfile():
                dst.addfile(member)
                continue
            with src.extractfile(member) as stream:
                body = stream.read()
            dst.addfile(member, io.BytesIO(body))
            files += 1
            directory, _, filename = name.rpartition("/")
            if directory == "etc/config":
                configs[filename] = hashlib.md5(body).hexdigest()
    if "network" not in configs:
        raise StepError("В архиве нет etc/config/network — это не архив настроек OpenWrt")
    data = out.getvalue()
    return Backup(data, hashlib.md5(data).hexdigest(), configs, junk, files)


def parse_release(text):
    """/etc/openwrt_release → {'DISTRIB_RELEASE': '23.05.5', ...}."""
    out = {}
    for line in (text or "").splitlines():
        m = re.match(r"\s*(\w+)\s*=\s*['\"]?(.*?)['\"]?\s*$", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def fw_string(rel):
    return " ".join(v for v in (rel.get("DISTRIB_ID"), rel.get("DISTRIB_RELEASE"), rel.get("DISTRIB_REVISION")) if v) \
        or "неизвестно"


def parse_md5sum(text):
    """Вывод `md5sum /etc/config/*` → {имя файла: md5}."""
    out = {}
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{32}", parts[0]):
            out[parts[1].rsplit("/", 1)[-1]] = parts[0]
    return out


def compare_configs(expected, actual):
    """(брак, предупреждения): списки имён файлов /etc/config, которые не совпали с архивом."""
    bad, warn = [], []
    for name, md5 in sorted(expected.items()):
        if actual.get(name) != md5:
            (bad if name in KEY_CONFIGS else warn).append(name)
    return bad, warn


def port_open(ip, port, timeout=0.8):
    try:
        with create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def local_ipv4():
    """IPv4-адреса этого компьютера (все сетевые карты)."""
    try:
        return sorted({a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)})
    except OSError:
        return []


def network_problems(s, addrs=None):
    """Есть ли у компьютера адрес в подсетях заводского и рабочего адреса роутера (/24)."""
    addrs = local_ipv4() if addrs is None else addrs
    out = []
    for ip, what in ((s.flash_ip, "заводского"), (s.done_ip, "рабочего")):
        net = ip.rsplit(".", 1)[0] + "."
        if not any(a.startswith(net) for a in addrs):
            out.append(f"У компьютера нет адреса в сети {net}0/24 ({what} адреса роутера {ip}) — "
                       f"добавьте его в настройках сетевой карты")
    return out


def luci_status(ip, timeout=5):
    """Код ответа веб-интерфейса LuCI (без перехода по redirect); None — не отвечает."""
    try:
        c = http.client.HTTPConnection(ip, 80, timeout=timeout)
        c._create_connection = create_connection           # через карту стенда, мимо VPN
        c.request("HEAD", "/cgi-bin/luci/")
        code = c.getresponse().status
        c.close()
        return code
    except (OSError, http.client.HTTPException):
        return None


def _check_host_key(ip, transport):
    # На поточной линии один адрес используют разные роутеры. Для постоянных
    # устройств можно задать отдельный список доверенных ключей стенда.
    path = os.environ.get("UTI_ROUTER_KNOWN_HOSTS")
    if not path:
        return
    import paramiko
    try:
        hosts = paramiko.HostKeys(path)
        trusted = hosts.check(ip, transport.get_remote_server_key())
    except Exception:
        raise StepError("Не удалось проверить SSH-ключ роутера по known_hosts") from None
    if not trusted:
        raise StepError("SSH-ключ роутера отсутствует в known_hosts или не совпадает")


class Link:
    """SSH-соединение с роутером без интерактивного запроса пароля."""

    def __init__(self, ip, passwords, timeout=8):
        import paramiko
        self.ip = ip
        self.password_used = None
        sock = create_connection((ip, 22), timeout=timeout)
        self.t = paramiko.Transport(sock)
        self.t.banner_timeout = timeout
        try:
            self.t.start_client(timeout=timeout)
            _check_host_key(ip, self.t)
        except Exception:
            self.close()
            raise
        last = None
        for pwd in passwords:
            try:
                if pwd == "":
                    try:                                 # заводской OpenWrt: root без пароля
                        self.t.auth_none(USER)
                    except paramiko.BadAuthenticationType:
                        self.t.auth_password(USER, "")
                else:
                    self.t.auth_password(USER, pwd)
                if self.t.is_authenticated():
                    self.password_used = pwd
                    return
            except paramiko.AuthenticationException as e:
                last = e
            except paramiko.SSHException as e:            # обрыв посреди входа
                self.close()
                raise StepError(f"ssh {ip}: {e}") from None
        self.close()
        raise StepError(f"ssh {ip}: не подошёл ни один пароль root ({last or 'отказано'})")

    def run(self, cmd, data=None, timeout=60):
        """(код выхода, stdout, stderr). data — байты на stdin команды."""
        ch = self.t.open_session(timeout=10)
        ch.settimeout(timeout)
        ch.exec_command(cmd)
        if data is not None:
            for i in range(0, len(data), 32768):
                ch.sendall(data[i:i + 32768])
        ch.shutdown_write()
        out, err = bytearray(), bytearray()
        end = time.time() + timeout
        while True:
            if ch.recv_ready():
                out += ch.recv(65536)
            elif ch.recv_stderr_ready():
                err += ch.recv_stderr(65536)
            elif ch.exit_status_ready():
                break
            elif time.time() > end:
                ch.close()
                raise StepError(f"команда не завершилась за {timeout} с: {cmd}")
            else:
                time.sleep(0.05)
        while ch.recv_ready():
            out += ch.recv(65536)
        while ch.recv_stderr_ready():
            err += ch.recv_stderr(65536)
        code = ch.recv_exit_status()
        ch.close()
        return code, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")

    def close(self):
        try:
            self.t.close()
        except Exception:                                 # noqa: BLE001
            pass


class Reporter:
    """Получатель событий (окно переопределяет)."""

    def log(self, msg, kind="info"):           # info | event | ok | warn | error
        print(msg, flush=True)

    def stage(self, step, state):              # pending | active | done | error | skip
        pass

    def status(self, text, kind="info"):
        pass

    def progress(self, pct):
        pass

    def device_started(self, number):
        pass

    def device_finished(self, number, ok, seconds, info):
        pass

    def ask_after_error(self, number, step, error, stop):
        """Пауза после ошибки: интерфейс ждёт кнопку повтора; без интерфейса — завершить устройство."""
        return False

    def online(self, flash, done):             # что сейчас отвечает: заводской адрес / рабочий
        pass

    def sound(self, event):                    # connected | attention | ok | error
        pass


class Engine:
    """Поток настройки роутеров. connect — фабрика подключения (для тестов), по умолчанию Link."""
    POLL = 1.0

    def __init__(self, s: Settings, rep: Reporter, stop: threading.Event, password="", connect=None,
                 luci=None, is_open=None):
        self.s, self.rep, self.stop = s, rep, stop
        self.password = password
        self.connect = connect or (lambda ip, pwds: Link(ip, pwds))
        self.luci = luci or luci_status
        self.is_open = is_open or port_open
        self.backup = None

    def sleep(self, sec):
        if self.stop.wait(sec):
            raise Stopped()

    def flash_up(self):
        return self.is_open(self.s.flash_ip, 22)

    def done_up(self):
        return self.is_open(self.s.done_ip, 80) or self.is_open(self.s.done_ip, 22)

    def wait_until(self, cond, timeout=None, step=None):
        end = None if timeout is None else time.time() + timeout
        while True:
            if self.stop.is_set():
                raise Stopped()
            if cond():
                return True
            if end is not None and time.time() > end:
                return False
            self.sleep(step or self.POLL)

    def journal(self, info, ok):
        """Строка в «Настроенные роутеры.txt» (табуляция, открывается в Excel)."""
        path = os.path.join(data_dir(), "Настроенные роутеры.txt")
        new = not os.path.exists(path)
        try:
            with open(path, "a", encoding="utf-8-sig" if new else "utf-8") as f:
                if new:
                    f.write("Дата\tMAC\tМодель\tПрошивка\tРезультат\tПодробности\n")
                f.write("\t".join([datetime.now().strftime("%d.%m.%Y %H:%M:%S"), info.get("mac") or "—",
                                   info.get("model") or "—", info.get("fw") or "—",
                                   "УСПЕШНО" if ok else "ОШИБКА",
                                   (info.get("error") or info.get("note") or "").replace("\t", " ")]) + "\n")
        except OSError as e:
            self.rep.log(f"Журнал роутеров не записан: {e}", "warn")

    @staticmethod
    def _report_error(exc):
        try:
            from uti import errorreport
            errorreport.report(exc, section="router")
        except Exception:                               # noqa: BLE001 — отправка не влияет на повтор этапа
            pass

    def _stage(self, step, pct):
        self.cur = step
        self.rep.stage(step, "active")
        self.rep.progress(pct)
        self.rep.log(f"▶ {STEP_TITLES[step]}", "event")

    def _done(self, step):
        self.rep.stage(step, "done")

    def identify(self, link, info):
        _c, rel, _e = link.run("cat /etc/openwrt_release")
        rel = parse_release(rel)
        _c, model, _e = link.run("cat /tmp/sysinfo/model 2>/dev/null || uci -q get system.@system[0].hostname")
        _c, mac, _e = link.run("cat /sys/class/net/eth0/address")
        info.update(fw=fw_string(rel), model=model.strip() or "неизвестно", mac=mac.strip().upper())
        self.rep.log(f"Роутер: {info['model']}, MAC {info['mac'] or '—'}, прошивка {info['fw']}", "ok")
        if link.password_used:
            self.rep.log("Вход нашим паролем, не заводским — роутер уже настраивали, настройки зальются заново", "warn")
        if self.s.expected_fw and self.s.expected_fw.lower() not in info["fw"].lower():
            raise StepError(f"прошивка {info['fw']}, ожидается {self.s.expected_fw} — настройки из архива "
                            f"могут встать не полностью, роутер нужно перепрошить")

    def upload(self, link):
        b = self.backup
        self.rep.log(f"Заливка архива: {len(b.data) // 1024} КБ, {b.files} файлов"
                     + (f" (выкинуто {b.junk} временных файлов uci)" if b.junk else ""))
        code, _, _ = link.run("cat > /tmp/b.tar.gz", data=b.data, timeout=60)
        if code:
            raise StepError(f"архив не записан на роутер: код {code}")
        _, out, _ = link.run("md5sum /tmp/b.tar.gz")
        fields = out.split(maxsplit=1)
        if not fields or fields[0] != b.md5:
            raise StepError("архив на роутере повреждён: md5 не совпадает")
        self.rep.log("Архив на роутере, md5 совпадает", "ok")

    def restore(self, link):
        code, _, _ = link.run("sysupgrade -r /tmp/b.tar.gz", timeout=120)
        if code:
            raise StepError(f"sysupgrade -r: код {code}")
        link.run("rm -f /tmp/b.tar.gz; sync")
        self.rep.log("Настройки восстановлены", "ok")

    def reboot(self, link):
        link.run("(sleep 2; reboot) >/dev/null 2>&1 &")      # в фоне: команда завершается чисто
        link.close()
        self.rep.log("Перезагрузка…")
        # пока заводской адрес отвечает — роутер ещё не ушёл в перезагрузку (иначе залили бы его второй раз)
        if not self.wait_until(lambda: not self.flash_up(), 90):
            raise StepError(f"роутер не ушёл в перезагрузку: {self.s.flash_ip} всё ещё отвечает")
        self.rep.log("Можно переставить LAN-кабель в другой порт роутера", "event")
        self.rep.sound("attention")
        interval = max(1, int(self.s.reminder_interval))
        deadline = time.monotonic() + self.s.reboot_timeout
        next_reminder = time.monotonic() + interval
        while not self.done_up():
            if self.stop.is_set():
                raise Stopped()
            now = time.monotonic()
            if now >= deadline:
                raise StepError(f"после перезагрузки роутер не появился на {self.s.done_ip} за {self.s.reboot_timeout} с")
            if now >= next_reminder:
                self.rep.log("Напоминание: переставьте LAN-кабель в другой порт роутера", "event")
                self.rep.sound("attention")
                next_reminder = now + interval
            self.sleep(min(2, max(0.01, next_reminder - now), max(0.01, deadline - now)))
        self.rep.sound("connected")
        self.rep.log(f"Роутер на {self.s.done_ip}", "ok")

    def verify(self, info):
        """LuCI отвечает; вход root нашим паролем; адрес WAN; тот же роутер (MAC); /etc/config как в архиве."""
        s = self.s
        problems = []
        code = None
        for _ in range(30):                                 # веб-сервер поднимается чуть позже сети
            code = self.luci(s.done_ip)
            if code in LUCI_OK:
                break
            self.sleep(2)
        if code in LUCI_OK:
            self.rep.log(f"✔ Веб-интерфейс LuCI отвечает ({code})", "ok")
        else:
            problems.append(f"LuCI не отвечает ({code or 'нет ответа'})")
            self.rep.log(f"✖ Веб-интерфейс LuCI: {code or 'нет ответа'}", "error")
        if not self.password:
            raise StepError("не задан пароль root настроенного роутера — настройки не сверить (Настройки → Пароль)")
        link = None
        for attempt in range(10):                           # dropbear поднимается после веб-сервера не сразу
            try:
                link = self.connect(s.done_ip, [self.password])
                break
            except StepError as e:
                if "пароль" in str(e) or attempt == 9:
                    problems.append(f"вход root нашим паролем: {e}")
                    self.rep.log(f"✖ Вход root нашим паролем: {e}", "error")
                    break
                self.sleep(3)
        if link:
            try:
                self.rep.log("✔ Вход root нашим паролем", "ok")
                _c, wan, _e = link.run("uci -q get network.wan.ipaddr")
                if wan.strip() != s.done_ip:
                    problems.append(f"адрес WAN {wan.strip() or '—'}")
                    self.rep.log(f"✖ Адрес WAN: {wan.strip() or '—'} (должен быть {s.done_ip})", "error")
                _c, mac, _e = link.run("cat /sys/class/net/eth0/address")
                mac = mac.strip().upper()
                if info.get("mac") and mac and mac != info["mac"]:
                    problems.append(f"на {s.done_ip} другой роутер (MAC {mac}, настраивали {info['mac']})")
                    self.rep.log(f"✖ На {s.done_ip} другой роутер: MAC {mac}", "error")
                info.setdefault("mac", mac)
                _c, out, _e = link.run("md5sum /etc/config/*")
                bad, warn = compare_configs(self.backup.configs, parse_md5sum(out))
                if bad:
                    problems.append("не совпали настройки: " + ", ".join(bad))
                    self.rep.log("✖ Не совпали с архивом: " + ", ".join(bad), "error")
                else:
                    self.rep.log(f"✔ Настройки совпадают с архивом ({len(self.backup.configs) - len(warn)} "
                                 f"из {len(self.backup.configs)} файлов)", "ok")
                if warn:
                    info["note"] = "служебные файлы изменились: " + ", ".join(warn)
                    self.rep.log("Изменились после загрузки (не брак): " + ", ".join(warn), "warn")
            finally:
                link.close()
        if problems:
            raise StepError("; ".join(problems))

    def _attempt(self, configured, info, resume=None):
        """Пройти этапы, начиная с resume; после повтора уже успешные этапы не выполняются."""
        if configured:
            self.rep.log(f"Роутер уже на {self.s.done_ip} — только проверка", "event")
        else:
            link = None
            try:
                # Если перезагрузка всё же произошла, повторно командовать её не нужно.
                if resume != "verify" and (resume != "reboot" or not self.done_up()):
                    link = self.connect(self.s.flash_ip, ["", self.password] if self.password else [""])
                if resume is None or resume == "identify":
                    self._stage("identify", 5)
                    self.identify(link, info)
                    confirm = getattr(self.rep, "confirm_repeat", None)
                    if confirm and not confirm(info.get("mac"), self.stop.is_set):
                        self.stop.set()
                        raise Stopped()
                    self._done("identify")
                elif link is not None and info.get("mac"):
                    _, mac, _ = link.run("cat /sys/class/net/eth0/address")
                    if mac.strip().upper() != info["mac"]:
                        raise StepError("Подключён другой роутер. Верните исходный перед повтором этапа.")
                if resume in (None, "identify", "upload"):
                    self._stage("upload", 15)
                    self.upload(link)
                    self._done("upload")
                if resume in (None, "identify", "upload", "restore"):
                    self._stage("restore", 30)
                    self.restore(link)
                    self._done("restore")
                if resume in (None, "identify", "upload", "restore", "reboot"):
                    self._stage("reboot", 40)
                    if link is not None:
                        self.reboot(link)
                    else:
                        self.rep.log(f"Роутер уже на {self.s.done_ip}", "ok")
                    self._done("reboot")
            finally:
                if link is not None:
                    link.close()
        self._stage("verify", 85)
        self.verify(info)
        self._done("verify")
        self.rep.progress(100)
        self.rep.log("Роутер настроен и проверен" if not configured else "Роутер проверен: всё в порядке", "ok")

    def run_device(self, number, configured):
        """configured — роутер уже на рабочем адресе (заливать нечего, только проверка)."""
        info, t0 = {}, time.time()
        self.cur = None
        self.rep.device_started(number)
        for st, _t in STEPS:
            self.rep.stage(st, "done" if st == "wait" else ("skip" if configured and st != "verify" else "pending"))
        resume = None
        while True:
            try:
                self._attempt(configured, info, resume)
                ok = True
            except Stopped:
                raise
            except StepError as e:
                ok, info["error"] = False, str(e)
                self._report_error(e)
            except Exception as e:                          # noqa: BLE001 — обрыв связи и пр.
                ok, info["error"] = False, f"{type(e).__name__}: {e}"
                self._report_error(e)
            if ok:
                break
            if self.cur:
                self.rep.stage(self.cur, "error")
            self.rep.log(f"Ошибка на этапе «{STEP_TITLES.get(self.cur, self.cur)}»: {info['error']}", "error")
            self.rep.sound("error")
            self.rep.status("Пауза — исправьте причину и повторите этап", "error")
            if not self.rep.ask_after_error(number, self.cur, info["error"], self.stop):
                break
            if self.stop.is_set():
                raise Stopped()
            resume = self.cur
            info.pop("error", None)
            self.rep.log(f"Повтор этапа «{STEP_TITLES.get(resume, resume)}»", "event")
        self.journal(info, ok)
        if ok:
            self.rep.sound("ok")
        self.rep.device_finished(number, ok, time.time() - t0, info)
        return ok, info

    def run(self, check_only=False):
        s = self.s
        try:
            self.backup = load_backup(s.backup)
            self.rep.log(f"Архив {os.path.basename(s.backup)}: {self.backup.files} файлов, "
                         f"сверяются {len(self.backup.configs)} файлов /etc/config"
                         + (f", выкинуто {self.backup.junk} временных .uci-*" if self.backup.junk else ""), "ok")
            for p in network_problems(s):
                self.rep.log(p, "warn")
            number = 0
            while not self.stop.is_set():
                self.rep.status("Подключите роутер" if not check_only else f"Ожидание роутера на {s.done_ip}")
                self.rep.progress(0)
                for st, _t in STEPS:
                    self.rep.stage(st, "active" if st == "wait" else "pending")
                self.rep.log(f"Ожидание роутера: новый — {s.flash_ip}, настроенный — {s.done_ip}"
                             if not check_only else f"Ожидание роутера на {s.done_ip}", "event")
                found = {}

                def seen():
                    f = False if check_only else self.flash_up()
                    d = False if f else self.done_up()
                    self.rep.online(f, d)
                    found.update(flash=f, done=d)
                    return f or d

                self.wait_until(seen)
                with holding(s.flash_ip if found["flash"] else s.done_ip):     # до отключения — только его карта
                    self.rep.sound("connected")
                    if found["flash"]:
                        self.sleep(3)                           # ssh поднимается чуть позже порта
                    number += 1
                    self.rep.status("Настройка роутера" if found["flash"] else "Проверка роутера")
                    ok, _info = self.run_device(number, configured=not found["flash"])
                    self.rep.status("Готово — отключите роутер" if ok else "Ошибка — отключите роутер",
                                    "ok" if ok else "error")
                    if not s.continuous or check_only:
                        break
                    self.rep.log("Отключите роутер и подключите следующий", "event")
                    self.wait_until(lambda: not self.flash_up() and not self.done_up(), None, 2)
                    self.rep.online(False, False)
        except Stopped:
            self.rep.log("Остановлено оператором", "warn")
        except StepError as e:
            self.rep.log(str(e), "error")
            self.rep.status("Проверьте настройки", "error")
            return
        self.rep.status("Остановлено" if self.stop.is_set() else "Готов к работе")
