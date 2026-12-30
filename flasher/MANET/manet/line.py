"""Поточная прошивка: ждём модуль на заводском адресе → выдаём номер из диапазона → этапы → журнал → следующий.

Номер узла = последняя цифра IP (<сеть>.<N>), имя node<N>, ID <N>.
Журнал «Прошитые модули.txt» (TSV) — по нему номера не выдаются повторно; тот же S/N получает свой прежний номер.
"""

import json
import os
import socket
import sys
import threading
import time
from dataclasses import asdict, fields

from . import secrets
from .api import Node, NodeError, holding
from .steps import (NO_PROFILE, PROFILE_GUI_KEYS, PROFILE_OPTIONAL_KEYS, PROFILE_TARGET_KEYS, STEP_ORDER, STEP_TITLES, Context, StepError,
                    Target, missing_profile, node_ip)

REGISTRY = "Прошитые модули.txt"
REG_HEAD = ["Дата", "Номер", "IP", "S/N", "Результат", "Лицензия", "Время, c", "Ошибка"]


# ---------------- папки и настройки ----------------

def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


_DATA = None


def data_dir():
    """Журналы: %LOCALAPPDATA%\\ManetFlasher → Документы\\ManetFlasher → data рядом с программой
    (не сразу рядом с exe: пересборка заменяет папку программы целиком)."""
    global _DATA
    if _DATA:
        return _DATA
    for d in filter(None, [os.environ.get("MANET_FLASHER_HOME"),
                           os.path.join(os.environ["LOCALAPPDATA"], "ManetFlasher") if os.environ.get("LOCALAPPDATA") else None,
                           os.path.join(os.path.expanduser("~"), "Documents", "ManetFlasher"),
                           os.path.join(app_dir(), "data")]):
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, f".w{os.getpid()}")
            open(probe, "w").close()
            os.remove(probe)
            _DATA = d
            return d
        except OSError:
            continue
    raise OSError("нет папки, доступной для записи журналов")


def settings_path():
    """Настройки — в папке данных (не рядом с exe), чтобы пережить обновление (новая версия ставится в другую папку).
    При первом запуске копируются из старой установки: рядом с exe или из UTIFlasher_<версия> рядом."""
    import glob
    import shutil
    env = os.environ.get("MANET_SETTINGS")
    if env:
        return env
    p = os.path.join(data_dir(), "manet_settings.json")
    if not os.path.exists(p):
        old = [os.path.join(app_dir(), "manet_settings.json")]
        old += sorted(glob.glob(os.path.join(os.path.dirname(app_dir()), "UTIFlasher_*", "manet_settings.json")),
                      reverse=True)
        for src in old:
            if os.path.isfile(src) and os.path.abspath(src) != os.path.abspath(p):
                try:
                    shutil.copy2(src, p)
                    break
                except OSError:
                    continue
    return p


# «blocked» — номера (последнее число IP), которые модулям не выдаются: только из профиля сайта
GUI_DEFAULTS = {"range_from": 30, "range_to": 199, "continuous": True, "blocked": None,
                "steps": dict.fromkeys(STEP_ORDER, True)}
PROFILE_KEYS = set(PROFILE_TARGET_KEYS) | set(PROFILE_GUI_KEYS) | set(PROFILE_OPTIONAL_KEYS)   # в manet_settings.json не читаются и не пишутся


def parse_blocked(text):
    """«1, 40-42, 100» → {1, 40, 41, 42, 100}. Ошибки разбора — ValueError с понятным текстом."""
    out = set()
    for part in (text or "").replace(";", ",").split(","):
        part = part.strip().replace(" ", "")
        if not part:
            continue
        a, _, b = part.partition("-")
        try:
            lo, hi = int(a), int(b or a)
        except ValueError:
            raise ValueError(f"запрещённые номера: «{part}» — нужно число или диапазон вида 250-254") from None
        if not (0 <= lo <= hi <= 255):
            raise ValueError(f"запрещённые номера: «{part}» — числа от 1 до 254, начало не больше конца")
        out.update(range(lo, hi + 1))
    return out


SECRET_FIELDS = ("site_key", "lic_password")   # в manet_settings.json хранятся зашифрованными (DPAPI)


def load_settings(path=None):
    """(Target, gui) — один файл manet_settings.json: поля Target + настройки окна."""
    path = path or settings_path()
    t, gui = Target(), json.loads(json.dumps(GUI_DEFAULTS))
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    known = {f.name for f in fields(Target)}
    plain = []                                 # секреты, лежавшие открытым текстом (старый файл)
    for k, v in data.items():
        if k in PROFILE_KEYS:                  # старый файл: параметры прошивки — только с сайта
            continue
        if k in SECRET_FIELDS:
            v, was_plain = secrets.unprotect(v)
            if was_plain and v:
                plain.append(k)
        if k in known:
            setattr(t, k, v)
        elif k in gui:
            gui[k] = v
    for s in STEP_ORDER:
        gui["steps"].setdefault(s, True)
    t.lic_cache = os.path.join(data_dir(), "licenses_server")
    if not t.site_url:                         # тот же сайт и ключ станции, что у Camera Flasher на этом ПК
        try:
            from .site import camera_flasher_site
            t.site_url, key = camera_flasher_site()
            t.site_key = t.site_key or key
        except Exception:                      # noqa: BLE001
            pass
    if plain and secrets.available():          # пересохранить открытые секреты зашифрованными
        try:
            save_settings(t, gui, path, only=plain)
        except OSError:
            pass
    return t, gui


# Сохраняем только поля окна, чтобы не затереть изменения из других источников.
GUI_TARGET_FIELDS = ("license_files", "msconf", "license_force",
                     "site_enabled", "site_url", "site_key", "site_operator",
                     "license_source", "lic_host", "lic_port", "lic_user", "lic_password", "lic_dir",
                     "label_print_enabled", "label_feed_mm")


def save_settings(t, gui, path=None, only=None):
    """only — сохранить только эти поля Target (остальное в файле не трогать)."""
    path = path or settings_path()
    data = {}
    if only is not None:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        full = asdict(t)
        for k in full:
            data.setdefault(k, full[k])           # новых полей в файле ещё нет — значение по умолчанию
        data.update({k: getattr(t, k) for k in only})
    else:
        data = asdict(t)
    data.update(gui)
    for k in PROFILE_KEYS:                     # параметры прошивки в файл не пишутся (и убираются из старого)
        data.pop(k, None)
    for k in SECRET_FIELDS:                    # в файл — только зашифрованными (DPAPI)
        if isinstance(data.get(k), str) and not data[k].startswith(secrets.PREFIX):
            data[k] = secrets.protect(data[k])
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ---------------- журнал и номера ----------------

def registry_path():
    return os.path.join(data_dir(), REGISTRY)


def read_registry(path=None):
    path = path or registry_path()
    rows = []
    try:
        with open(path, encoding="utf-8-sig") as f:
            for i, line in enumerate(f):
                parts = line.rstrip("\n").split("\t")
                if i == 0 and parts[:2] == REG_HEAD[:2]:
                    continue
                if len(parts) >= 5:
                    rows.append(dict(zip(REG_HEAD, parts + [""] * (len(REG_HEAD) - len(parts)))))
    except OSError:
        pass
    return rows


def new_batch(path=None, now=None):
    """Новая партия: журнал прошитых модулей уходит в архив (папка «Партии» рядом, имя с датой) — все номера
    диапазона снова свободны. Возвращает путь архива или None, если журнала нет (нечего начинать заново)."""
    path = path or registry_path()
    if not os.path.isfile(path):
        return None
    stamp = time.strftime("%Y-%m-%d %H-%M-%S", time.localtime(now))
    folder = os.path.join(os.path.dirname(path), "Партии")
    os.makedirs(folder, exist_ok=True)
    base = os.path.splitext(os.path.basename(path))[0]
    dest = os.path.join(folder, f"{base} до {stamp}.txt")
    i = 2
    while os.path.exists(dest):
        dest = os.path.join(folder, f"{base} до {stamp} ({i}).txt")
        i += 1
    os.replace(path, dest)
    return dest


def append_registry(row, path=None):
    path = path or registry_path()
    new = not os.path.exists(path)
    with open(path, "a", encoding="utf-8-sig" if new else "utf-8") as f:
        if new:
            f.write("\t".join(REG_HEAD) + "\n")
        f.write("\t".join(str(row.get(k, "")).replace("\t", " ").replace("\n", " ") for k in REG_HEAD) + "\n")


def local_ips():
    out = set()
    try:
        for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            out.add(i[4][0])
    except OSError:
        pass
    return out


def pick_number(sn, lo, hi, rows, prefix, exclude_ips=(), blocked=()):
    """Номер для модуля. Тот же S/N — его прежний номер (если не занят другим прошитым модулем).
    Иначе — наименьший свободный в [lo, hi]: не выдан другому S/N и не адрес этого компьютера."""
    taken = {}                                   # номер -> S/N, которому он выдан (последняя запись)
    mine = None
    for r in rows:
        try:
            n = int(r["Номер"])
        except (ValueError, KeyError):
            continue
        if r.get("S/N") == sn:
            mine = n
        else:
            taken[n] = r.get("S/N")
    busy = set(taken) | {int(ip.rsplit(".", 1)[1]) for ip in exclude_ips if ip.startswith(prefix + ".")}
    busy |= set(blocked)
    if mine is not None and mine not in busy:
        return mine
    for n in range(int(lo), int(hi) + 1):
        if n not in busy and 1 <= n <= 254:
            return n
    return None


def number_or_batch(sn, lo, hi, rows, prefix, exclude_ips=(), blocked=()):
    """(номер, None) — или, если свободных нет, номер новой партии и записи, которые в неё переходят: недошитые
    сегодня модули (они ещё на столе под своим адресом, поток их ищет). Новая партия не поможет — (None, None)."""
    n = pick_number(sn, lo, hi, rows, prefix, exclude_ips, blocked)
    if n is not None:
        return n, None
    left, today = {s for s, _ in unfinished(rows)}, time.strftime("%Y-%m-%d")
    last = {r.get("S/N"): r for r in rows}
    keep = [r for s, r in last.items() if s in left and r.get("Дата", "").startswith(today)]
    for k in (keep, []):                         # недошитые заняли весь диапазон — не переносим
        n = pick_number(sn, lo, hi, k, prefix, exclude_ips, blocked)
        if n is not None:
            return n, k
    return None, None


def free_left(lo, hi, rows, prefix, exclude_ips=(), blocked=()):
    busy = set()
    for r in rows:
        try:
            busy.add(int(r["Номер"]))
        except (ValueError, KeyError):
            pass
    busy |= {int(ip.rsplit(".", 1)[1]) for ip in exclude_ips if ip.startswith(prefix + ".")}
    busy |= set(blocked)
    return sum(1 for n in range(int(lo), int(hi) + 1) if n not in busy)


# ---------------- поток ----------------

class Reporter:
    """Интерфейс → переопределяет. Вызывается из рабочего потока."""
    def log(self, msg, kind="info"): print(msg)
    def stage(self, step, state): pass                   # pending | active | done | error | skip
    def status(self, text): pass
    def module_started(self, number, sn, ip): pass
    def module_finished(self, number, sn, ok, seconds, error=""): pass
    # индикатор: ready (можно подключать) | detected (модуль определён) | busy (прошивка, не отключать) |
    #            done (готово, отключите) | unplug (отключите прошитый) | error | idle
    def module_state(self, state, text): pass
    def ask_error(self, number, step, error):             # -> "retry" | "skip" | "stop"
        return "stop"


def unfinished(rows, limit=10):
    """[(S/N, IP)] модулей, последняя запись которых — ОШИБКА (недошитые: могли уже сменить IP)."""
    last = {}
    for r in rows:
        if r.get("S/N"):
            last[r["S/N"]] = r
    out = [(sn, r.get("IP", "")) for sn, r in last.items() if r.get("Результат") != "OK" and r.get("IP")]
    return out[-limit:]


def wait_module(t, rep, stop, skip_sn=None, poll=2.0):
    """Ждём модуль: на заводском адресе или недошитый — на его новом адресе (продолжить с ним).
    Модуль с S/N skip_sn (только что прошитый/пропущенный) не берём. Возвращает (S/N, IP) или None."""
    node = Node(t.factory_ip, timeout=4)
    shown = None
    state = None

    def set_state(st, text):
        nonlocal state
        if st != state:
            state = st
            rep.module_state(st, text)

    while not stop():
        if node.alive(2):
            try:
                sn = node.device_info().get("deviceSn", "")
            except NodeError:
                sn = ""
            if sn and sn != skip_sn:
                set_state("detected", f"Модуль определён · S/N {sn[:8]}…")
                return sn, t.factory_ip
            msg = f"Отключите прошитый модуль ({t.factory_ip}) и подключите следующий"
            set_state("unplug", "Отключите прошитый модуль")
        else:
            msg = f"Подключите модуль — жду {t.factory_ip}…"
            set_state("ready", "Можно подключать модуль")
        for sn, ip in unfinished(read_registry()):
            if sn == skip_sn or ip == t.factory_ip:
                continue
            n = Node(ip, timeout=3)
            if n.alive(1):
                try:
                    if n.device_info().get("deviceSn") == sn:
                        rep.log(f"Недошитый модуль {sn} отвечает на {ip} — продолжаем с ним", "warn")
                        set_state("detected", f"Модуль определён · S/N {sn[:8]}… (на {ip})")
                        return sn, ip
                except NodeError:
                    pass
        if msg != shown:
            rep.status(msg)
            shown = msg
        time.sleep(poll)
    return None


def run_module(t, rep, stop, number, steps, start_ip=None, logfile=None, expected_sn=None):
    """Один модуль: этапы по порядку, при ошибке спрашиваем (повтор с этапа / пропуск / стоп)."""
    lines = []

    def log(msg, kind="info"):
        rep.log(msg, kind)
        lines.append(f"{time.strftime('%H:%M:%S')} {msg}")
        if logfile:
            with open(logfile, "a", encoding="utf-8") as f:
                f.write(lines[-1] + "\n")

    ctx = Context(t, number, start_ip or t.factory_ip, log, stop)
    for s in STEP_ORDER:
        rep.stage(s, "pending" if s in steps else "skip")
    t0 = time.time()
    i = 0
    verify_identity = bool(expected_sn)
    while i < len(steps):
        s = steps[i]
        if stop():
            return ctx, False, "остановлено", time.time() - t0
        rep.stage(s, "active")
        log(f"▶ {STEP_TITLES[s]}", "event")
        try:
            from .steps import STEP_FUNCS
            if verify_identity:
                if ctx.node.device_info().get("deviceSn") != expected_sn:
                    raise StepError("Серийный номер не совпадает. Подключите исходный модуль.")
                verify_identity = False
            STEP_FUNCS[s](ctx)
            rep.stage(s, "done")
            i += 1
        except (StepError, NodeError, OSError) as e:
            rep.stage(s, "error")
            log(f"   ОШИБКА: {e}", "error")
            answer = rep.ask_error(number, s, str(e))
            log(f"   решение оператора: {answer}", "warn")
            if answer == "retry":
                verify_identity = bool(expected_sn)
                continue
            return ctx, False, f"{STEP_TITLES[s]}: {e}", time.time() - t0
    return ctx, True, "", time.time() - t0


def run_line(t, gui, rep, stop, number_override=None):
    """Поток модулей. number_override — номер для первого модуля (оператор поправил вручную)."""
    steps = [s for s in STEP_ORDER if gui["steps"].get(s, True)]
    if not steps:
        rep.log("Не выбран ни один этап", "error")
        return
    logs = os.path.join(data_dir(), "logs")
    os.makedirs(logs, exist_ok=True)
    if t.license_source == "server" and gui["steps"].get("license", True):
        sync_licenses(t, rep.log)
    sync_profile(t, gui, rep.log)
    miss = missing_profile(t, gui)
    if miss:
        rep.log("Прошивка не начата: " + NO_PROFILE.format(", ".join(miss)), "error")
        rep.status("Нет параметров прошивки с сайта")
        rep.module_state("idle", "Нет параметров с сайта")
        return
    last_sn = None
    while not stop():
        found = wait_module(t, rep, stop, skip_sn=last_sn)
        if not found:
            break
        sn, start_ip = found
        confirm = getattr(rep, "confirm_repeat", None)
        if confirm and not confirm(sn, stop):
            rep.log("Повторная обработка отменена до записи", "warn")
            break
        rows = read_registry()
        blocked = parse_blocked(gui.get("blocked") or "")
        if number_override and number_override in blocked:
            rep.log(f"Номер {number_override} запрещён — беру свободный из диапазона", "warn")
            number_override = None
        number, batch = (number_override, None) if number_override else number_or_batch(
            sn, gui["range_from"], gui["range_to"], rows, t.net_prefix, local_ips(), blocked)
        number_override = None
        if batch is not None:                                # номера кончились — новая партия сама, поток не останавливается
            try:
                dest = new_batch()
                for r in batch:
                    append_registry(r)
            except OSError as e:
                rep.log(f"Номера кончились, а новая партия не началась — журнал не перенесён: {e}", "error")
                rep.status("Новая партия не началась")
                rep.module_state("error", "Номера кончились — см. журнал")
                break
            rep.log(f"Номера {gui['range_from']}…{gui['range_to']} кончились — начата новая партия, нумерация с {number}. "
                    f"Журнал прошлой партии ({len(rows)} записей): {dest}", "event")
            rep.log("Модули прошлой партии не включайте в одной сети с новыми: адреса повторяются", "warn")
            rows = batch
        if number is None:
            rep.log(f"Диапазон {gui['range_from']}…{gui['range_to']} исчерпан: "
                    "все номера запрещены или заняты — измените его", "error")
            rep.status("Диапазон номеров исчерпан")
            break
        prev = [r for r in rows if r.get("S/N") == sn and r.get("Результат") == "OK"]
        ip = node_ip(t, number)
        rep.log("", "info")
        rep.log(f"═══ Модуль S/N {sn} → node{number}, IP {ip}"
                + (f" (уже прошивался {prev[-1]['Дата']})" if prev else ""), "event")
        rep.module_started(number, sn, ip)
        rep.module_state("busy", f"Идёт прошивка node{number} — не отключайте")
        rep.status(f"Прошивка node{number} ({ip})")
        logfile = os.path.join(logs, f"{time.strftime('%Y-%m-%d_%H-%M-%S')}_node{number}_{sn[:8]}.txt")
        with holding(start_ip):                 # модуль в работе — только через его сетевую карту
            ctx, ok, err, sec = run_module(t, rep, stop, number, steps, start_ip=start_ip,
                                          logfile=logfile, expected_sn=sn)
        lic = ""
        try:
            from .api import license_info
            li = license_info(ctx.node.device_info())
            lic = f"{li.get('time', '')} узлов {li.get('maxNodeNum', '')}"
        except NodeError:
            pass
        append_registry({"Дата": time.strftime("%Y-%m-%d %H:%M:%S"), "Номер": number, "IP": ip, "S/N": sn,
                         "Результат": "OK" if ok else "ОШИБКА", "Лицензия": lic, "Время, c": f"{sec:.0f}",
                         "Ошибка": err})
        rep.module_finished(number, sn, ok, sec, err)
        rep.module_state("done" if ok else "error",
                         f"node{number} готов — можно отключать" if ok else f"node{number}: ошибка — см. журнал")
        last_sn = sn
        if err == "остановлено" or not gui.get("continuous", True):
            break
    rep.status("Остановлено")
    rep.module_state("idle", "Остановлено")


def sync_licenses(t, log):
    """Скачать хранилище лицензий с сервера в копию. Нет связи — работаем с последней копией (если есть)."""
    from .licstore import download
    try:
        got, gone, total = download(t, t.lic_cache)
        log(f"Лицензии с сервера: {total} файлов" + (f", обновлено {got}" if got else "")
            + (f", удалено {gone}" if gone else ""), "ok")
        return True
    except Exception as e:                    # noqa: BLE001 — сеть/SSH/права
        have = os.path.isdir(t.lic_cache) and any(fs for _, _, fs in os.walk(t.lic_cache))
        log(f"Лицензии: сервер недоступен ({e})" + (" — беру последнюю скачанную копию" if have
                                                    else " — копии нет, лицензии ставиться не будут"), "warn")
        return False


def sync_profile(t, gui, log):
    """Профиль прошивки с сайта (значения + рабочий .msconf) → наложить на t/gui. Нет связи — последняя копия."""
    from . import profile
    try:
        prof, new_ms = profile.download(t)
        log("Профиль с сайта: " + profile.describe(prof).split(": ", 1)[-1]
            + (" (новый .msconf скачан)" if new_ms else ""), "ok")
    except Exception as e:                    # noqa: BLE001
        prof = profile.cached(t)
        log(f"Профиль: сайт недоступен ({e})" + (" — беру последнюю копию" if prof else
                                                 " — копии нет, прошивка невозможна"), "warn")
    if profile.apply(t, gui, prof):
        log(f"   частота {t.rf_freq_mhz:g} МГц, TX1/TX2 {t.rf_atten}, мин. {t.min_atten}, TCFI {t.tfci}; калибровка "
            f"{t.power_max_mw} мВт {t.freq_min_mhz:g}–{t.freq_max_mhz:g} МГц, {t.cal_atten}/{t.cal_atten} dB; "
            f".msconf {os.path.basename(t.msconf) if t.msconf else '—'}")
    return prof


class Stopper:
    def __init__(self):
        self.ev = threading.Event()

    def __call__(self):
        return self.ev.is_set()

    def set(self):
        self.ev.set()
