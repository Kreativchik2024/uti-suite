"""Этапы прошивки модуля связи — по инструкции «Прошивка воздушных модулей связи».

Каждый этап — функция step_<имя>(ctx). Контекст держит текущий адрес модуля (он меняется на этапе network).
check(ctx) — только чтение: сравнивает модуль с целевыми параметрами.
"""

import hashlib
import json
import math
import os
import re
import time
import zipfile
from dataclasses import dataclass, field

from .api import Node, NodeError, is_stock, license_info, licensed

STEP_ORDER = ["info", "license", "rf", "calib", "network", "lan", "import", "uart", "power", "topology", "verify"]
STEP_TITLES = {
    "info": "Чтение модуля (S/N, версия)",
    "license": "Лицензия",
    "rf": "RF Measurement (частота, аттенюация, TCFI)",
    "calib": "RF Power Calibration (мощность, диапазон)",
    "network": "Сеть: имя, ID, IP",
    "lan": "DHCP выкл., Data Cache",
    "import": "Импорт настроек (Update All Nodes)",
    "uart": "UART0/UART1 — Tcp Server",
    "power": "Мощность антенн",
    "topology": "Топология (связь с другими узлами)",
    "verify": "Итоговая проверка",
}

SETTLE_SCALE = 1.0       # тесты уменьшают паузы после записи
IMPORT_TRIES = 3          # импорт .msconf: модуль иногда рвёт соединение — проверка по факту и повтор
IMPORT_RESET_ROUNDS = 2   # после IMPORT_TRIES неудач — перезагрузка модуля и ещё один заход
IMPORT_SETTLE = 20        # после обрыва — столько секунд проверяем, не применилась ли запись, прежде чем повторять
UART_TCP_SERVER = 2      # web UI: GPS 0, UDP 1, Tcp Server 2, Tcp Client 3, Management 4 ...


# Параметры прошивки — ТОЛЬКО с сайта («Профиль модулей связи»), в коде и в manet_settings.json их нет.
# Пока профиль не получен, они None и прошивка не запускается (profile.missing).
PROFILE_TARGET_KEYS = ("factory_ip", "net_prefix", "nw_mask", "rf_freq_mhz", "rf_atten", "min_atten", "tfci",
                       "power_max_mw", "freq_min_mhz", "freq_max_mhz", "cal_atten", "dhcp_server", "data_cache",
                       "uart0_port", "uart1_port", "final_power_mw", "test_power_mw", "test_power_hold",
                       "stock_max_nodes", "topology_first_wait", "topology_wait", "topology_reboots")
PROFILE_GUI_KEYS = ("blocked",)            # в настройках окна, тоже только с сайта
# с сайта, но прошивку не блокируют: label_freq (нет — наклейка не печатается); msconf_global больше не нужен
PROFILE_OPTIONAL_KEYS = ("label_freq", "msconf_global")


@dataclass
class Target:
    """Целевые параметры. Значения прошивки (PROFILE_TARGET_KEYS) — только из профиля сайта."""
    factory_ip: str | None = None
    net_prefix: str | None = None          # итоговый адрес: <net_prefix>.<номер узла>
    nw_mask: str | None = None
    # RF Measurement
    rf_freq_mhz: float | None = None
    rf_atten: int | None = None            # TX1/TX2 RF Attenuation
    min_atten: int | None = None           # Minimum Attenuation Value
    tfci: int | None = None
    # RF Power Calibration
    power_max_mw: int | None = None
    freq_min_mhz: float | None = None
    freq_max_mhz: float | None = None
    cal_atten: int | None = None           # RF Attenuation (TX1, TX2) при максимальной мощности
    # сеть / прочее
    dhcp_server: bool | None = None
    data_cache: int | None = None
    uart0_port: int | None = None
    uart1_port: int | None = None
    final_power_mw: float | None = None    # итоговая мощность каждой антенны
    test_power_mw: float | None = None     # проверка: каждая антенна по очереди на эту мощность…
    test_power_hold: float | None = None   # …на столько секунд (0 — без проверки), затем обратно на final_power_mw
    # файлы
    license_files: list = field(default_factory=list)   # по порядку: новая, если не встала — старее
    # откуда брать лицензии: local — папка license_files; server — хранилище на сервере (копия в lic_cache)
    license_source: str = "local"
    lic_host: str = ""                     # пусто — сайт учёта; иначе SFTP-сервер или путь к общей папке
    lic_port: int = 22
    lic_user: str = ""
    lic_password: str = ""
    lic_dir: str = "manet_licenses"        # папка в домашней папке пользователя на сервере
    lic_cache: str = ""                    # куда скачивается копия (ставит программа)
    stock_max_nodes: int | None = None     # лицензия с таким числом узлов и меньше — стоковая, ставим нашу
    # сайт учёта: после прошивки модуль записывается во вкладку «Модуль связи»
    site_enabled: bool = True
    site_url: str = ""                      # пусто — взять из Camera Flasher (тот же сайт и ключ станции)
    site_key: str = ""
    site_operator: str = ""                 # последний вошедший оператор (ПИН не хранится)
    license_force: bool = True             # ставить подходящую лицензию всегда, даже если уже стоит не стоковая
    msconf: str = ""
    # Сайт присылает это поле, но configGlobal нельзя передавать модулю:
    # при рассылке соседним узлам он может получить HTTP 503 и не применить настройки.
    msconf_global: bool | None = None
    # проверки
    topology_first_wait: int | None = None  # до перезагрузки: новые параметры сети действуют только после неё
    topology_wait: int | None = None       # после перезагрузки (или если перезагрузки выключены)
    topology_reboots: int | None = None    # других узлов не видно за topology_wait — перезагрузить модуль и ждать снова
    reboot_timeout: int = 240
    # печать наклейки
    label_print_enabled: bool = True       # печатать наклейку на термопринтере (снять, если принтера нет)
    label_freq: str | None = None          # строка диапазона частот на наклейке — только с сайта
    label_feed_mm: int = 6                 # протяжка термопринтера после печати наклейки, мм

    def license_dirs(self):
        """Папки, где искать .dat/.xlsx: локальная или скачанная с сервера копия."""
        if self.license_source == "server":
            return [self.lic_cache] if self.lic_cache else []
        return list(self.license_files)

    def power_max_dbm(self):
        return mw_to_dbm(self.power_max_mw)

    def final_atten(self):
        """Аттенюация для итоговой мощности: P(dBm) = powerMax + powerMaxAtten - atten (формула web UI)."""
        return self.power_max_dbm() + self.cal_atten - round(mw_to_dbm(self.final_power_mw))


# Таблица RF Power Calibration (dBm -> мВт); для остальных — round(10*log10(мВт))
DBM_TO_MW = {0: 1, 3: 2, 6: 4, 7: 5, 8: 6, 9: 8, 10: 10, 11: 13, 12: 16, 13: 20, 14: 25, 15: 32, 16: 40, 17: 50,
             18: 65, 19: 80, 20: 100, 21: 128, 22: 160, 23: 200}


def mw_to_dbm(mw):
    for k, v in DBM_TO_MW.items():
        if v == mw:
            return k
    return int(round(math.log10(mw) * 10))


def node_ip(t: Target, number):
    return f"{t.net_prefix}.{number}"


def missing_profile(t, gui=None):
    """Параметры прошивки, которых нет (профиль с сайта не получен или на сайте не заполнены)."""
    miss = [k for k in PROFILE_TARGET_KEYS if getattr(t, k, None) is None]
    if gui is not None:
        miss += [k for k in PROFILE_GUI_KEYS if gui.get(k) is None]
    return miss


NO_PROFILE = ("нет параметров прошивки с сайта ({}) — заполните «Профиль модулей связи» на сайте "
              "и проверьте связь с сайтом (параметры в программе не хранятся)")


class Context:
    def __init__(self, target: Target, number=None, ip=None, log=print, stop=None):
        miss = missing_profile(target)
        if miss:
            raise StepError(NO_PROFILE.format(", ".join(miss)))
        self.t = target
        self.number = number
        self.node = Node(ip or target.factory_ip)
        self.log = log
        self.stop = stop or (lambda: False)
        self.info = {}                       # S/N, версия — для отчёта

    @property
    def ip(self):
        return self.node.ip

    def switch(self, ip):
        self.node = Node(ip)

    def settle(self, pause=3):
        """После записи: если модуль ушёл в перезагрузку — дождаться."""
        time.sleep(pause * SETTLE_SCALE)
        if not self.node.alive(2):
            self.log(f"   модуль перезагружается, ждём {self.ip}…")
            sec = self.node.wait_up(self.t.reboot_timeout, self.stop)
            self.log(f"   снова на связи через {sec:.0f} c")


class StepError(RuntimeError):
    pass


def need(cond, msg):
    if not cond:
        raise StepError(msg)


# ---------------- этапы ----------------

def step_info(ctx):
    di = ctx.node.device_info()
    li = license_info(di)
    ctx.info.update(sn=di.get("deviceSn", ""), version=di.get("version", "").strip(), type=di.get("deviceType", ""),
                    licensed=licensed(di, ctx.t.stock_max_nodes), license_time=li.get("time", ""))
    ctx.log(f"   S/N {ctx.info['sn']}, {ctx.info['type']}, ПО {ctx.info['version']}")
    ctx.log(f"   лицензия: {'наша' if ctx.info['licensed'] else ('стоковая' if is_stock(di, ctx.t.stock_max_nodes) else 'НЕТ')}"
            + (f" (от {li.get('time')}, узлов {li.get('maxNodeNum')})" if li else ""))


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # относительные пути — от папки программы


def resolve(path):
    return path if not path or os.path.isabs(path) else os.path.join(BASE_DIR, path)


def file_md5(path):
    try:
        with open(path, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()
    except OSError:
        return path


def license_paths(items, unique=True):
    """Файлы и папки по порядку; из папки (со всеми вложенными) — все .dat, самые новые первыми.
    unique — одинаковые по содержимому копии один раз."""
    out = []
    for p in filter(None, map(resolve, items or [])):
        if os.path.isdir(p):
            dats = [os.path.join(r, f) for r, _, fs in os.walk(p) for f in fs if f.lower().endswith(".dat")]
            out += sorted(dats, key=os.path.getmtime, reverse=True)
        else:
            out.append(p)
    out = list(dict.fromkeys(out))
    if not unique:
        return out
    seen = set()
    return [p for p in out if not (file_md5(p) in seen or seen.add(file_md5(p)))]


SN_RE = re.compile(r"\b[0-9a-fA-F]{32}\b")


def xlsx_serials(path):
    """Серийники (32 hex, как deviceSn модуля) из таблицы .xlsx — без openpyxl: xlsx это zip с XML."""
    with zipfile.ZipFile(path) as z:
        text = "".join(z.read(n).decode("utf-8", "replace") for n in z.namelist()
                       if n.startswith("xl/") and n.endswith(".xml"))
    return {s.lower() for s in SN_RE.findall(text)}


def _dir_serials(d, cache):
    if d not in cache:
        serials, lists = set(), []
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if f.lower().endswith(".xlsx") and not f.startswith("~$"):
                try:
                    serials |= xlsx_serials(os.path.join(d, f))
                    lists.append(f)
                except (OSError, zipfile.BadZipFile, KeyError):
                    pass
        cache[d] = (serials, lists)
    return cache[d]


def license_candidates(items, sn):
    """[(файл .dat, подходит: True/False/None, пояснение)]. Список серийников — .xlsx в той же папке, что и .dat:
    True — S/N есть в списке, False — нет, None — списка рядом нет (проверить нечем).
    Одинаковые по содержимому .dat в разных папках — одна лицензия: их списки серийников объединяются."""
    sn = (sn or "").lower()
    cache, groups = {}, {}
    for dat in license_paths(items, unique=False):
        groups.setdefault(file_md5(dat), []).append(dat)
    out = []
    for paths in groups.values():
        serials, lists = set(), []
        for dat in paths:
            sr, ls = _dir_serials(os.path.dirname(dat), cache)
            serials |= sr
            lists += [x for x in ls if x not in lists]
        dat = paths[0]
        if not lists:
            out.append((dat, None, "рядом нет таблицы серийников"))
        elif sn in serials:
            where = next(p for p in paths if sn in _dir_serials(os.path.dirname(p), cache)[0])
            out.append((where, True, f"S/N есть в {', '.join(lists)}"))
        else:
            out.append((dat, False, f"S/N нет в {', '.join(lists)} ({len(serials)} номеров)"))
    return out


def step_license(ctx, force=False):
    di = ctx.node.device_info()
    have = licensed(di, ctx.t.stock_max_nodes)
    if have and not (force or ctx.t.license_force):
        ctx.log("   наша лицензия уже установлена — пропуск")
        return
    sn = di.get("deviceSn", "")
    cands = license_candidates(ctx.t.license_dirs(), sn)
    for dat, fits, why in cands:
        ctx.log(f"   {os.path.basename(dat)}: {why}", "ok" if fits else ("warn" if fits is None else "info"))
    files = [c[0] for c in cands if c[1]] or [c[0] for c in cands if c[1] is None]
    if have and not any(c[1] for c in cands):
        # принудительно ставить нечего (своей лицензии в папке нет), но полная на модуле уже есть
        ctx.log("   подходящей лицензии в папке нет — оставляем установленную (не стоковую)", "warn")
        return
    need(cands, f"нет файлов лицензии (.dat) в {ctx.t.license_dirs()}"
                + (" — хранилище на сервере пустое или не скачано" if ctx.t.license_source == "server" else ""))
    if have:
        ctx.log("   принудительная установка (лицензия на модуле уже не стоковая)")
    need(files, f"S/N модуля {sn} нет ни в одном списке серийников — подходящей лицензии нет, "
                f"загрузка не выполнялась")
    if not any(c[1] for c in cands):
        ctx.log("   подходящей по списку нет — пробуем лицензии без списка серийников", "warn")
    if not ctx.node.upload_port_open():
        if have:
            # 2026-11-20: наша лицензия уже встала, а служба загрузки после неё выключилась — не зацикливаться
            ctx.log("   служба загрузки модуля (порт 8080) не отвечает, а наша лицензия уже установлена — "
                    "оставляем её", "warn")
            return
        ctx.log("   служба загрузки модуля (порт 8080) не отвечает — перезагружаю модуль…", "warn")
        ctx.node.reboot()
        ctx.node.wait_up(ctx.t.reboot_timeout, ctx.stop)
        for _ in range(15):                     # служба загрузки поднимается чуть позже веб-интерфейса
            if ctx.node.upload_port_open() or ctx.stop():
                break
            time.sleep(2)
        need(ctx.node.upload_port_open(), "служба загрузки модуля (порт 8080) не отвечает и после перезагрузки")
    last = None
    for path in files:
        need(os.path.isfile(path), f"нет файла лицензии: {path}")
        ctx.log(f"   загрузка {os.path.basename(path)}…")
        try:
            ctx.node.upload(path)
            ctx.node.apply_license()
        except NodeError as e:
            last = e
            ctx.log(f"   не встала: {e} — пробуем следующую", "warn")
            continue
        ctx.log("   принята, модуль перезагружается…")
        ctx.node.wait_down(30)
        ctx.node.wait_up(ctx.t.reboot_timeout, ctx.stop)
        if licensed(ctx.node.device_info(), ctx.t.stock_max_nodes):
            ctx.log("   лицензия установлена", "ok")
            return
        last = f"после перезагрузки лицензия всё ещё стоковая или без S/N ({os.path.basename(path)})"
        ctx.log(f"   {last}", "warn")
    raise StepError(f"лицензия не установилась: {last}")


def step_rf(ctx):
    """Как RF Measurement → Apply: частота добавляется в список и выбирается, аттенюация, мин. аттенюация, TFCI."""
    t = ctx.t
    cfg = ctx.node.config()
    need(t.rf_atten >= t.min_atten, "аттенюация меньше минимальной")
    hz = int(t.rf_freq_mhz * 1_000_000)
    freqs = list(cfg.get("freqList") or [])
    if hz not in freqs:
        if len(freqs) < 256:
            freqs.append(hz)
        else:
            freqs[-1] = hz
    data = {"freqList": freqs, "freqDefault": freqs.index(hz), "freqMode": "single",
            "pwAtten1": t.rf_atten, "pwAtten2": t.rf_atten, "minPwAtten": t.min_atten, "txPowerTestTfci": t.tfci}
    if "span" in cfg:
        data["span"] = cfg["span"]
    ctx.node.set_config(data)
    ctx.settle()
    adv = ctx.node.config_advanced()
    if adv.get("minPwAtten") != t.min_atten:      # на части прошивок поле только в configadvanced
        ctx.node.set_config_advanced({"minPwAtten": t.min_atten})
        ctx.settle()
    cfg, adv = ctx.node.config(), ctx.node.config_advanced()
    cur = cfg["freqList"][cfg.get("freqDefault", 0)] if cfg.get("freqList") else None
    need(cur == hz, f"частота не применилась: {cur}")
    need(cfg.get("pwAtten1") == t.rf_atten and cfg.get("pwAtten2") == t.rf_atten,
         f"аттенюация TX1/TX2 {cfg.get('pwAtten1')}/{cfg.get('pwAtten2')}")
    need(adv.get("minPwAtten", cfg.get("minPwAtten")) == t.min_atten, "минимальная аттенюация не применилась")
    ctx.log(f"   частота {t.rf_freq_mhz:g} МГц, TX1/TX2 {t.rf_atten} dB, мин. {t.min_atten} dB, "
            f"TCFI {t.tfci} (сейчас {adv.get('txPowerTestTfci')})", "ok")


def step_calib(ctx):
    """Как RF Power Calibration → Apply (POST /deviceinfo)."""
    t = ctx.t
    di = ctx.node.device_info()
    ver = di.get("version", "")
    need(ver[:4] not in ("2.6.", "2.5.", "2.4.", "2.3.", "2.2.", "2.1.", "2.0."),
         f"версия {ver.strip()} не поддерживает калибровку")
    need(t.freq_min_mhz <= t.freq_max_mhz, "начальная частота больше конечной")
    data = {"freqMax": int(t.freq_max_mhz * 1_000_000), "freqMin": int(t.freq_min_mhz * 1_000_000),
            "powerMaxAtten": t.cal_atten, "powerMaxAtten2": t.cal_atten, "powerMax": t.power_max_dbm(),
            "supplementaryFreqBands": []}
    if "freqOffsetRatio" in di:
        data["freqOffsetRatio"] = di["freqOffsetRatio"]
    ctx.node.set_device_info(data)
    ctx.settle()
    di = ctx.node.device_info()
    bad = [k for k in ("freqMax", "freqMin", "powerMaxAtten", "powerMaxAtten2", "powerMax") if di.get(k) != data[k]]
    need(not bad, "калибровка не применилась: " + ", ".join(f"{k}={di.get(k)} (нужно {data[k]})" for k in bad))
    ctx.log(f"   мощность {t.power_max_mw} мВт ({data['powerMax']} dBm), {t.freq_min_mhz:g}–{t.freq_max_mhz:g} МГц, "
            f"аттенюация {t.cal_atten}/{t.cal_atten} dB", "ok")


def step_network(ctx):
    """Network: Node Name node<N>, Node ID <N>, IP <prefix>.<N> (web UI шлёт это одним запросом, модуль
    перезагружается ~60 c). По инструкции — два захода (ID, затем IP), результат тот же."""
    if ctx.number is None:
        raise StepError("не задан номер узла (1…254)")
    n = int(ctx.number)
    need(1 <= n <= 254, "номер узла должен быть 1…254")
    new_ip = node_ip(ctx.t, n)
    cfg = ctx.node.config()
    if cfg.get("id") == n and cfg.get("name") == f"node{n}" and cfg.get("ip") == new_ip:
        ctx.log("   уже настроено — пропуск")
        return
    data = {"id": int(n), "name": f"node{n}", "ip": new_ip, "nwMask": ctx.t.nw_mask,
            "gateway": cfg.get("gateway", ""), "dnsServer": cfg.get("dnsServer", "")}
    ctx.node.set_config(data)
    ctx.log(f"   записано: node{n}, ID {n}, IP {new_ip}; модуль перезагружается…")
    old = ctx.node
    old.wait_down(40)
    ctx.switch(new_ip)
    sec = ctx.node.wait_up(ctx.t.reboot_timeout, ctx.stop)
    ctx.log(f"   на связи по {new_ip} через {sec:.0f} c")
    cfg = ctx.node.config()
    need(cfg.get("id") == n and cfg.get("name") == f"node{n}" and cfg.get("ip") == new_ip,
         f"сеть не применилась: id {cfg.get('id')}, name {cfg.get('name')}, ip {cfg.get('ip')}")
    ctx.log(f"   {cfg['name']}, ID {cfg['id']}, IP {cfg['ip']}", "ok")


def step_lan(ctx):
    ctx.node.set_config({"dhcpServerEnable": ctx.t.dhcp_server, "dataCache": ctx.t.data_cache})
    ctx.settle()
    cfg = ctx.node.config()
    need(cfg.get("dhcpServerEnable") == ctx.t.dhcp_server, "DHCP-сервер не выключился")
    need(cfg.get("dataCache") == ctx.t.data_cache, f"Data Cache = {cfg.get('dataCache')}")
    ctx.log(f"   DHCP-сервер {'вкл' if ctx.t.dhcp_server else 'выкл'}, Data Cache {ctx.t.data_cache} мс", "ok")


def read_msconf_text(path):
    """Текст .msconf. Копия с сайта хранится зашифрованной (DPAPI) — расшифровывается только в памяти."""
    from . import secrets
    with open(path, encoding="utf-8-sig") as f:
        raw = f.read()
    if raw.startswith(secrets.PREFIX):
        text, _ = secrets.unprotect(raw.strip())
        need(text, f"{os.path.basename(path)}: не расшифровывается (скопирован с другого ПК?) — скачайте профиль заново")
        return text.lstrip("﻿")
    return raw


def load_msconf(path):
    try:
        js = json.loads(read_msconf_text(path))
    except ValueError:
        raise StepError(f"{os.path.basename(path)}: не JSON") from None
    need(isinstance(js.get("uniformityParam"), dict), f"{os.path.basename(path)}: нет uniformityParam")
    return js


def step_import(ctx):
    """Update All Nodes → Import: файл .msconf {version, uniformityParam} → POST /config — только в этот модуль.

    configGlobal не отправляется никогда (см. Target.msconf_global): прошивается лишь подключённый к стенду модуль.
    """
    need(ctx.t.msconf and os.path.isfile(resolve(ctx.t.msconf)), f"нет файла настроек: {ctx.t.msconf or '(не указан)'}")
    js = load_msconf(resolve(ctx.t.msconf))
    ver = ctx.node.version()
    need(js.get("version", "").strip() == ver,
         f"версия в файле {js.get('version', '').strip()!r} ≠ версия модуля {ver!r} (web UI так тоже не импортирует)")
    data = dict(js["uniformityParam"])
    data.pop("configGlobal", None)            # и если вдруг есть в самом файле
    diff = []
    for rnd in range(1, IMPORT_RESET_ROUNDS + 1):
        for attempt in range(1, IMPORT_TRIES + 1):
            dropped = False
            try:
                ctx.node.set_config(data)
            except NodeError as e:
                # модуль рвёт соединение, не ответив (2026-11-19: 1–2 раза подряд) — проверяем по факту,
                # и не сразу: запись могла примениться с задержкой; лишний повтор = лишний перезапуск радио
                dropped = True
                ctx.log(f"   связь оборвалась при записи ({e}) — ждём до {IMPORT_SETTLE * SETTLE_SCALE:g} c, применится ли", "warn")
            until = time.time() + (IMPORT_SETTLE * SETTLE_SCALE if dropped else 0)
            while True:
                try:
                    ctx.settle(5 if not dropped else 2)
                    diff = compare(js["uniformityParam"], ctx.node.config())
                except NodeError as e:
                    diff = [str(e)]
                if not diff or time.time() >= until or ctx.stop():
                    break
            if not diff:
                if dropped:
                    ctx.log("   применилось, несмотря на обрыв")
                break
            if attempt < IMPORT_TRIES:
                ctx.log(f"   не применилось ({'; '.join(diff[:3])}) — повтор {attempt + 1}/{IMPORT_TRIES}", "warn")
        if not diff or ctx.stop() or rnd == IMPORT_RESET_ROUNDS:
            break
        # 3 неудачи подряд — модуль «залип»: перезагружаем (/reset, настройки сохраняются) и пробуем заново
        ctx.log(f"   {IMPORT_TRIES} попытки не применились ({'; '.join(diff[:3])}) — перезагрузка модуля и повтор", "warn")
        try:
            ctx.node.reboot()
        except NodeError as e:
            ctx.log(f"   перезагрузка: {e} — ждём модуль", "warn")
        sec = ctx.node.wait_up(ctx.t.reboot_timeout, ctx.stop)
        ctx.log(f"   модуль снова на связи через {sec:.0f} c — применяем параметры заново")
    need(not diff, "после импорта отличаются: " + "; ".join(diff[:6]))
    ctx.log(f"   импортировано {len(js['uniformityParam'])} параметров, всё совпадает", "ok")


def step_uart(ctx):
    t = ctx.t
    data = {"uartMode0": UART_TCP_SERVER, "uartPort0": t.uart0_port, "uartMode1": UART_TCP_SERVER, "uartPort1": t.uart1_port}
    ctx.node.set_config(data)
    ctx.settle()
    diff = compare(data, ctx.node.config())
    need(not diff, "UART: " + "; ".join(diff))
    ctx.log(f"   UART0 Tcp Server :{t.uart0_port}, UART1 Tcp Server :{t.uart1_port}", "ok")


def _atten_for(di, t, mw):
    """Аттенюация для мощности mw: P(dBm) = powerMax + powerMaxAtten - atten (формула web UI)."""
    return di.get("powerMax", t.power_max_dbm()) + di.get("powerMaxAtten", t.cal_atten) - round(mw_to_dbm(mw))


def _set_both(ctx, atten):
    """Обе антенны одним запросом, с проверкой по факту."""
    ctx.node.set_config({"pwAtten1": atten, "pwAtten2": atten})
    ctx.settle(2)
    cfg = ctx.node.config()
    need(cfg.get("pwAtten1") == atten and cfg.get("pwAtten2") == atten,
         f"аттенюация антенн {cfg.get('pwAtten1')}/{cfg.get('pwAtten2')}, нужно {atten}")


def step_power(ctx):
    """Wireless Settings: обе антенны СРАЗУ на test_power_mw на test_power_hold c, затем обе
    на final_power_mw. При ошибке/стопе антенны всё равно возвращаются на final_power_mw."""
    t = ctx.t
    di = ctx.node.device_info()
    low = _atten_for(di, t, t.final_power_mw)
    high = _atten_for(di, t, t.test_power_mw)
    need(low == t.rf_atten,
         f"{t.final_power_mw:g} мВт при калибровке модуля {di.get('powerMaxAtten')} — аттенюация {low}, а RF Measurement "
         f"требует {t.rf_atten}: калибровка модуля/настроек неверна (нужно {t.cal_atten}), мощность не записана")
    need(high >= ctx.node.config_advanced().get("minPwAtten", 0),
         f"{power_text(di, high)} требует аттенюацию {high} — меньше минимальной")
    if t.test_power_hold > 0:
        try:
            _set_both(ctx, high)
            ctx.log(f"   антенны 1 и 2: {power_text(di, high)} (аттенюация {high} dB), держим {t.test_power_hold:g} c…")
            end = time.time() + t.test_power_hold
            while time.time() < end:
                if ctx.stop():
                    raise StepError("остановлено")
                time.sleep(min(0.5, max(0.0, end - time.time())))
        finally:
            try:
                ctx.node.set_config({"pwAtten1": low, "pwAtten2": low})   # вернуть на малую мощность в любом случае
            except NodeError:
                pass
    _set_both(ctx, low)
    ctx.log(f"   антенны 1 и 2: {power_text(di, low)} (аттенюация {low} dB)", "ok")


def power_text(di, atten):
    p = (di.get("powerMax", 0) + di.get("powerMaxAtten", 0) - atten)
    mw = 10 ** (p / 10)
    return f"{mw / 1000:.3g} Вт" if mw >= 1000 else f"{mw:.3g} мВт"


def topology(st):
    """Список (id, ip, к_нам, от_нас) для всех чужих узлов. linkQuality — матрица по порядку nodeInfos."""
    nodes = st.get("nodeInfos") or []
    lq = st.get("linkQuality") or []
    self_id = st.get("selfId")
    me = next((i for i, n in enumerate(nodes) if n.get("id") == self_id), None)
    out = []
    for i, n in enumerate(nodes):
        if i == me:
            continue
        if me is None:                       # себя в списке нет — качество связи не определить
            out.append((n.get("id"), n.get("ip"), None, None))
            continue
        try:
            a, b = lq[me][i], lq[i][me]
        except (IndexError, TypeError):
            a = b = None
        out.append((n.get("id"), n.get("ip"), a, b))
    return out


CHECK_NODES_WAIT = 10     # «Проверить»: сколько ждать другие узлы, c (до перезагрузки и после неё)


def check_links(ctx, wait=None):
    """Топология при проверке модуля → (True/False, подробности).
    Норма — модуль видит хотя бы один другой узел с двусторонней связью (зашифрованная пара видит только друг
    друга: 2 узла). Виден только он сам — перезагрузка (/reset, настройки сохраняются) и ещё одна попытка;
    снова один — брак."""
    wait = CHECK_NODES_WAIT if wait is None else wait

    def look():
        end = time.time() + wait
        while True:
            st = ctx.node.status()
            links = topology(st)
            if any(link_ok(x[2]) and link_ok(x[3]) for x in links) or ctx.stop() or time.time() >= end:
                return st, links
            time.sleep(min(1, max(0.05, end - time.time())))

    def result(st, links, note=""):
        good = any(link_ok(x[2]) and link_ok(x[3]) for x in links)
        return good, (f"узлов {st.get('nodeNumber')}: " + ", ".join(f"{x[0]}({x[2]}/{x[3]})" for x in links)
                      + ("" if good else " — нет двусторонней связи") + note)

    ctx.log(f"топология: жду другие узлы до {wait} c…", "info")
    st, links = look()
    if links:
        return result(st, links)
    if ctx.stop():
        return None, "проверка остановлена"
    ctx.log(f"топология: за {wait} c виден только сам модуль — перезагружаю и проверяю ещё раз (около минуты)…", "warn")
    try:
        ctx.node.reboot()
        sec = ctx.node.wait_up(ctx.t.reboot_timeout, ctx.stop)
        ctx.log(f"топология: модуль снова на связи через {sec:.0f} c, жду другие узлы до {wait} c…", "info")
        st, links = look()
    except NodeError as e:
        return False, f"БРАК: виден только сам модуль, перезагрузка не удалась ({e})"
    if links:
        return result(st, links, " (появились после перезагрузки)")
    return False, "БРАК: виден только сам модуль (1 узел), перезагрузка не помогла"


def link_ok(q):
    return isinstance(q, (int, float)) and q > 0


def step_topology(ctx):
    """Ждём двустороннюю связь с другим узлом. Если не видно НИ ОДНОГО узла — перезагрузка модуля
    (GET /reset, настройки сохраняются) и снова ожидание, до topology_reboots раз.
    До первой перезагрузки ждём коротко (topology_first_wait): 2026-11-19 узлы ни разу не появлялись без
    перезагрузки после импорта (имя сети / режим частот), а после неё — через ~10 c."""
    reboots = 0
    while True:
        t0 = time.time()
        wait = ctx.t.topology_first_wait if reboots < ctx.t.topology_reboots else ctx.t.topology_wait
        while True:
            st = ctx.node.status()
            links = topology(st)
            good = [l for l in links if link_ok(l[2]) and link_ok(l[3])]
            if good:
                for nid, ip, a, b in links:
                    ctx.log(f"   узел {nid} ({ip}): связь {a} / {b}", "ok" if link_ok(a) and link_ok(b) else "warn")
                return
            if ctx.stop():
                raise StepError("остановлено")
            if time.time() - t0 > wait:
                break
            time.sleep(3)
        if links:
            raise StepError(f"нет двусторонней связи ни с одним узлом: {links}")
        if reboots >= ctx.t.topology_reboots:
            raise StepError("других узлов не видно"
                            + (f" и после перезагрузки ({reboots})" if reboots else "")
                            + " — включён ли второй модуль?")
        reboots += 1
        ctx.log(f"   за {wait} c других узлов не видно — перезагружаю модуль ({reboots}/{ctx.t.topology_reboots})…",
                "warn")
        ctx.node.reboot()
        sec = ctx.node.wait_up(ctx.t.reboot_timeout, ctx.stop)
        ctx.log(f"   модуль снова на связи через {sec:.0f} c, жду узлы…")


def step_verify(ctx):
    rows = check(ctx)
    bad = [r for r in rows if r[1] is False]
    for name, ok, detail in rows:
        ctx.log(f"   {'✔' if ok else ('✘' if ok is False else '·')} {name}: {detail}",
                "ok" if ok else ("error" if ok is False else "info"))
    need(not bad, "не совпадает: " + ", ".join(r[0] for r in bad))


STEP_FUNCS = {"info": step_info, "license": step_license, "rf": step_rf, "calib": step_calib,
              "network": step_network, "lan": step_lan, "import": step_import, "uart": step_uart,
              "power": step_power, "topology": step_topology, "verify": step_verify}


# ---------------- сравнение / проверка ----------------

_SENSITIVE_FIELD = re.compile(r"passw|pwd|secret|psk|token|key|community|credential|username", re.I)


def compare(expected, actual, prefix=""):
    out = []
    for k, v in expected.items():
        if k == "configGlobal":
            continue
        path = prefix + k
        current = actual.get(k, "<нет>") if isinstance(actual, dict) else "<нет>"
        if isinstance(v, dict) and isinstance(current, dict):
            out.extend(compare(v, current, path + "."))
            continue
        if v == current:
            continue
        if isinstance(v, (int, float)) and isinstance(current, (int, float)) and abs(v - current) < 1e-9:
            continue
        if _SENSITIVE_FIELD.search(path) or isinstance(v, (dict, list)) or isinstance(current, (dict, list)):
            out.append(f"{path}: [СКРЫТО]")
        else:
            out.append(f"{path}: {short(current)} (нужно {short(v)})")
    return out


def short(v, n=60):
    s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
    return s if len(s) <= n else s[:n] + "…"


def check(ctx, number=None, relink=False):
    """Список (название, True/False/None, подробности); None — справочно. Только чтение; relink=True (кнопка
    «Проверить») — если модуль не видит других узлов, он перезагружается и проверяется ещё раз (check_links)."""
    t = ctx.t
    n = number if number is not None else ctx.number
    cfg, adv, di = ctx.node.config(), ctx.node.config_advanced(), ctx.node.device_info()
    rows = []

    def row(name, ok, detail):
        rows.append((name, ok, detail))

    li = license_info(di)
    row("S/N", None, di.get("deviceSn", "?"))
    row("ПО", None, di.get("version", "").strip())
    ok_lic = licensed(di, t.stock_max_nodes)
    row("лицензия", ok_lic, ("" if ok_lic else "СТОКОВАЯ, " if is_stock(di, t.stock_max_nodes) else "S/N нет в списке, ")
        + f"от {li.get('time', '?')}, узлов {li.get('maxNodeNum', '?')}, хопов {li.get('maxHopNum', '?')}")
    cands = license_candidates(t.license_dirs(), di.get("deviceSn"))
    fit = [os.path.basename(c[0]) for c in cands if c[1]]
    row("лицензия в папке", None if ok_lic or not cands     # уже стоит — справочно
        else (True if fit else (False if all(c[1] is False for c in cands) else None)),
        ("подходит: " + ", ".join(fit)) if fit else ("; ".join(f"{os.path.basename(c[0])}: {c[2]}" for c in cands)
                                                     or "файлов .dat нет"))
    row("калибровка: мощность", di.get("powerMax") == t.power_max_dbm(),
        f"{di.get('powerMax')} dBm (нужно {t.power_max_dbm()} = {t.power_max_mw} мВт)")
    row("калибровка: диапазон", (di.get("freqMin"), di.get("freqMax")) ==
        (int(t.freq_min_mhz * 1e6), int(t.freq_max_mhz * 1e6)),
        f"{di.get('freqMin', 0) / 1e6:g}–{di.get('freqMax', 0) / 1e6:g} МГц")
    row("калибровка: аттенюация TX1/TX2", (di.get("powerMaxAtten"), di.get("powerMaxAtten2")) == (t.cal_atten, t.cal_atten),
        f"{di.get('powerMaxAtten')}/{di.get('powerMaxAtten2')} dB (нужно {t.cal_atten})")
    row("мин. аттенюация", adv.get("minPwAtten", cfg.get("minPwAtten")) == t.min_atten,
        f"{adv.get('minPwAtten', cfg.get('minPwAtten'))} (нужно {t.min_atten})")
    row("TCFI", None, adv.get("txPowerTestTfci"))
    if n is not None:
        row("имя / ID / IP", (cfg.get("name"), cfg.get("id"), cfg.get("ip")) == (f"node{n}", int(n), node_ip(t, n)),
            f"{cfg.get('name')} / {cfg.get('id')} / {cfg.get('ip')}")
    else:
        row("имя / ID / IP", cfg.get("name") == f"node{cfg.get('id')}" and cfg.get("ip") == node_ip(t, cfg.get("id")),
            f"{cfg.get('name')} / {cfg.get('id')} / {cfg.get('ip')}")
    row("DHCP-сервер", cfg.get("dhcpServerEnable") == t.dhcp_server, "вкл" if cfg.get("dhcpServerEnable") else "выкл")
    row("Data Cache", cfg.get("dataCache") == t.data_cache, f"{cfg.get('dataCache')} мс")
    if t.msconf and os.path.isfile(resolve(t.msconf)):
        diff = compare(load_msconf(resolve(t.msconf))["uniformityParam"], cfg)
        row("настройки .msconf", not diff, "совпадают" if not diff else "; ".join(diff[:4]))
    cur = cfg["freqList"][cfg.get("freqDefault", 0)] if cfg.get("freqList") else None
    row("рабочая частота", None, f"{(cur or 0) / 1e6:g} МГц (список {len(cfg.get('freqList') or [])})")
    u = (cfg.get("uartMode0"), cfg.get("uartPort0"), cfg.get("uartMode1"), cfg.get("uartPort1"))
    row("UART0/UART1", u == (UART_TCP_SERVER, t.uart0_port, UART_TCP_SERVER, t.uart1_port),
        f"режим {u[0]} :{u[1]}, режим {u[2]} :{u[3]} (нужно Tcp Server={UART_TCP_SERVER} :{t.uart0_port} / :{t.uart1_port})")
    want = di.get("powerMax", 0) + di.get("powerMaxAtten", 0) - round(mw_to_dbm(t.final_power_mw))
    row("мощность антенн", (cfg.get("pwAtten1"), cfg.get("pwAtten2")) == (want, want),
        f"{power_text(di, cfg.get('pwAtten1', 0))} / {power_text(di, cfg.get('pwAtten2', 0))} "
        f"(аттенюация {cfg.get('pwAtten1')}/{cfg.get('pwAtten2')}, нужно {want})")
    tx = (cfg.get("pwAtten1"), cfg.get("pwAtten2"))
    row("TX1/TX2 (RF Measurement)", tx == (t.rf_atten, t.rf_atten),
        f"{tx[0]}/{tx[1]} dB (нужно {t.rf_atten}/{t.rf_atten})")
    if t.final_atten() != t.rf_atten:
        row("настройки программы", False,
            f"калибровка {t.cal_atten} даёт для {t.final_power_mw:g} мВт аттенюацию {t.final_atten()}, "
            f"а RF Measurement — {t.rf_atten}: проверьте cal_atten (должно быть {t.rf_atten - t.power_max_dbm() + round(mw_to_dbm(t.final_power_mw))})")
    if relink:
        row("топология", *check_links(ctx))
    st = ctx.node.status()
    if not relink:
        links = topology(st)
        good = [l for l in links if link_ok(l[2]) and link_ok(l[3])]
        row("топология", bool(good) if links else None,
            f"узлов {st.get('nodeNumber')}: " + (", ".join(f"{l[0]}({l[2]}/{l[3]})" for l in links) or "других не видно"))
    row("температура", None, f"{st.get('temp', 0):.1f} °C")
    return rows


def run(ctx, steps=None, start=None):
    steps = steps or STEP_ORDER
    if start:
        steps = steps[steps.index(start):]
    t0 = time.time()
    for s in steps:
        if ctx.stop():
            raise StepError("остановлено")
        ctx.log(f"▶ {STEP_TITLES[s]}", "event")
        ts = time.time()
        STEP_FUNCS[s](ctx)
        ctx.log(f"   ({time.time() - ts:.0f} c)")
    return time.time() - t0
