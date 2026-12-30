"""
Конвейер прошивки одной камеры и поточный режим (камера за камерой).

Этапы (порядок STEP_ORDER): login → upgrade → thermal → config → user → ip → zoom → verify.
Интерфейс получает события через Reporter; кнопка «Стоп» — threading.Event.
"""

import math
import os
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

import requests

from . import camera_api as ca
from . import thermal as th
from . import vision
from .settings import STEP_ORDER, STEP_TITLES, Settings

# вес этапов в общем прогрессе
WEIGHTS = {"login": 4, "thermal": 16, "upgrade": 36, "config": 7, "user": 3, "ip": 7, "zoom": 14, "verify": 13}


class StepError(RuntimeError):
    pass


class Reporter:
    """Получатель событий конвейера (интерфейс переопределяет нужные методы)."""

    def log(self, msg, kind="info"):          # kind: info | event | ok | warn | error
        print(msg, flush=True)

    def stage(self, step, state):             # state: pending | active | done | error | skip
        pass

    def progress(self, pct, text=""):
        pass

    def status(self, text):
        pass

    def device_started(self, number):
        pass

    def device_finished(self, number, ok, seconds, info):
        pass

    def camera_online(self, ip, online):
        pass

    def sound(self, event):                   # connected | ok | error | attention
        pass

    def ask_after_error(self, number, step, error, stop, serial="", operator_defect=False, thermal_serial=""):
        """После ошибки: ("retry", этап) | ("skip", None) | ("defect", None) | ("stop", None).
        Интерфейс ждёт решения оператора; по умолчанию (без интерфейса) — следующая камера."""
        return "skip", None

    def ask_review(self, req, stop):
        """Оператор оценивает снимки: "good" | "bad" | "stop"; None — спросить некого (без интерфейса).
        req: kind, title, number, serial, images, captions, hint, prob."""
        return None

    def previously_flashed(self, settings, serial):
        return False

    def camera_identified(self, number, serial, signs=(), likely=False):
        """Номер подключённой камеры прочитан (до прошивки). signs — признаки «уже прошита нами»,
        прочитанные с камеры, likely — их достаточно. Интерфейс дополнительно ищет камеру на сайте
        учёта и, если похоже, что она уже прошита, предупреждает. Прошивку не останавливает."""
        pass


def _remember_thermal_serial(ctx, cam):
    """Необязательный номер именно модуля Thermal, без переключения канала."""
    if cam is None or ctx.info.get("thermal_serial"):
        return
    try:
        value = cam.thermal_module().get("serial")
    except (ca.CameraError, requests.RequestException, OSError):
        return
    value = _thermal_serial(value, ctx.info.get("serial"))
    if value:
        ctx.info["thermal_serial"] = value
        ctx.log(f"S/N тепловизора: {value}", "info")


def _thermal_serial(value, camera_serial):
    value = value.strip() if isinstance(value, str) else ""
    if (re.fullmatch(r"[A-Za-z0-9._-]{1,120}", value) and value.casefold() != (camera_serial or "").casefold()
            and value.lower() not in {"unknown", "unknow", "none", "null", "n.a.", "na"}
            and value.strip("0-._")):
        return value
    return ""


def identified(ctx, sn, signs=(), likely=False):
    """Сообщить номер камеры один раз за устройство (повторные попытки этапов — без повторов).
    signs — признаки «камера уже прошита нами», прочитанные с неё; likely — признаков достаточно."""
    if sn and getattr(ctx, "_identified", None) != sn:
        ctx._identified = sn
        _remember_thermal_serial(ctx, ctx.cam)
        if signs:
            ctx.log(f"Камера {sn}: " + "; ".join(signs), "warn" if likely else "info")
        try:
            ctx.rep.camera_identified(ctx.number, sn, list(signs), bool(likely))
        except Exception:                        # noqa: BLE001 — проверка не должна мешать прошивке
            pass


def _already_flashed_check(ctx):
    """Один вход с рабочим паролем. При отказе показываем номер из realm."""
    s = ctx.s
    signs = [f"заводской пароль {s.admin_user} не подходит — пароль уже сменён"]
    if s.password and s.password != s.factory_password:
        try:
            return ctx.connect(s.admin_user, s.password)
        except (ca.CameraError, requests.RequestException):
            pass
    sn = ca.serial_from_realm(ctx.ip, s.admin_user)
    if sn:
        ctx.info["serial"] = sn
        identified(ctx, sn, signs, likely=True)


def flashed_signs(ctx, cam):
    """Совпадает ли то, что на камере, с тем, что мы заливаем (только чтение, ничего не меняет):
    версия ПО дневной камеры, наш пользователь root, настройки из файла конфигурации.
    Версию тепловизора сравниваем отдельно при сверке профиля.
    Возвращает (признаки, версия ПО, совпала ли версия)."""
    s = ctx.s
    signs = []
    try:
        ver = cam.firmware_version().get("Version")
    except Exception:                            # noqa: BLE001
        return signs, None, False
    fw_same = bool(s.expected_fw_version) and ver == s.expected_fw_version
    if fw_same:
        signs.append(f"версия ПО дневной камеры {ver} — та, что мы заливаем")
    ok_u, users = cam.call_ok("userManager.getUserInfoAll")
    if ok_u and s.root_user and any(u.get("Name") == s.root_user for u in (users or {}).get("users", [])):
        signs.append(f"есть пользователь {s.root_user}, которого создаём мы")
    if fw_same and s.day_cfg and os.path.exists(s.day_cfg):     # настройки — только если ПО уже наше (долго)
        try:
            with open(s.day_cfg, encoding="utf-8") as f:
                backup = json.load(f)
        except (OSError, ValueError):
            backup = None
        if isinstance(backup, dict):
            checked = diff = 0
            for name, value in backup.items():
                if name in CONFIG_SKIP:
                    continue
                okc, table = cam.call_ok("configManager.getConfig", {"name": name})
                if not okc:
                    continue
                checked += 1
                diffs = [d for d in config_diff(value, (table or {}).get("table"), name,
                                                CONFIG_SKIP_FIELDS.get(name, frozenset()), limit=5) if d[2] != "нет"]
                diff += bool(diffs)
                if diff:
                    break
            # камера должна отдать почти все разделы бэкапа: 1–2 совпавших раздела бывают и у заводской
            total = len([n for n in backup if n not in CONFIG_SKIP])
            if not diff and checked >= max(2, 0.8 * total):
                signs.append(f"настройки совпадают с нашим файлом конфигурации ({checked} из {total} разделов)")
    return signs, ver, fw_same


class Context:
    def __init__(self, settings: Settings, rep: Reporter, stop, dev_dir):
        self.s = settings
        self.rep = rep
        self.stop = stop
        self.dev_dir = dev_dir
        self._ip = settings.cam_ip()   # без сообщения окну: где камера, ещё не известно (радио/кабель)
        self.cam = None
        self.info = {}
        self.number = None           # номер устройства в сессии (для окна проверки снимков)
        self.last_zoom = {}          # последний цикл зума: снимки, положения, замечания правил
        self.resume_step = None      # с какого этапа продолжаем после сбоя (None — обычный запуск)
        self.expected_serial = None
        self.admin_pwd = settings.password   # каким паролем входим под admin
        self.flex_login = False      # отдельная прошивка (ночник/дневная): камера может быть ещё с заводским паролем
        self._file = open(os.path.join(dev_dir, "journal.log"), "a", encoding="utf-8")
        from . import version_string
        self._file.write(f"# Camera Flasher {version_string()}" + chr(10))
        self._steps = []
        self._cur = None
        self._sub = 0

    # ---- текущий адрес камеры: сменился — сразу показать в окне ----
    @property
    def ip(self):
        return self._ip

    @ip.setter
    def ip(self, value):
        changed = value != getattr(self, "_ip", None)
        self._ip = value
        if changed and value and hasattr(self, "rep"):
            self.rep.camera_online(value, True)

    # ---- журнал ----
    def log(self, msg, kind="info"):
        self._file.write(f"{datetime.now():%H:%M:%S} [{kind}] {msg}\n")
        self._file.flush()
        self.rep.log(msg, kind)

    def close(self):
        try:
            self._file.close()
        except OSError:
            pass

    # ---- прогресс ----
    def begin(self, steps):
        self._steps = steps

    def step_progress(self, pct, text=""):
        total = sum(WEIGHTS[s] for s in self._steps) or 1
        done = sum(WEIGHTS[s] for s in self._steps[:self._steps.index(self._cur)])
        self.rep.progress(int((done + WEIGHTS[self._cur] * min(max(pct, 0), 100) / 100) * 100 / total), text)

    def sleep(self, seconds):
        ca.sleep(seconds, self.stop)

    # ---- вход ----
    def connect(self, user, password):
        if self.cam:
            self.cam.logout()
        cam = ca.Camera(self.ip)
        cam.login(user, password)
        cam.snapshot_stop = self.stop
        self.cam = cam
        return cam

    def admin(self):
        c = self.cam
        if c and c.ip == self.ip and c.user == self.s.admin_user and c.call_ok("magicBox.getSerialNo")[0]:
            return c
        try:
            return self.connect(self.s.admin_user, self.admin_pwd)
        except ca.CameraError as e:
            alt = self.s.factory_password
            if not (self.flex_login and e.code == ca.WRONG_PASSWORD and alt and alt != self.admin_pwd):
                raise
            cam = self.connect(self.s.admin_user, alt)
            self.admin_pwd = alt
            self.log(f"Вход {self.s.admin_user} заводским паролем — пароль на камере ещё не сменён", "warn")
            return cam

    def shot(self, name):
        return os.path.join(self.dev_dir, name)


# ============================== этапы ==============================
LOGIN_WAIT = 60          # сколько ждать, пока камера начнёт принимать вход, c
AFTER_PASSWORD_WAIT = 90 # после смены пароля камера перезапускает веб-службу и на время пропадает


def step_login(ctx):
    s = ctx.s
    # Дождаться, пока камера примет вход (проверка без пароля — неверных попыток не добавляет)
    if not ca.wait_login_ready(ctx.ip, LOGIN_WAIT, ctx.stop):
        raise StepError(f"Камера {ctx.ip} не отвечает на вход {LOGIN_WAIT} с — проверьте питание и сеть")
    already = False
    try:
        cam = ctx.connect(s.admin_user, s.factory_password)
    except ca.CameraError as e:
        hint = (f"{e}. Если пароль на камере уже сменён — отключите этап «{STEP_TITLES['login']}» "
                f"в настройках и повторите")
        cam = _already_flashed_check(ctx) if e.code == ca.WRONG_PASSWORD else None
        if cam is None:
            raise StepError(hint)
        already = True
    except requests.RequestException as e:
        raise StepError(f"Нет связи с камерой {ctx.ip} ({e.__class__.__name__}) — проверьте питание и сеть")
    sn = cam.serial()
    if ctx.expected_serial and sn != ctx.expected_serial:
        raise StepError("Подключена другая камера. Верните исходную или выберите «Следующая»")
    ctx.info["serial"] = sn
    confirm = getattr(ctx.rep, "confirm_repeat", None)
    if confirm and not ctx.expected_serial and not ctx.flex_login and not confirm(sn, ctx.stop.is_set):
        ctx.stop.set()
        raise ca.Cancelled()
    signs, _, fw_same = flashed_signs(ctx, cam)          # до любых изменений на камере
    if already:
        signs.insert(0, f"пароль {s.admin_user} уже наш, не заводской")
    known = already or bool(ctx.expected_serial) or (fw_same and len(signs) >= 2)
    if not known and sn and not ctx.flex_login and s.site_enabled and s.site_key:
        known = ctx.rep.previously_flashed(s, sn)
    identified(ctx, sn, signs, likely=known)
    ca.check(ctx.stop)
    if known and not ctx.flex_login and len(ctx._steps) > 1:
        ctx.info["repair_steps"] = [] if already else ["login"]
    if already:
        ctx.log(f"Камера {sn}: рабочий пароль принят, проверяем соответствие профилю", "ok")
        return
    ctx.log(f"Камера {sn}: меняем пароль {s.admin_user}", "event")
    realm = f"Login to {sn}"
    try:
        cam.call("userManager.modifyPassword", {
            "name": s.admin_user,
            "pwd": cam.hash_password(s.admin_user, s.password, realm),
            "pwdOld": cam.hash_password(s.admin_user, s.factory_password, realm)})
    except requests.RequestException:
        # Камера применила пароль и сразу оборвала связь — проверим ниже входом с новым паролем
        ctx.log("Камера не ответила на смену пароля — проверяю вход с новым паролем", "warn")
    cam.logout()
    ctx.cam = None
    ctx.sleep(2)
    ctx.log("Ждём, пока камера снова примет вход…")
    if not ca.wait_login_ready(ctx.ip, AFTER_PASSWORD_WAIT, ctx.stop):
        raise StepError(f"После смены пароля камера не отвечает {AFTER_PASSWORD_WAIT} с. "
                        f"Нажмите «Повторить» — программа войдёт уже с новым паролем")
    try:
        ctx.admin()
    except requests.RequestException as e:
        raise StepError(f"После смены пароля нет связи с камерой ({e.__class__.__name__}). "
                        f"Нажмите «Повторить» — программа войдёт уже с новым паролем")
    except ca.CameraError as e:
        raise StepError(f"Новый пароль не принят: {e}")
    ctx.log("Пароль изменён, вход с новым паролем выполнен", "ok")


THERMAL_NET_TRIES = 2       # попыток по сети, пока модуль не стёрт (до стирания повтор безопасен)


def _thermal_net(ctx, data, kind):
    cam = ctx.admin()
    if ctx.expected_serial and cam.serial() != ctx.expected_serial:
        raise StepError("Перед прошивкой тепловизора подключена другая камера")
    th.upgrade_via_camera(
        cam, data, kind,
        log=lambda m: ctx.log(m),
        progress=lambda p: ctx.step_progress(p, f"Тепловизор {p}%"),
        stop=ctx.stop,
        relogin=lambda: cam.login(ctx.s.admin_user, ctx.admin_pwd))


def _thermal_usb(ctx, data, kind):
    """Запасной путь — кабель USB Type-C прямо к тепловизору. Ждём, пока оператор подключит."""
    s = ctx.s
    port = th.find_usb_port()
    if not port:
        wait = int(getattr(s, "thermal_usb_wait", 300))
        ctx.log("Подключите тепловизор кабелем USB Type-C к этому компьютеру — прошивка продолжится "
                f"сама (жду до {wait // 60} мин)", "event")
        ctx.rep.status("Подключите тепловизор кабелем Type-C")
        ctx.rep.sound("attention")
        end = time.time() + wait
        while not port:
            if ctx.stop.is_set():
                raise ca.Cancelled()
            if time.time() >= end:
                raise StepError("Тепловизор не прошит: по сети сорвалось, кабель Type-C не подключили")
            ctx.sleep(1)
            port = th.find_usb_port()
        ctx.rep.status("Прошивка")
        ctx.sleep(1.5)                                   # порт появился — дать драйверу подняться
    ctx.log(f"Прошивка тепловизора по USB Type-C ({port})", "event")
    th.upgrade_via_usb(port, data, kind, log=lambda m: ctx.log(m),
                       progress=lambda p: ctx.step_progress(p, f"Тепловизор (USB) {p}%"), stop=ctx.stop)
    ctx.log("Тепловизор прошит по USB — кабель Type-C можно отключить", "ok")
    ctx.rep.sound("connected")
    try:                                                 # прозрачный канал мог остаться включённым
        th.set_thermal_trans(ctx.admin(), False)
    except Exception as e:                               # noqa: BLE001 — проверит итоговый этап
        ctx.log(f"Прозрачный канал не выключен ({e}) — проверит итоговая проверка", "warn")


def step_thermal(ctx):
    data, kind = th.load_image(ctx.s.thermal_fw)
    ctx.log(f"Прошивка тепловизора по сети: {os.path.basename(ctx.s.thermal_fw)}", "event")
    err = None
    for attempt in range(1, THERMAL_NET_TRIES + 1):
        try:
            _thermal_net(ctx, data, kind)
            err = None
            break
        except th.ThermalError as e:
            err = e
            if ctx.stop.is_set():
                raise
            ctx.log(f"Тепловизор по сети: {e}", "warn")
            if e.erased:
                ctx.log("Модуль тепловизора уже стёрт — по сети его камера не поднимает, нужен Type-C", "warn")
                break
            if attempt < THERMAL_NET_TRIES:
                ctx.log("Повтор прошивки тепловизора по сети", "event")
                ctx.cam = None                           # камера могла перезагрузиться — войти заново
                if not ca.wait_online(ctx.ip, 120, ctx.stop):
                    break
                ca.wait_login_ready(ctx.ip, 60, ctx.stop)
    if err is not None:
        if not getattr(ctx.s, "thermal_usb_fallback", True):
            raise err
        ctx.cam = None
        _thermal_usb(ctx, data, kind)
    ctx.info.pop("thermal_fw", None)
    ctx.info["thermal_fw_date"] = datetime.now()
    ctx.log("Запись прошивки тепловизора завершена. Версию проверим после запуска", "event")


def step_upgrade(ctx):
    s = ctx.s
    cam = ctx.admin()
    if ctx.expected_serial and cam.serial() != ctx.expected_serial:
        raise StepError("Перед прошивкой дневной камеры подключена другая камера")
    before = cam.firmware_version().get("Version")
    ctx.log(f"Дневная камера: {before} → {os.path.basename(s.day_fw)}", "event")
    # Фаза 1 — полная заливка файла в камеру; прошивку начинаем только после неё.
    ctx.step_progress(2, "Заливка прошивки в камеру…")
    resp = cam.upload("/RPC2_Upgrade", "upg_upgrade", s.day_fw, timeout=s.upgrade_timeout)
    if "downSucceed" in resp:
        ctx.log("Файл полностью залит в камеру (downSucceed)", "ok")
    else:
        ctx.log("Камера не подтвердила полную заливку (downSucceed) — продолжаю по прогрессу прошивки", "warn")
    ctx.step_progress(10, "Прошивка 0%")

    # Фаза 2 — прошивка залитого файла.
    last, end = None, time.time() + s.upgrade_timeout
    while time.time() < end:
        ok, state = cam.call_ok("upgrader.getState")
        if not ok:
            break                                         # ушла в перезагрузку
        st, prog = state.get("State"), state.get("Progress") or 0
        if (st, prog) != last:
            ctx.step_progress(10 + prog * 0.6, f"Прошивка {prog}%")
            last = (st, prog)
        if st in ("Invalid", "Failed", "NotEnoughMemory", "Cancelled", "FileUnmatch"):
            raise StepError(f"Камера отклонила прошивку: {st}")
        if prog == 100:
            break
        time.sleep(2)                                     # прошивку не прерываем «Стопом»

    ctx.step_progress(75, "Перезагрузка камеры")
    ca.wait_offline(ctx.ip, 120)
    time.sleep(10)
    if not ca.wait_online(ctx.ip, s.reboot_timeout):
        raise StepError("Камера не вернулась после прошивки")
    ca.wait_login_ready(ctx.ip)
    ctx.cam = None
    after = ctx.admin().firmware_version().get("Version")
    ctx.info["day_fw"] = after
    ctx.info["day_fw_before"] = before
    ctx.info["day_fw_date"] = datetime.now()
    ctx.log(f"Версия после прошивки: {after}", "ok")


def step_config(ctx):
    s = ctx.s
    if not os.path.exists(s.day_cfg):
        raise StepError(f"Нет файла конфигурации: {s.day_cfg}")
    cam = ctx.admin()
    expected = ctx.expected_serial or ctx.info.get("serial")
    if expected and cam.serial() != expected:
        raise StepError("Перед импортом конфигурации подключена другая камера")
    _autoreboot_off(ctx, cam)
    ctx.log(f"Импорт конфигурации {os.path.basename(s.day_cfg)}", "event")
    resp = cam.upload("/RPC2_configFileImport", "pack_config_upload", s.day_cfg, timeout=120)
    m = re.search(r"fileUploadState\s*\(\s*(-?\d+)\s*\)", resp)
    if not m:
        raise StepError("Камера не подтвердила импорт конфигурации")
    if m.group(1) != "1":
        raise StepError(f"Камера не приняла файл конфигурации (код {m.group(1)})")
    ctx.sleep(3)
    if not ca.is_online(ctx.ip):
        ip = ca.wait_online([ctx.ip, s.new_ip, s.old_ip], s.reboot_timeout, ctx.stop)
        if not ip:
            raise StepError("Камера пропала после импорта конфигурации")
        ctx.ip, ctx.cam = ip, None
        ca.wait_login_ready(ctx.ip, stop=ctx.stop)
    _autoreboot_off(ctx, ctx.admin(), after_import=True)
    ctx.log("Конфигурация импортирована", "ok")


def _autoreboot_off(ctx, cam, after_import=False):
    am = cam.get_config("AutoMaintain")
    if am.get("AutoRebootEnable"):
        am["AutoRebootEnable"] = False
        cam.set_config("AutoMaintain", am)
        ctx.log("Бэкап снова включил Auto Reboot — выключили" if after_import else "Auto Reboot выключен")


def step_user(ctx):
    s = ctx.s
    cam = ctx.admin()
    users = cam.call("userManager.getUserInfoAll")["users"]
    if any(u.get("Name") == s.root_user for u in users):
        if "repair_steps" in ctx.info:
            raise StepError(f"Пользователь {s.root_user} уже есть, но группа или пароль не совпадают с профилем. "
                            "Проверьте учётную запись на камере")
        ctx.log(f"Пользователь {s.root_user} уже есть")
        return
    groups = cam.call("userManager.getGroupInfoAll")
    groups = groups.get("group", groups) if isinstance(groups, dict) else groups
    adm = next((g for g in groups if g.get("Name") == "admin"), None)
    if not adm:
        raise StepError("На камере нет группы admin")
    realm = f"Login to {cam.serial()}"
    cam.call("userManager.addUser", {"user": {
        "Id": len(users) + 1, "Name": s.root_user,
        "Password": cam.hash_password(s.root_user, s.root_password, realm),
        "Type": "", "ModifiedTime": "", "Memo": "", "Group": "admin",
        "AuthorityList": adm.get("AuthorityList", []), "Reserved": False, "Sharable": True}})
    ctx.log(f"Пользователь {s.root_user} создан", "ok")


def step_ip(ctx):
    s = ctx.s
    cam = ctx.admin()
    net = cam.get_config("Network")
    eth = net[net.get("DefaultInterface") or "eth0"]
    if ctx.ip == s.new_ip and eth.get("IPAddress") == s.new_ip and eth.get("DefaultGateway") == s.new_gw:
        ctx.log(f"Камера уже на {s.new_ip}, шлюз совпадает")
        return
    ctx.log(f"IP {eth.get('IPAddress')} → {s.new_ip}, шлюз → {s.new_gw}", "event")
    eth["IPAddress"], eth["DefaultGateway"] = s.new_ip, s.new_gw
    try:
        cam.set_config("Network", net)
    except requests.RequestException:
        pass                                              # камера сменила адрес, не успев ответить
    ctx.cam = None
    ctx.sleep(5)
    if not ca.wait_online(s.new_ip, s.reboot_timeout, ctx.stop):
        raise StepError(f"Камера не появилась на {s.new_ip}. Компьютер видит сеть {s.new_ip.rsplit('.', 1)[0]}.x?")
    ctx.ip = s.new_ip
    ca.wait_login_ready(ctx.ip, stop=ctx.stop)
    ctx.log(f"Камера на {s.new_ip}", "ok")


# ---------- зум, фокус, картинка ----------
def _zoom(ctx, cam, code):
    try:
        ptz = cam.ptz_object()
    except ca.CameraError:
        ptz = None
    if ptz:
        args = {"code": code, "arg1": ctx.s.zoom_speed, "arg2": 0, "arg3": 0, "arg4": None}
        cam.call("ptz.start", args, obj=ptz)
        ctx.sleep(ctx.s.zoom_hold)
        cam.call("ptz.stop", args, obj=ptz)
        return
    vi = cam.video_input_object()
    cam.call("devVideoInput.adjustFocusContinuously", {"focus": -1, "zoom": 0.5 if code == "ZoomTele" else -0.5}, obj=vi)
    ctx.sleep(ctx.s.zoom_hold)
    cam.call("devVideoInput.adjustFocusContinuously", {"focus": -1, "zoom": 0}, obj=vi)


def _ptz_status(cam):
    return cam.call("ptz.getStatus", None, obj=cam.ptz_object())["status"]


def _wait_lens_idle(ctx, cam, timeout=15):
    end = time.time() + timeout
    st = _ptz_status(cam)
    while time.time() < end:
        if st.get("ZoomStatus") in ("Idle", None) and st.get("FocusStatus") in ("Idle", "Normal", None):
            return st, True
        ctx.sleep(0.5)
        st = _ptz_status(cam)
    return st, False


def focus_shot(ctx, cam, path, label=""):
    """Снимок после фокусировки. Камера сообщает «объектив остановился» раньше, чем автофокус
    навёл резкость (снимок «приближение» выходил размытым: 47 против 900+). Поэтому: пауза
    focus_settle, затем снимки раз в ~0,7 c, пока резкость растёт (до focus_timeout); в path
    остаётся самый резкий кадр. Возвращает его резкость (None — снимков не было)."""
    s = ctx.s
    settle = float(getattr(s, "focus_settle", 2.0))
    limit = float(getattr(s, "focus_timeout", 10.0))
    ctx.sleep(settle)
    tmp = path + ".tmp.jpg"
    best, stable, frames = None, 0, 0
    t0 = time.time()
    end = t0 + max(limit - settle, 0)
    while True:
        if cam.snapshot(tmp):
            frames += 1
            try:
                sharp, _ = vision.image_metrics(tmp)
            except Exception:
                sharp = 0.0
            if best is None or sharp > best:
                stable = stable + 1 if best is not None and sharp <= best * 1.05 else 0
                best = sharp
                os.replace(tmp, path)
            else:
                stable += 1                               # резкость больше не растёт
            if stable >= 2 and frames >= 3:
                break
        if time.time() >= end:
            break
        ctx.sleep(0.7)
    if os.path.exists(tmp):
        os.remove(tmp)
    if best is not None:
        ctx.log(f"Фокус{(' ' + label) if label else ''}: резкость {best:.0f} "
                f"за {settle + time.time() - t0:.1f} c ({frames} сн.)")
    return best


def zoom_cycle(ctx, cam, tag):
    shots = {k: ctx.shot(f"zoom_{tag}_{k}.jpg") for k in ("before", "in", "out")}
    s0, _ = _wait_lens_idle(ctx, cam)
    focus_shot(ctx, cam, shots["before"], "до")
    _zoom(ctx, cam, "ZoomTele")
    s1, idle1 = _wait_lens_idle(ctx, cam)
    focus_shot(ctx, cam, shots["in"], "приближение")
    _zoom(ctx, cam, "ZoomWide")
    s2, idle2 = _wait_lens_idle(ctx, cam)
    focus_shot(ctx, cam, shots["out"], "после")

    z0, z1, z2 = s0.get("ZoomValue"), s1.get("ZoomValue"), s2.get("ZoomValue")
    ctx.log(f"Зум: {z0} → {z1} → {z2}")
    problems = []
    if None in (z0, z1, z2):
        problems.append("камера не сообщила положение зума")
    elif z1 <= z0:
        problems.append(f"зум + не сработал ({z0} → {z1})")
    elif z2 >= z1:
        problems.append(f"зум − не сработал ({z1} → {z2})")
    elif abs(z2 - z0) > max(2, (z1 - z0) * 0.25):
        problems.append(f"зум не вернулся в исходное положение ({z0} → {z2})")
    if not (idle1 and idle2):
        problems.append("объектив не успокоился")
    ctx.last_zoom = {"tag": tag, "images": [shots["before"], shots["in"], shots["out"]], "z": (z0, z1, z2)}
    try:
        sh0, t0 = vision.image_metrics(shots["before"])
        sh1, t1 = vision.image_metrics(shots["in"])
        sh2, _ = vision.image_metrics(shots["out"])
        ctx.log(f"Резкость: {sh0:.0f} / {sh1:.0f} / {sh2:.0f}")
        if vision.image_diff(t0, t1) < 0.03:
            problems.append("картинка при приближении почти не изменилась")
        if sh2 < sh0 * 0.6:
            problems.append(f"после возврата картинка размыта ({sh2:.0f} против {sh0:.0f})")
    except Exception as e:
        ctx.log(f"Снимки не проанализированы: {e}", "warn")
    return not problems, problems


SHARP_MIN = 150      # резкость кадра: нормальный 1100…1800, объектив после включения/перезагрузки 14…51


def check_orientation(ctx, cam, tag="zoom", need=3, timeout=20):
    """Стрелка ищется на нескольких РЕЗКИХ снимках, решает большинство — один неудачный кадр
    (рука в кадре, блик) не бракует камеру и не пропускает перевёрнутую.
    Пустые/нерезкие кадры (после перезагрузки объектив ещё наводится) не считаются — ждём фокус."""
    up = down = shots = blurry = 0
    end = time.time() + timeout
    while shots < need and time.time() < end:
        n = shots + blurry + 1
        shot = ctx.shot(f"arrow_{tag}_{n}.jpg")
        if not cam.snapshot(shot):
            ctx.sleep(1)
            continue
        try:
            sharp, _ = vision.image_metrics(shot)
        except Exception:
            sharp = SHARP_MIN
        if sharp < SHARP_MIN:
            blurry += 1
            if blurry == 1 or blurry % 5 == 0:
                ctx.log(f"Кадр нерезкий ({sharp:.0f}) — ждём, пока объектив наведётся")
            ctx.sleep(1.5)
            continue
        shots += 1
        res = vision.detect_arrow(shot, shot.replace(".jpg", "_found.jpg"))
        if res:
            ctx.log(f"Снимок {shots}: стрелка {res['angle']:.0f}° ({'вверх' if res['up'] else 'вниз'})")
            up, down = up + res["up"], down + (not res["up"])
        else:
            ctx.log(f"Снимок {shots}: стрелка не найдена")
        if shots < need:
            ctx.sleep(1)
    if down > up:
        raise StepError(f"Картинка ПЕРЕВЁРНУТА (стрелка вниз на {down} из {shots} снимков) — "
                        f"неправильная прошивка или конфигурация?")
    if up > down:
        ctx.log(f"Картинка не перевёрнута (стрелка вверх на {up} из {shots} снимков)", "ok")
        return True
    if not shots:
        msg = f"За {timeout} c камера не дала ни одного резкого кадра — объектив не навёлся"
    elif not up:
        msg = "Стрелка в кадре не найдена — ориентацию проверить не удалось"
    else:
        msg = "Снимки противоречат друг другу — поправьте стрелку в кадре"
    if ctx.s.require_arrow:
        raise StepError(msg)
    ctx.log(msg, "warn")
    return False


def _thermal_snapshot(ctx, cam, path):
    """Даём тепловизору время выйти из загрузчика и начать отдавать живые кадры."""
    flashed = ctx.info.get("thermal_fw_date")
    if isinstance(flashed, datetime):
        delay = 20 - (datetime.now() - flashed).total_seconds()
        if 0 < delay <= 20:
            msg = f"Запуск тепловизора после прошивки · ждём {math.ceil(delay)} с"
            ctx.log(msg, "event")
            ctx.rep.status(msg)
            ctx.sleep(delay)
    deadline = time.monotonic() + 60
    for attempt in range(31):
        ca.check(ctx.stop)
        if cam.snapshot(path, channel=2):
            ca.check(ctx.stop)
            if attempt:
                ctx.log("Тепловизор готов, получено изображение", "ok")
                ctx.rep.status("Проверка картинки тепловизора")
            return True
        left = deadline - time.monotonic()
        if left <= 0 or attempt == 30:
            break
        if not attempt:
            ctx.log("Нет изображения, кадр однотонный или видна только рябь. Повторяю снимок…", "warn")
        ctx.rep.status(f"Ждём изображение тепловизора · до {math.ceil(left)} с")
        ctx.sleep(min(2, left))
    ctx.log("Тепловизор не дал различимого изображения. Проверьте картинку и повторите этап", "error")
    return False


def _review_thermal(ctx, cam, path, caption, *, before=None, on_retake=None, operator=False):
    while True:
        answer = review(ctx, "thermal", [path], [caption], operator=operator, before=before, retake=True)
        if answer != "retake":
            return answer
        ctx.log("Оператор запросил новый снимок тепловизора", "event")
        ctx.sleep(2)
        if ctx.info.get("serial") and cam.serial() != ctx.info["serial"]:
            raise StepError("Перед пересъёмкой изменился серийный номер")
        if not _thermal_snapshot(ctx, cam, path):
            raise StepError("Пересъёмка: нет различимого изображения тепловизора")
        if on_retake:
            on_retake()
        operator = True


def step_zoom(ctx):
    s = ctx.s
    if "repair_steps" not in ctx.info and ctx.ip != s.new_ip and ca.is_online(s.new_ip):
        ctx.ip = s.new_ip
    cam = ctx.connect(s.root_user, s.root_password)
    if "repair_steps" in ctx.info and cam.serial() != ctx.info["serial"]:
        raise StepError("Перед проверкой зума изменился серийный номер")
    if not ctx.info.get("serial"):
        ok_sn, sn = cam.call_ok("magicBox.getSerialNo")
        if ok_sn and isinstance(sn, dict) and sn.get("sn"):
            ctx.info["serial"] = sn["sn"]
            identified(ctx, sn["sn"])
    ver = cam.firmware_version()
    ctx.info["firmware"] = ver.get("Version")
    if s.expected_fw_version and ver.get("Version") != s.expected_fw_version:
        raise StepError(f"Прошивка {ver.get('Version')}, ожидалась {s.expected_fw_version}")
    ctx.step_progress(10, "Проверка ориентации")
    # Автоматические замечания собираем до конца этапа. «Брак» оператора прерывает его сразу.
    errors = []
    try:
        arrow_ok = check_orientation(ctx, cam, tag="zoom")
    except StepError as e:
        arrow_ok = False
        errors.append(str(e))
        ctx.log(f"{e} — снимки зума всё равно будут показаны", "error")
    thermal_shot = ctx.shot("thermal.jpg")
    ok = _thermal_snapshot(ctx, cam, thermal_shot)
    if not ok and ("thermal" in s.enabled_steps() or ctx.info.get("thermal_fw_date")):
        raise StepError("Нет изображения тепловизора или кадр однотонный. Повторите проверку")
    if "thermal" in s.enabled_steps() or ok:
        ctx.log("Тепловизор выдаёт картинку" if ok else "Нет картинки с тепловизора",
                "ok" if ok else "warn")
    if ok:
        ctx.step_progress(20, "Проверка картинки тепловизора")
        if not _review_thermal(ctx, cam, thermal_shot, "Тепловизор"):
            errors.append("Тепловизор: брак картинки (шум)")
    ctx.step_progress(30, "Проверка зума")
    ok, problems = zoom_cycle(ctx, cam, "1")
    if not ok:
        for p in problems:
            ctx.log(p, "warn")
        ctx.log("Lens Init и повторная проверка", "event")
        cam.call("ptz.start", {"code": "ThermalLensInit", "arg1": 0, "arg2": 0, "arg3": 0}, obj=cam.ptz_object())
        ctx.sleep(5)
        _wait_lens_idle(ctx, cam, 25)
        ok, problems = zoom_cycle(ctx, cam, "2")
    ctx.step_progress(90, "Оценка зума")
    z = ctx.last_zoom
    # стрелка не подтвердила ориентацию — снимки зума смотрит оператор (модель не решает за него)
    good = review(ctx, "zoom", z["images"], ["До", "Приближение", "После"],
                  extra={"z": list(z["z"]), "problems": len(problems)}, rule_ok=ok, problems=problems,
                  operator=not arrow_ok)
    if not good:
        errors.append("Зум/фокус: " + ("; ".join(problems) if problems else "брак по снимкам"))
    if errors:
        raise StepError("; ".join(errors))
    if problems:
        ctx.log("Замечания автоматики к зуму сняты оценкой снимков", "warn")
    ctx.log("Зум и фокус в порядке", "ok")


# ---------- оценка снимков оператором / обученной моделью ----------
def review(ctx, kind, images, captions, extra=None, rule_ok=True, problems=(), operator=False, before=None, retake=False):
    """Хорошо ли на снимках. Режим s.review_mode: off — только правила; ask — всегда оператор;
    auto — модель, если обучена и уверена (для «хорошо» — ещё и правила согласны), иначе оператор.
    operator=True — показать оператору при любом режиме, кроме off (итоговая проверка: подтверждает
    человек, мнение моделей — подсказкой в окне). Ответ оператора сохраняется в набор данных."""
    from . import learn
    s = ctx.s
    mode = getattr(s, "review_mode", "auto")
    if mode == "off":
        return rule_ok
    if operator:
        mode = "ask"
    title = learn.KINDS[kind]
    try:
        feats = learn.features(kind, images, extra)
    except Exception as e:
        ctx.log(f"{title}: снимки не проанализированы ({e})", "warn")
        feats = None
    lr = learn.get(s.dataset_dir())
    prob = lr.predict(kind, feats) if feats else None
    ready = lr.stats(kind).get("ready")
    if prob is not None:
        ctx.log(f"{title}: модель — «хорошо» с вероятностью {prob * 100:.0f}%"
                + ("" if ready else " (модель ещё учится)"))
    # вторая модель — нейросеть (тепловизор): «хорошо» сама — только если согласны обе
    net = lr.predict_net(kind, images) if getattr(s, "net_enabled", True) else None
    if net is not None:
        ctx.log(f"{title}: нейросеть — «хорошо» с вероятностью {net * 100:.0f}%")
    # снимок за пределами всего, что модель видела среди хороших, — она одна «хорошо» не ставит
    odd = list(dict.fromkeys(lr.unfamiliar(kind, feats))) if feats else []
    if odd:
        ctx.log(f"{title}: необычный снимок — " + "; ".join(odd), "warn")
    if net is not None and prob is not None and net <= learn.AUTO_LO and prob >= learn.AUTO_HI:
        odd.append("нейросеть видит брак, основная модель — нет")
        ctx.log(f"{title}: модели не согласны (основная {prob * 100:.0f}%, нейросеть {net * 100:.0f}%) — "
                "решит оператор", "warn")
    if mode == "auto" and ready and prob is not None:
        net_ok = net is None or net >= learn.AUTO_HI
        if prob >= learn.AUTO_HI and net_ok and rule_ok and not odd:
            ctx.log(f"{title}: модель — в порядке ({prob * 100:.0f}%"
                    + (f", нейросеть {net * 100:.0f}%)" if net is not None else ")"), "ok")
            return True
        if prob <= learn.AUTO_LO or (net is not None and net <= learn.AUTO_LO and prob < learn.AUTO_HI):
            ctx.log(f"{title}: модель — БРАК (основная {(1 - prob) * 100:.0f}%"
                    + (f", нейросеть {(1 - net) * 100:.0f}%)" if net is not None else ")"), "error")
            return False
    hint = []
    if feats:
        hint.append(learn.describe(kind, feats))
    if problems:
        hint.append("Автоматика: " + "; ".join(problems))
    if odd:
        hint.append("Необычно: " + "; ".join(odd))
    if prob is not None:
        hint.append(f"Модель: «хорошо» {prob * 100:.0f}%" + ("" if ready else " — ещё учится, мало примеров")
                    + (f" · Нейросеть: {net * 100:.0f}%" if net is not None else ""))
    req = {"kind": kind, "title": title, "number": ctx.number, "serial": ctx.info.get("serial", ""),
           "images": list(images), "captions": list(captions), "hint": "\n".join(hint), "prob": prob}
    if kind == "thermal":                                   # + увеличенный центр: лёгкая рябь видна
        req["retake"] = retake
        req["images"], caps = learn.display(kind, images)
        req["captions"] = [captions[0] if captions else caps[0]] + caps[1:]   # «…после перезагрузки» и т. п.
        if before:
            req["images"].insert(0, before)
            req["captions"].insert(0, "До ожидания")
            req["question"] = "Сравните снимки. Есть ли шум или другие дефекты на повторном кадре?"
    ctx.rep.status(f"Оцените снимки: {title.lower()}")
    ctx.log(f"{title}: ждём оценку оператора", "event")
    ctx.rep.sound("attention")
    ans = ctx.rep.ask_review(req, ctx.stop)
    ctx.rep.status("Прошивка")
    if ans == "stop" or ctx.stop.is_set():
        raise ca.Cancelled()
    if retake and ans == "retake":
        return ans
    if ans not in ("good", "bad"):                          # без интерфейса — модель или правила
        return prob >= 0.5 if prob is not None else rule_ok
    good = ans == "good"
    ctx.log(f"{title}: оператор — {'всё хорошо' if good else 'БРАК'}", "ok" if good else "error")
    if feats:
        try:
            lr.add(kind, os.path.normpath(images[0]), images, feats, good,
                   {"serial": ctx.info.get("serial", ""), "extra": extra or {}, "by": "operator"})
            st = lr.stats(kind)
            ctx.log(f"Пример сохранён для обучения: хороших {st['n_good']}, брака {st['n_bad']}"
                    + (f", точность модели {st['accuracy'] * 100:.0f}%" if st.get("accuracy") is not None else ""))
        except OSError as e:
            ctx.log(f"Пример для обучения не сохранён: {e}", "warn")
    if not good:
        ctx.info["operator_defect"] = True
        reason = "Зум/фокус" if kind == "zoom" else captions[0]
        raise StepError(f"{reason}: оператор отметил брак на снимке")
    return good


# ---------- итоговая проверка: всё ли сохранилось и применилось ----------
# Настройки бэкапа, которые программа НАМЕРЕННО меняет после импорта (их сверяем отдельно):
#   Network — новый IP/шлюз; AutoMaintain.AutoRebootEnable — выключаем; Comm.TransEnable — канал тепловизора.
CONFIG_SKIP = {"Network"}
# Bonjour.Name — серийный номер камеры, с которой снят бэкап (у каждой камеры свой).
CONFIG_SKIP_FIELDS = {"AutoMaintain": {"AutoRebootEnable"}, "Comm": {"TransEnable"}, "Bonjour": {"Name"}}


def config_diff(expected, actual, path="", skip_fields=frozenset(), out=None, limit=20):
    """Сравнивает значение из бэкапа с прочитанным из камеры. Лишние поля камеры не считаются
    расхождением (камера отдаёт больше, чем в бэкапе). Возвращает список (путь, ожидалось, на камере)."""
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            out.append((path, "{…}", actual))
            return out
        for k, v in expected.items():
            if k in skip_fields:
                continue
            if k not in actual:
                out.append((f"{path}.{k}", v, "нет"))
            else:
                config_diff(v, actual[k], f"{path}.{k}", skip_fields, out, limit)
    elif isinstance(expected, list):
        if not isinstance(actual, list):
            out.append((path, "[…]", actual))
            return out
        for i, v in enumerate(expected):
            if i >= len(actual):
                out.append((f"{path}[{i}]", v, "нет"))
            else:
                config_diff(v, actual[i], f"{path}[{i}]", skip_fields, out, limit)
    elif isinstance(expected, float) or isinstance(actual, float):
        try:
            if abs(float(expected) - float(actual)) > 1e-3:
                out.append((path, expected, actual))
        except (TypeError, ValueError):
            out.append((path, expected, actual))
    elif expected != actual:
        out.append((path, expected, actual))
    return out


_SENSITIVE_FIELD = re.compile(r"passw|pwd|secret|psk|token|key|community|credential|username", re.I)


def _diff_value(path, value):
    # При несовпадении типов в журнал мог попасть целый блок настроек.
    if _SENSITIVE_FIELD.search(path) or isinstance(value, (dict, list)):
        return "[СКРЫТО]"
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 40 else text[:39] + "…"


def compare_config(cam, backup):
    """Сверка всех настроек бэкапа с камерой. Возвращает (bad [(раздел, расхождения)],
    missing [разделы, которых камера не отдаёт], checked, absent_fields [полей нет в этой прошивке])."""
    bad, missing, checked, absent_fields = [], [], 0, []
    for name, value in backup.items():
        if name in CONFIG_SKIP:
            continue
        okc, table = cam.call_ok("configManager.getConfig", {"name": name})
        if not okc:
            missing.append(name)
            continue
        checked += 1
        diffs = config_diff(value, (table or {}).get("table"), name, CONFIG_SKIP_FIELDS.get(name, frozenset()),
                            limit=200)
        # поля, которого нет в этой прошивке, — не брак (на части заводских прошивок нет TourProId)
        absent = [d for d in diffs if d[2] == "нет"]
        diffs = [d for d in diffs if d[2] != "нет"]
        if absent:
            absent_fields.extend(p for p, _, _ in absent)
        if diffs:
            bad.append((name, diffs))
    return bad, missing, checked, absent_fields


def _open_for_view(s: Settings):
    """Вход в подключённую камеру для чтения: новый, затем заводской адрес; наш, затем заводской пароль.
    Возвращает (камера, адрес); нет связи или не подошёл пароль — CameraError."""
    ip = next((a for a in dict.fromkeys([s.new_ip, s.old_ip]) if a and ca.is_online(a)), None)
    if not ip:
        raise ca.CameraError(f"Камера не отвечает ни на {s.new_ip}, ни на {s.old_ip}")
    pwds = [p for p in dict.fromkeys([s.password, s.factory_password]) if p]
    if not pwds:
        raise ca.CameraError("Не заданы пароли камеры — введите их в настройках")
    for i, pwd in enumerate(pwds):                          # наш пароль, затем заводской (камера не прошита)
        cam = ca.Camera(ip)
        try:
            cam.login(s.admin_user, pwd)
            break
        except ca.CameraError as e:
            if e.code != ca.WRONG_PASSWORD or i == len(pwds) - 1:
                raise
    return cam, ip


def _read_thermal(cam, sleep=None, *, details=False, comm=None):
    """Реквизиты запрашиваем только для отчёта. Версия всегда берётся с самого ночника."""
    module = cam.thermal_module() if details else {}
    try:
        return {**module, "version": th.read_version(cam, sleep, comm=comm)}
    except (th.ThermalError, OSError) as exc:
        raise ca.CameraError(f"Прямой опрос тепловизора по LAN: {exc}") from exc


def check_firmware(s: Settings, what):
    """Версия прошивки: "day" — дневная камера, "thermal" — прямой опрос по временному каналу.
    Возвращает {ip, serial, version, expected, same}; same: True / False / None — сверить не с чем.
    Нет связи или не подошёл пароль — CameraError."""
    cam, ip = _open_for_view(s)
    try:
        out = {"ip": ip, "serial": cam.serial()}
        if what == "thermal":
            module = _read_thermal(cam, details=True)
            out["thermal_serial"] = _thermal_serial(module.get("serial"), out["serial"])
            ver = module.get("version") or ""
            same = th.version_matches(s.thermal_fw, ver)
            expected = th.expected_version(s.thermal_fw)
        else:
            ver = cam.firmware_version().get("Version") or ""
            expected = s.expected_fw_version or ""
            same = ver == expected if ver and expected else None
        out.update(version=ver, expected=expected, same=same)
        return out
    finally:
        cam.logout()


# разделы для просмотра, если файла конфигурации нет (камера отдаёт не все — лишние пропускаются)
VIEW_SECTIONS = ("General", "AutoMaintain", "Comm", "NTP", "Encode", "VideoColor", "VideoInMode", "VideoInOptions",
                 "VideoInFocus", "VideoInZoom", "VideoWidget", "RTSP", "Web", "DVRIP")


def _param_rows(section, expected, actual, compare, path=""):
    """Значения раздела построчно: (раздел, параметр, на камере, в файле, совпало).
    Совпало: True / False / None — не сверяется (своё у каждой камеры, нет в файле или в прошивке). Пароли скрыты."""
    none = _param_rows                                      # «значения нет» (None — допустимое значение параметра)
    rows = []

    def walk(exp, act, path, key, cmp_):
        ref = act if exp is none else exp
        if isinstance(ref, dict) and ref and (act is none or exp is none or isinstance(act, dict)):
            for k in ref:
                walk(none if exp is none else exp[k], none if act is none else act.get(k, none),
                     f"{path}.{k}" if path else str(k), str(k), cmp_ and k not in CONFIG_SKIP_FIELDS.get(section, ()))
            return
        if isinstance(ref, list) and ref and (act is none or exp is none or isinstance(act, list)):
            for i in range(len(ref)):
                walk(none if exp is none else exp[i], none if act is none else act[i] if i < len(act) else none,
                     f"{path}[{i}]", key, cmp_)
            return
        same = None if not cmp_ or exp is none or act is none else not config_diff(exp, act)
        hide = _SENSITIVE_FIELD.search(path or key)

        def display(value):
            if value is none:
                return "—"
            if hide and value not in ("", None):
                return "•••"
            return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

        rows.append((section, path or section, display(act), display(exp), same))
    walk(expected, actual, path, section, compare)
    return rows


def read_params(s: Settings):
    """Параметры камеры рядом с файлом конфигурации. Для ночника временно открывается канал.
    Возвращает {ip, serial, summary [(название, значение)], rows — см. _param_rows, note — почему не сверено}."""
    backup, note = None, ""
    try:
        with open(s.day_cfg, encoding="utf-8") as f:
            backup = json.load(f)
    except (OSError, ValueError, TypeError):
        pass
    if not isinstance(backup, dict):
        backup, note = {}, "Сверить не с чем: файл конфигурации не выбран или не читается"
    cam, ip = _open_for_view(s)
    try:
        rows, missing = [], []
        net = {}
        for name in dict.fromkeys(["Network", *(backup or VIEW_SECTIONS)]):
            okc, res = cam.call_ok("configManager.getConfig", {"name": name})
            if not okc:
                missing.append(name)
                continue
            table = (res or {}).get("table")
            if name == "Network":
                net = table if isinstance(table, dict) else {}
            cmp_ = name in backup and name not in CONFIG_SKIP
            rows += (_param_rows(name, backup[name], table, True) if cmp_ else
                     _param_rows(name, _param_rows, table, False))
        eth = net.get(net.get("DefaultInterface") or "eth0") or {}
        summary = [("IP-адрес", f"{eth.get('IPAddress') or '—'} / шлюз {eth.get('DefaultGateway') or '—'}"),
                   ("ПО дневной камеры", cam.firmware_version().get("Version") or "не сообщает"),
                   ("ПО тепловизора", _read_thermal(cam).get("version") or "не сообщает")]
        if backup and missing:
            summary.append(("Камера не отдаёт разделы", ", ".join(missing[:10]) + (" …" if len(missing) > 10 else "")))
        return {"ip": ip, "serial": cam.serial(), "summary": summary, "rows": rows, "note": note}
    finally:
        cam.logout()


def check_camera(s: Settings, log=lambda msg, kind="info": None, shot_dir=None, *, connected=None):
    """Проверка подключённой камеры с временным каналом к ночнику, без перезагрузки
    и без стрелки. Проверяются включённые в настройках этапы. Возвращает словарь:
      ip, serial, results [(пункт, ok, подробности)], start_step — с какого этапа прошивать
      (None — всё в порядке), error — проверить не удалось (нет связи, неизвестный пароль)."""
    out = {"ip": None, "serial": "", "results": [], "start_step": None, "error": "", "images": [],
           "zoom_images": [], "zoom": None}
    done = set(s.enabled_steps())
    need = []                                               # этапы, которые надо пройти заново

    def snaps(c, sn):
        """Снимки дневной и ночной камеры — показываются в окне итога проверки.
        Возвращает {канал: удалось}."""
        d = shot_dir or os.path.join(s.logs_dir(), "checks")
        os.makedirs(d, exist_ok=True)
        base = os.path.join(d, f"{re.sub(r'[^0-9A-Za-z_-]', '_', sn or 'camera')}_{datetime.now():%H%M%S}")
        got = {}
        for ch, title, suffix in ((1, "Дневная камера", "day"), (2, "Ночная камера (тепловизор)", "thermal")):
            path = f"{base}_{suffix}.jpg"
            got[ch] = c.snapshot(path, channel=ch)
            out["images"].append((title, path if got[ch] else ""))
            if not got[ch]:
                log(f"{title}: снимок не получен", "warn")
        return got

    def versions(day, mod, compared=False):
        """Версии прошивок — строкой в окне итога, даже если сверить не с чем."""
        out["thermal"] = mod
        if connected is None:
            out["thermal_serial"] = _thermal_serial(mod.get("serial"), out["serial"])
            log("S/N тепловизора: " + (out["thermal_serial"] or "не получен"), "info")
        night = mod.get("version") or "камера не сообщает"
        same = th.version_matches(s.thermal_fw, mod.get("version"))
        if mod.get("version") and same is None:
            night += " (сверить не с чем: нет файла прошивки или версии в его имени)"
        out["versions"] = [("Дневная камера", day or "камера не сообщает"), ("Тепловизор", night)]
        # сверка для окна итога: True / False / None — сверить не с чем
        out["versions_ok"] = {"Дневная камера": day == s.expected_fw_version if day and s.expected_fw_version else None,
                              "Тепловизор": same}
        if same is None:
            log(f"Версия ПО тепловизора: {night}", "warn")
        elif not compared:                                  # иначе строку с ✔ / ✖ напишет сам пункт проверки
            log(f"{'✔' if same else '✖'} Версия ПО тепловизора: {night} "
                f"(ожидалась {th.expected_version(s.thermal_fw)})", "ok" if same else "warn")

    def ok(name, cond, detail="", step=None):
        out["results"].append((name, bool(cond), detail))
        log(f"{'✔' if cond else '✖'} {name}{': ' + detail if detail else ''}", "ok" if cond else "error")
        if not cond and step:
            need.append(step)
        return cond

    ip = connected.ip if connected is not None else next(
        (a for a in dict.fromkeys([s.new_ip, s.old_ip]) if a and ca.is_online(a)), None)
    if not ip:
        out["error"] = f"Камера не отвечает ни на {s.new_ip}, ни на {s.old_ip}"
        return out
    out["ip"] = ip
    log(f"Камера на {ip}", "event")
    cam = connected if connected is not None else ca.Camera(ip)
    try:
        if connected is None:
            cam.login(s.admin_user, s.password)
    except ca.CameraError as e:
        if e.code != ca.WRONG_PASSWORD or s.factory_password == s.password:
            out["error"] = f"Не удалось войти в камеру: {e}"
            return out
        try:                                                # заводской пароль — камера не прошита
            fcam = ca.Camera(ip)
            fcam.login(s.admin_user, s.factory_password)
        except ca.CameraError as e2:
            out["error"] = f"Не подходит ни наш, ни заводской пароль {s.admin_user}: {e2}"
            return out
        try:
            out["serial"] = fcam.serial()
            ver = fcam.firmware_version().get("Version")
            versions(ver, _read_thermal(fcam, details=True))
            snaps(fcam, out["serial"])
        except (ca.CameraError, requests.RequestException) as e:
            out["error"] = f"Проверка прервана: {e}"
            return out
        finally:
            fcam.logout()
        ok(f"Пароль {s.admin_user} сменён", False, "на камере заводской пароль — камера не прошита")
        if ver:
            log(f"Версия ПО дневной камеры: {ver}")
        out["start_step"] = (s.enabled_steps() or [None])[0]
        return out
    try:
        ok(f"Вход {s.admin_user} с новым паролем", True)
        out["serial"] = sn = cam.serial()
        log(f"Камера {sn}", "ok")

        ver = cam.firmware_version().get("Version")
        if s.expected_fw_version and ("upgrade" in done or "zoom" in done):
            ok("Версия ПО дневной камеры", ver == s.expected_fw_version,
               f"{ver} (ожидалась {s.expected_fw_version})", "upgrade")
        else:
            log(f"Версия ПО дневной камеры: {ver}")
        comm = cam.get_config("Comm") if "thermal" in done else None
        mod = _read_thermal(cam, details=connected is None, comm=comm)
        versions(ver, mod, compared="thermal" in done)

        if "thermal" in done:
            rows = comm if isinstance(comm, list) else [comm]
            therm = next((r for r in rows if r.get("ProtocolName") == "Thermal"), None)
            out["channel_ok"] = ok("Прозрачный канал тепловизора выключен",
                                   therm is not None and not therm.get("TransEnable"),
                                   "нет порта Thermal" if therm is None else "", "thermal")
            same = th.version_matches(s.thermal_fw, mod.get("version"))
            if same is not None:
                ok("Версия ПО тепловизора", same,
                   f"{mod['version']} (ожидалась {th.expected_version(s.thermal_fw)})", "thermal")
        if connected is None:  # на линии снимки и оценка идут на этапах zoom и verify
            got = snaps(cam, sn)
            if "thermal" in done or "zoom" in done:
                ok("Тепловизор выдаёт картинку", got[2], "", "thermal")

        if "config" in done or "upgrade" in done:
            ok("Auto Reboot выключен", not cam.get_config("AutoMaintain").get("AutoRebootEnable"), "", "config")

        if "config" in done:
            try:
                with open(s.day_cfg, encoding="utf-8") as f:
                    backup = json.load(f)
            except (OSError, ValueError) as e:
                backup = None
                log(f"Файл конфигурации не прочитан ({e}) — настройки не сверены", "warn")
            if connected is not None and not isinstance(backup, dict):
                raise StepError("Не удалось прочитать профиль конфигурации для сверки")
            if isinstance(backup, dict):
                bad, missing, checked, _ = compare_config(cam, backup)
                total = len(backup) - len(CONFIG_SKIP & set(backup))
                if connected is not None and total and not checked:
                    raise StepError("Камера не вернула ни одного раздела конфигурации для сверки")
                ok(f"Конфигурация совпадает ({checked} из {total} настроек)", not bad,
                   f"расхождения в {len(bad)}: " + ", ".join(n for n, _ in bad[:8]) if bad else "", "config")
                for name, diffs in bad[:5]:
                    for field, expected, actual in diffs[:3]:
                        log(f"   {field}: в файле {_diff_value(field, expected)}, "
                            f"на камере {_diff_value(field, actual)}", "warn")
                if missing:
                    log(f"Камера не отдаёт {len(missing)} настроек из файла: {', '.join(missing[:10])}", "warn")

        if "user" in done:
            users = {u.get("Name"): u for u in (cam.call("userManager.getUserInfoAll") or {}).get("users", [])}
            root = users.get(s.root_user)
            if ok(f"Пользователь {s.root_user} есть, группа admin",
                  root is not None and root.get("Group") == "admin",
                  "нет" if root is None else "" if root.get("Group") == "admin" else f"группа {root.get('Group')}",
                  "user"):
                try:
                    rc = ca.Camera(ip)
                    rc.login(s.root_user, s.root_password)
                    rc.logout()
                    ok(f"Вход {s.root_user} с его паролем", True)
                except ca.CameraError as e:
                    ok(f"Вход {s.root_user} с его паролем", False, str(e), "user")

        if "ip" in done:
            net = cam.get_config("Network")
            eth = net.get(net.get("DefaultInterface") or "eth0", {})
            ok("IP-адрес и шлюз", eth.get("IPAddress") == s.new_ip and eth.get("DefaultGateway") == s.new_gw,
               f"{eth.get('IPAddress')} / шлюз {eth.get('DefaultGateway')}", "ip")
    except (ca.CameraError, requests.RequestException) as e:
        out["error"] = f"Проверка прервана: {e}"
    finally:
        if connected is None:
            cam.logout()
    out["required_steps"] = [st for st in STEP_ORDER if st in need]
    if need:
        out["start_step"] = min(need, key=STEP_ORDER.index)
    failed = [r for r in out["results"] if not r[1]]
    log(f"Проверка: {len(out['results']) - len(failed)} из {len(out['results'])} пунктов в порядке",
        "error" if failed or out["error"] else "ok")
    return out


def _thermal_check_number(logs: str) -> int:
    """Общий счётчик линий, сохраняется между запусками флешера."""
    root = Path(logs)
    root.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "thermal_checks.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS counter (id INTEGER PRIMARY KEY, n INTEGER NOT NULL)")
        db.execute("INSERT OR IGNORE INTO counter VALUES (1, 0)")
        db.execute("UPDATE counter SET n = n + 1 WHERE id = 1")
        return int(db.execute("SELECT n FROM counter WHERE id = 1").fetchone()[0])


def _wait_thermal_repeat(ctx: Context, deadline: float, duration: int) -> None:
    """Отсчёт от первого кадра, включая время его оценки оператором."""
    while (left := deadline - time.monotonic()) > 0:
        seconds = math.ceil(left)
        ctx.step_progress(35 + (duration - seconds) * 30 // duration,
                          f"Ночник {seconds // 60:02}:{seconds % 60:02}")
        ctx.sleep(min(1.0, left))
    ca.check(ctx.stop)
    ctx.step_progress(65, "Повторный снимок")


def _thermal_control(ctx, cam, sn, ok, *, rebooted=False):
    """Единственный отсчёт от первого пригодного контрольного кадра."""
    first = ctx.shot("verify_thermal.jpg")
    if not ok("Тепловизор выдаёт картинку", _thermal_snapshot(ctx, cam, first)):
        raise StepError("Нет изображения тепловизора или кадр однотонный. Повторите проверку")
    minutes = ctx.s.thermal_repeat_minutes
    duration = minutes * 60
    deadline = time.monotonic() + duration
    repeat_due = False
    if ctx.s.thermal_repeat_enabled:
        number = _thermal_check_number(ctx.s.logs_dir())
        every = ctx.s.thermal_repeat_every
        repeat_due = number % every == 0
        if not repeat_due:
            ctx.log(f"Ночная камера: проверка №{number}. Следующий повтор на проверке №{number + every - number % every}.", "info")
    else:
        ctx.log("Ночная камера: повторный снимок отключён в настройках.", "info")
    if repeat_due:
        ctx.log(f"Ночная камера: проверка №{number}. Повторный снимок через {minutes} мин. "
                "Не отключайте камеру.", "event")
    caption = "Тепловизор после перезагрузки" if rebooted else "Тепловизор, итоговая проверка"
    def restart_timer():
        nonlocal deadline
        deadline = time.monotonic() + duration

    if not ok("Тепловизор без шума (итоговая проверка)",
              _review_thermal(ctx, cam, first, caption, operator=True, on_retake=restart_timer)):
        raise StepError("Тепловизор: брак на первом контрольном снимке")
    if not repeat_due:
        return
    _wait_thermal_repeat(ctx, deadline, duration)
    cam = ctx.admin()
    if not sn or cam.serial() != sn:
        raise StepError("Повторный снимок: не подтверждён серийный номер исходной камеры")
    repeat = ctx.shot("verify_thermal_repeat.jpg")
    if not ok(f"Повторный снимок тепловизора через {minutes} мин", _thermal_snapshot(ctx, cam, repeat)):
        raise StepError("Повторный снимок: нет изображения тепловизора или кадр однотонный")
    if not ok(f"Тепловизор без шума через {minutes} мин",
              _review_thermal(ctx, cam, repeat, f"Через {minutes} мин", operator=True, before=first)):
        raise StepError(f"Тепловизор: не пройдена проверка без шума через {minutes} мин")
    ctx.step_progress(70, "Контрольные снимки проверены")


def _verify_reboot(ctx):
    ctx.step_progress(5, "Перезагрузка камеры")
    ctx.log("Перезагрузка камеры перед проверкой", "event")
    ctx.admin().call_ok("magicBox.reboot")
    ctx.cam = None
    ca.wait_offline(ctx.ip, 120, ctx.stop)
    ctx.sleep(5)
    if not ca.wait_online(ctx.ip, ctx.s.reboot_timeout, ctx.stop):
        raise StepError("Камера не вернулась после перезагрузки")
    ca.wait_login_ready(ctx.ip, 120, ctx.stop)


def step_verify(ctx):
    s = ctx.s
    done = set(s.enabled_steps())
    if ctx.info.get("config_imported"):
        done.add("config")
    results = []                                            # (пункт, ok, подробности)

    def ok(name, cond, detail=""):
        results.append((name, bool(cond), detail))
        ctx.log(f"{'✔' if cond else '✖'} {name}{': ' + detail if detail else ''}", "ok" if cond else "error")
        return cond

    ip = s.new_ip if "ip" in done else ctx.ip
    if ctx.ip != ip and not ca.is_online(ip) and ca.is_online(ctx.ip):
        ip = ctx.ip
    ctx.ip = ip

    # 1. перезагрузка — проверяем, что всё записано в постоянную память
    if s.verify_reboot:
        _verify_reboot(ctx)
        ok("Камера вернулась после перезагрузки", True, ip)
    ctx.step_progress(30, "Сверка настроек")

    # 2. вход admin с новым паролем
    try:
        cam = ctx.connect(s.admin_user, s.password)
        ok(f"Вход {s.admin_user} с новым паролем", True)
    except ca.CameraError as e:
        ok(f"Вход {s.admin_user} с новым паролем", False, str(e))
        raise StepError("Итоговая проверка: не удалось войти с новым паролем")
    sn = cam.serial()
    if "repair_steps" in ctx.info and sn != ctx.info["serial"]:
        raise StepError("Серийный номер после перезагрузки изменился")
    ctx.info.setdefault("serial", sn)
    _remember_thermal_serial(ctx, cam)

    # 3. версия ПО
    ver = cam.firmware_version().get("Version")
    ctx.info["firmware"] = ver
    if s.expected_fw_version:
        ok("Версия ПО дневной камеры", ver == s.expected_fw_version, f"{ver} (ожидалась {s.expected_fw_version})")

    # 4. тепловизор
    if "thermal" in done:
        comm = cam.get_config("Comm")
        rows = comm if isinstance(comm, list) else [comm]
        therm = next((r for r in rows if r.get("ProtocolName") == "Thermal"), None)
        ok("Прозрачный канал тепловизора выключен", therm is not None and not therm.get("TransEnable"),
           "нет порта Thermal" if therm is None else "")
    # Сразу после записи камера может ещё сообщать предыдущую версию.
    if "thermal" in done or "zoom" in done or ctx.info.get("thermal_fw_date"):
        _thermal_control(ctx, cam, sn, ok, rebooted=s.verify_reboot)
        cam = ctx.admin()
    ctx.log("Итоговая проверка: читаю версию прошивки тепловизора", "event")
    ver = _read_thermal(cam, ctx.sleep).get("version") or ""
    ctx.info["thermal_fw"] = ver
    expected = th.expected_version(s.thermal_fw)
    same = th.version_matches(s.thermal_fw, ver)
    detail = f"на камере: {ver or 'нет ответа'}, ожидается: {expected or 'не задана'}"
    if ctx.info.get("thermal_fw_date") and expected and same is None:
        status, level = "не удалось подтвердить версию после записи", "error"
    elif same is None:
        reason = ("камера не сообщила версию" if not ver else
                  "нет версии в имени файла" if s.thermal_fw else "файл прошивки не выбран")
        status, level = f"не проверена ({reason})", "warn"
    elif same:
        status, level = "совпадает", "ok"
    elif ctx.info.get("thermal_fw_date"):
        status, level = "не совпадает после записи", "error"
    elif "thermal" not in done:
        status, level = "не совпадает (этап прошивки тепловизора выключен)", "warn"
    elif not s.verify_reboot and "repair_steps" not in ctx.info:
        status, level = "не совпадает (без перезагрузки возможна прежняя версия)", "warn"
    else:
        status, level = "не совпадает", "error"
    if level == "warn":
        ctx.log(f"Версия ПО тепловизора: {detail} — {status}", level)
    else:
        ok("Версия ПО тепловизора", bool(same), f"{detail} — {status}")
    # 5. Auto Reboot
    if "config" in done or "upgrade" in done:
        ok("Auto Reboot выключен", not cam.get_config("AutoMaintain").get("AutoRebootEnable"))

    # 6. конфигурация из бэкапа применилась
    if "config" in done:
        try:
            with open(s.day_cfg, encoding="utf-8") as f:
                backup = json.load(f)
        except (OSError, ValueError) as e:
            backup = None
            ok("Конфигурация: файл бэкапа прочитан", False, str(e))
        if isinstance(backup, dict):
            bad, missing, checked, absent_fields = compare_config(cam, backup)
            ok(f"Конфигурация применилась ({checked} из {len(backup) - len(CONFIG_SKIP & set(backup))} настроек)",
               not bad, f"расхождения в {len(bad)}: " + ", ".join(n for n, _ in bad) if bad else "")
            for name, diffs in bad:
                for field, expected, actual in diffs[:5]:
                    ctx.log(f"   {field}: в бэкапе {_diff_value(field, expected)}, "
                            f"на камере {_diff_value(field, actual)}", "warn")
            if missing:
                ctx.log(f"Камера не отдаёт {len(missing)} настроек из бэкапа: {', '.join(missing[:10])}", "warn")
            if absent_fields:
                ctx.log(f"В прошивке камеры нет {len(absent_fields)} полей из бэкапа (не брак): "
                        f"{', '.join(absent_fields[:6])}{'…' if len(absent_fields) > 6 else ''}", "warn")

    # 7. пользователь root
    if "user" in done:
        users = {u.get("Name"): u for u in cam.call("userManager.getUserInfoAll")["users"]}
        root = users.get(s.root_user)
        ok(f"Пользователь {s.root_user} есть, группа admin", root is not None and root.get("Group") == "admin",
           "нет" if root is None else f"группа {root.get('Group')}")
        if root is not None:
            try:
                ca.Camera(ip).login(s.root_user, s.root_password)
                ok(f"Вход {s.root_user} с его паролем", True)
            except ca.CameraError as e:
                ok(f"Вход {s.root_user} с его паролем", False, str(e))

    # 8. сеть
    if "ip" in done:
        net = cam.get_config("Network")
        eth = net.get(net.get("DefaultInterface") or "eth0", {})
        ok("IP-адрес и шлюз сохранены", eth.get("IPAddress") == s.new_ip and eth.get("DefaultGateway") == s.new_gw,
           f"{eth.get('IPAddress')} / шлюз {eth.get('DefaultGateway')}")
        if s.old_ip != s.new_ip:
            ok("На заводском адресе камеры больше нет", not ca.is_online(s.old_ip), s.old_ip)

    # 9. картинка после перезагрузки
    if "zoom" in done:
        ctx.step_progress(85, "Проверка картинки")
        try:
            # после перезагрузки объектив инициализируется — даём ему время и ждём остановки зума/фокуса
            try:
                _wait_lens_idle(ctx, cam, 30)
            except ca.CameraError:
                pass
            if check_orientation(ctx, cam, tag="verify", timeout=60):
                ok("Картинка не перевёрнута", True)
            else:
                ctx.log("Ориентация после перезагрузки не проверена — стрелка не найдена", "warn")
        except StepError as e:
            ok("Картинка не перевёрнута", False, str(e))

    failed = [r for r in results if not r[1]]
    ctx.log(f"Итоговая проверка: {len(results) - len(failed)} из {len(results)} пунктов в порядке",
            "error" if failed else "ok")
    ctx.info["verify"] = [(n, k) for n, k, _ in results]
    if failed:
        raise StepError("Не прошли: " + "; ".join(n + (f" ({d})" if d else "") for n, _, d in failed))


STEP_FUNCS = {"login": step_login, "thermal": step_thermal, "upgrade": step_upgrade, "config": step_config,
              "user": step_user, "ip": step_ip, "zoom": step_zoom, "verify": step_verify}


# ============================== запуск ==============================
def steps_from(s: Settings, start_step=None, only=None):
    """Включённые этапы, начиная с start_step (None — все). only — только эти этапы
    (отдельная прошивка ночника / дневной камеры), независимо от настроек."""
    selected = set(only or s.enabled_steps())
    if selected.intersection(("upgrade", "thermal")):
        selected.add("config")
    steps = [st for st in STEP_ORDER if st in selected]
    if not start_step:
        return steps
    order = STEP_ORDER.index(start_step)
    return [st for st in steps if STEP_ORDER.index(st) >= order]


def validate_files(s: Settings, start_step=None, only=None):
    """Проверка файлов ДО подключения камеры — только для этапов, которые будут выполняться.
    Список проблем (пустой — всё в порядке)."""
    steps, errs = steps_from(s, start_step, only), []
    params = s.missing_params()
    if params:
        errs.append("Нет параметров прошивки с сайта (" + ", ".join(params) + ") — заполните «Профиль камер» "
                    "на сайте и обновите профиль (параметры в программе не хранятся)")
    missing = s.missing_passwords()
    if missing:
        errs.append("Не заданы пароли камеры (Настройки → учётные записи): " + ", ".join(missing))
    if "upgrade" in steps and not os.path.isfile(s.day_fw):
        errs.append(f"Не выбран/не найден файл прошивки дневной камеры: {s.day_fw}")
    if "config" in steps and not os.path.isfile(s.day_cfg):
        errs.append(f"Не выбран/не найден файл конфигурации дневной камеры: {s.day_cfg}")
    if "thermal" in steps:
        try:
            th.load_image(s.thermal_fw)
        except th.ThermalError as e:
            errs.append(str(e))
    if not steps:
        errs.append("Не выбран ни один этап" if not start_step else
                    f"Начиная с этапа «{STEP_TITLES.get(start_step, start_step)}» нет включённых этапов")
    return errs


def _repair_plan(ctx):
    """Сверяем именно подключённую камеру, без поиска другой на соседнем адресе."""
    ctx.log("Повторная проверка камеры: сверка с профилем", "event")
    result = check_camera(ctx.s, ctx.log, connected=ctx.admin())
    if result["error"]:
        raise StepError(result["error"])
    if not result["serial"] or result["serial"] != ctx.info["serial"]:
        raise StepError("При сверке изменился серийный номер камеры")
    ca.check(ctx.stop)
    needed = set(result["required_steps"])
    disabled = needed.difference(ctx._steps)
    if disabled:
        raise StepError("Требуется отключённый этап: " + ", ".join(STEP_TITLES[k] for k in disabled))
    if result.get("channel_ok") is False:
        th.set_thermal_trans(ctx.admin(), False)
        ctx.log("Выключен прозрачный канал тепловизора", "ok")
        ctx.info["channel_fixed"] = True
        if result["versions_ok"]["Тепловизор"] is not False:
            needed.discard("thermal")
    return needed


def run_device(s: Settings, rep: Reporter, stop, dev_dir, start_ip=None, start_step=None, number=None,
               fresh=False, only=None, expected_serial=None, thermal_date=None, config_pending=False):
    """Включённые этапы для одной камеры, начиная с start_step (продолжение после ошибки —
    пройденные этапы не повторяются). fresh — запуск с выбранного этапа (пропущенные показываются
    как «пропущено», а не «пройдено»). only — только эти этапы (вход нашим или заводским паролем).
    Возвращает (ok, info); при ошибке info['failed_step']."""
    os.makedirs(dev_dir, exist_ok=True)
    ctx = Context(s, rep, stop, dev_dir)
    if start_ip:
        ctx.ip = start_ip
    ctx.resume_step = start_step
    ctx.expected_serial = expected_serial
    ctx.number = number
    ctx.flex_login = bool(only)
    steps = steps_from(s, None, only)
    if config_pending:
        ctx.info["config_pending"] = True
        if "config" not in steps:
            steps = [st for st in STEP_ORDER if st in steps or st == "config"]
    if thermal_date:
        ctx.info["thermal_fw_date"] = thermal_date
    control_only = "verify" not in steps and ("thermal" in steps or thermal_date)
    if control_only:
        steps.append("verify")
    ctx.begin(steps)                                     # прогресс считается по всем этапам
    first = 0
    if start_step:
        # этап мог быть выключен в настройках — начинаем со следующего включённого
        order = STEP_ORDER.index(start_step)
        first = next((i for i, st in enumerate(steps) if STEP_ORDER.index(st) >= order), len(steps))
        word = "Старт" if fresh else "Продолжение"
        ctx.log(f"{word} с этапа «{STEP_TITLES.get(start_step, start_step)}»", "event")
    for st in STEP_ORDER:
        if st not in steps:
            rep.stage(st, "skip")
        else:
            rep.stage(st, ("skip" if fresh else "done") if steps.index(st) < first else "pending")
    cur = None
    try:
        if only and steps[first:]:                       # отдельная прошивка: номер камеры — до начала
            cur = steps[first]
            sn = ctx.admin().serial()
            if expected_serial and sn != expected_serial:
                raise StepError("Подключена другая камера. Верните исходную для контроля")
            ctx.info["serial"] = sn
            identified(ctx, sn)
        needed = None
        for cur in steps[first:]:
            ca.check(stop)
            ctx._cur = cur
            if cur == "verify" and control_only and not ctx.info.get("thermal_fw_date"):
                rep.stage(cur, "skip")
                continue
            force_config = cur == "config" and ctx.info.get("config_pending")
            if needed is not None and cur not in ("zoom", "verify") and cur not in needed and not force_config:
                ctx.log(f"{STEP_TITLES[cur]}: расхождений не выявлено, пропускаем")
                rep.stage(cur, "skip")
                continue
            rep.stage(cur, "active")
            ctx.step_progress(0, STEP_TITLES[cur])
            ctx.log(f"▶ {STEP_TITLES[cur]}", "event")
            if cur == "verify" and control_only:
                ctx.info["thermal_control_only"] = True
                if s.verify_reboot:
                    _verify_reboot(ctx)
                cam = ctx.admin()
                sn = cam.serial()
                if not sn or sn != ctx.info.setdefault("serial", sn):
                    raise StepError("Не подтверждён серийный номер исходной камеры")
                _remember_thermal_serial(ctx, cam)
                checks = ctx.info["verify"] = []

                def record(name, passed):
                    checks.append((name, bool(passed)))
                    ctx.log(name, "ok" if passed else "error")
                    return passed

                _thermal_control(ctx, cam, sn, record, rebooted=s.verify_reboot)
                ver = _read_thermal(ctx.admin(), ctx.sleep).get("version") or ""
                ctx.info["thermal_fw"] = ver
                expected = th.expected_version(s.thermal_fw)
                detail = f"Версия ПО тепловизора: на камере: {ver or 'нет ответа'}, ожидается: {expected or 'не задана'}"
                if expected:
                    if not record(detail, th.version_matches(s.thermal_fw, ver)):
                        raise StepError("Не подтверждена версия ПО тепловизора после записи")
                else:
                    ctx.log(detail, "warn")
            else:
                STEP_FUNCS[cur](ctx)
            if cur in ("upgrade", "thermal"):
                ctx.info["config_pending"] = True
            elif cur == "config":
                ctx.info["config_pending"] = False
                ctx.info["config_imported"] = True
            if "repair_steps" in ctx.info:
                if cur not in ("login", "zoom", "verify"):
                    ctx.info["repair_steps"].append(cur)
                if cur in ("login", "upgrade", "config"):
                    needed = _repair_plan(ctx)
                elif needed is not None:
                    needed.discard(cur)
            rep.stage(cur, "done")
            ctx.step_progress(100, STEP_TITLES[cur])
        if ctx.info.get("config_pending"):
            raise StepError("После прошивки требуется импорт конфигурации")
        if "repair_steps" in ctx.info:
            if ("verify" not in steps or control_only) and _repair_plan(ctx):
                raise StepError("После исправления остались расхождения с профилем")
            ctx.info["repair_checked"] = bool(ctx.info.get("verify") or ctx.info["repair_steps"] or ctx.info.get("channel_fixed"))
        rep.progress(100, "Готово")
        ctx.log("Готово: " + ", ".join(STEP_TITLES[st] for st in steps[first:]) if only
                else "Камера прошита, настроена и проверена", "ok")
        return True, ctx.info
    except ca.Cancelled:
        rep.stage(cur, "error")
        ctx.log("Остановлено оператором", "warn")
        ctx.info["error"] = "остановлено"
        ctx.info["failed_step"] = cur
        return False, ctx.info
    except (ca.CameraError, th.ThermalError, StepError) as e:
        rep.stage(cur, "error")
        ctx.log(f"Ошибка на этапе «{STEP_TITLES.get(cur, cur)}»: {e}", "error")
        ctx.info["error"] = str(e)
        ctx.info["failed_step"] = cur
        return False, ctx.info
    except Exception as e:
        rep.stage(cur, "error")
        ctx.info["error"] = type(e).__name__
        ctx.log(f"Сбой на этапе «{STEP_TITLES.get(cur, cur)}»: {ctx.info['error']}", "error")
        ctx.info["failed_step"] = cur
        return False, ctx.info
    finally:
        if ctx.cam:
            ctx.cam.logout()
        ctx.close()


def _recover(s, rep, stop, number, dev_dir, ok, info, only=None, *, expected_serial=None):
    """После ошибки — пауза: оператор исправляет причину и решает, что дальше.
    «Продолжить с этапа» — та же камера, пройденные этапы не повторяются."""
    while not ok and not stop.is_set():
        failed = info.get("failed_step") or (steps_from(s, None, only) or STEP_ORDER)[0]
        rep.status("Ошибка — исправьте и продолжите")
        rep.sound("error")
        kind, step = rep.ask_after_error(number, failed, info.get("error", ""), stop, info.get("serial", ""),
                                         info.pop("operator_defect", False), info.get("thermal_serial", ""))
        if kind != "retry":
            if kind == "defect":
                info["defect_queued"] = True
            if kind == "skip":
                rep.log(f"Устройство №{number} пропущено оператором", "warn")
            break
        repeat_control = info.get("thermal_control_only") and step == "verify"
        pending = info.get("config_pending", False)
        if pending and (not step or STEP_ORDER.index(step) > STEP_ORDER.index("config")):
            step = "config"
        if only and step not in steps_from(s, None, only) and not repeat_control:
            step = steps_from(s, step, only)[0] if steps_from(s, step, only) else only[0]
        if expected_serial or "repair_steps" in info:
            step = "login"
            rep.log("Повторная сверка после ошибки: уже исправленные этапы пропускаются", "event")
        errs = validate_files(s, step, ["verify"] if repeat_control and step == "verify" else only)
        if pending and "config" not in steps_from(s, step, only):
            errs.extend(validate_files(s, "config", ["config"]))
        if errs:
            for e in errs:
                rep.log(e, "error")
            continue
        rep.status("Поиск камеры")
        # после смены IP камера уже на новом адресе — ищем на обоих
        prefer = s.ip_order(after_ip=STEP_ORDER.index(step) > STEP_ORDER.index("ip"))
        rep.log(f"Ищем камеру на {' / '.join(prefer)}…", "event")
        try:
            ip = ca.wait_online(prefer, 120, stop)
            if not ip:
                rep.log("Камера не отвечает ни на одном адресе — проверьте питание и кабель", "error")
                continue
            ca.wait_login_ready(ip, 90, stop)
        except ca.Cancelled:
            break
        rep.status("Прошивка")
        prev = info
        expected = prev.get("serial")
        ok, info = run_device(s, rep, stop, dev_dir, ip, start_step=step, number=number, only=only,
                              expected_serial=expected_serial or expected, thermal_date=prev.get("thermal_fw_date"),
                              config_pending=pending)
        if "repair_steps" in prev and info.get("serial") == prev.get("serial"):
            info["repair_steps"] = list(dict.fromkeys(prev["repair_steps"] + info.get("repair_steps", [])))
        for k, v in prev.items():
            if k == "thermal_serial" and info.get("serial") not in (None, prev.get("serial")):
                continue
            if k not in ("error", "failed_step", "verify"):
                info.setdefault(k, v)
    return ok, info


# ---------- паспорт прошивки: текстовый файл на каждую камеру ----------
PASSPORT_REGISTRY = "Прошитые камеры.txt"


def _fmt_dt(d):
    return d.strftime("%d.%m.%Y %H:%M:%S") if isinstance(d, datetime) else "—"


def write_passport(s: Settings, rep: Reporter, number, session_dir, dev_dir, ok, info):
    """После прошивки — текстовый файл с номером камеры, версиями прошивок дневной камеры
    и тепловизора и датами прошивки: <серийный номер>.txt в папке устройства и в папке
    сессии, плюс строка в общем списке «Прошитые камеры.txt» в папке журналов."""
    if not (info.get("day_fw_date") or info.get("thermal_fw_date")):
        return                                         # ничего не прошивалось — паспорт не нужен
    sn = info.get("serial") or f"без_номера_{number:03d}"
    day_ver = info.get("day_fw") or info.get("firmware") or "—"
    th_ver = info.get("thermal_fw") or "—"
    status = "УСПЕШНО" if ok else f"ОШИБКА — {info.get('error', '')}"
    lines = [
        f"Камера (серийный номер): {sn}",
        f"Устройство №: {number}",
        "",
        "Дневная камера",
        f"  Версия прошивки: {day_ver}",
        f"  Было до прошивки: {info.get('day_fw_before') or '—'}",
        f"  Дата прошивки: {_fmt_dt(info.get('day_fw_date')) if info.get('day_fw_date') else 'не прошивалась'}",
        f"  Файл: {os.path.basename(s.day_fw) if info.get('day_fw_date') else '—'}",
        "",
        "Ночная камера (тепловизор)",
        f"  Версия прошивки: {th_ver if info.get('thermal_fw_date') else '—'}",
        f"  Дата прошивки: {_fmt_dt(info.get('thermal_fw_date')) if info.get('thermal_fw_date') else 'не прошивалась'}",
        f"  Файл: {os.path.basename(s.thermal_fw) if info.get('thermal_fw_date') else '—'}",
        "",
        f"Результат: {status}",
        f"IP-адрес: {s.new_ip if 'ip' in s.enabled_steps() else s.old_ip}",
    ]
    from . import version_string
    lines.append(f"Записано: {_fmt_dt(datetime.now())}, Camera Flasher {version_string()}")
    text = "\n".join(lines) + "\n"
    safe = re.sub(r'[\\/:*?"<>|]', "_", sn)
    try:
        for d in (dev_dir, session_dir):
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, f"{safe}.txt"), "w", encoding="utf-8-sig") as f:
                f.write(text)
        reg = os.path.join(s.logs_dir(), PASSPORT_REGISTRY)
        new = not os.path.exists(reg)
        with open(reg, "a", encoding="utf-8-sig" if new else "utf-8") as f:
            if new:
                f.write("Серийный номер\tДневная: версия\tДневная: дата прошивки\t"
                        "Ночная: версия\tНочная: дата прошивки\tРезультат\n")
            f.write("\t".join([
                sn,
                day_ver if info.get("day_fw_date") else "—",
                _fmt_dt(info.get("day_fw_date")),
                th_ver if info.get("thermal_fw_date") else "—",
                _fmt_dt(info.get("thermal_fw_date")),
                "УСПЕШНО" if ok else "ОШИБКА"]) + "\n")
        rep.log(f"Паспорт прошивки записан: {os.path.join(session_dir, safe + '.txt')}", "ok")
    except OSError as e:
        rep.log(f"Не удалось записать паспорт прошивки: {e}", "error")


def run_line(s: Settings, rep: Reporter, stop, continuous=True, start_step=None, only=None, *, expected_serial=None):
    """Поточный режим: ждём камеру → прошиваем → ждём, пока её отключат → следующая.
    start_step — первая камера начинается с этого этапа (например, после перезапуска программы
    посреди камеры); следующие камеры на потоке проходят все этапы.
    only — отдельная прошивка (например, ["thermal"]): только эти этапы, одна камера, ищется
    на обоих адресах, вход нашим или заводским паролем."""
    if only:
        only = steps_from(s, only=only)
        start_step, continuous = None, False
    if start_step not in STEP_ORDER or start_step == (s.enabled_steps() or [None])[0]:
        start_step = None                                  # «с первого включённого» = обычный запуск
    errs = validate_files(s, start_step, only)
    if start_step and not errs and continuous:             # следующим камерам на потоке нужны все файлы
        errs = ["Для следующих камер на потоке: " + e for e in validate_files(s)]
    if errs:
        for e in errs:
            rep.log(e, "error")
        rep.status("Проверьте файлы")
        return
    session_dir = os.path.join(s.logs_dir(), datetime.now().strftime("%Y-%m-%d_%H-%M-%S"))
    first_ip = s.new_ip if steps_from(s, only=only)[0] == "zoom" else s.cam_ip()
    number = 0
    ip = first_ip
    try:
        while not stop.is_set():
            start = start_step if number == 0 else None
            rep.status("Ожидание устройства")
            rep.progress(0, "Ожидание устройства")
            if only:
                prefer = s.ip_order()
                rep.log(f"{', '.join(STEP_TITLES[st] for st in only)}: ожидание камеры на "
                        f"{' / '.join(prefer)}…", "event")
                ip = ca.wait_online(prefer, None, stop)
            elif start:
                # камера уже могла пройти смену IP — ищем на обоих адресах
                after_ip = STEP_ORDER.index(start) > STEP_ORDER.index("ip")
                prefer = s.ip_order(after_ip=after_ip)
                rep.log(f"Старт с этапа «{STEP_TITLES[start]}». Ожидание камеры на {' / '.join(prefer)}…", "event")
                ip = ca.wait_online(prefer, None, stop)
            elif s.enabled_steps()[0] == "login":
                prefer = list(dict.fromkeys(s.ip_order()))
                extra_ip = getattr(rep, "flashed_ip", None)
                if extra_ip and extra_ip not in prefer:
                    prefer.append(extra_ip)
                rep.log(f"Ожидание камеры на {' / '.join(prefer)}…", "event")
                ip = ca.wait_online(prefer, None, stop)
                if extra_ip and any(ca.is_online(addr) for addr in prefer if addr != ip):
                    rep.log("Отвечают несколько адресов. Оставьте подключённой одну камеру и повторите запуск", "error")
                    break
            else:
                rep.log(f"Ожидание камеры на {first_ip}…", "event")
                ca.wait_until(lambda: ca.is_online(first_ip), None, stop, 1)
                ip = first_ip
            with ca.holding(ip):                   # до отключения камеры — только через её сетевую карту
                rep.camera_online(ip, True)
                rep.sound("connected")
                rep.status("Камера найдена, готовим вход")
                ca.wait_login_ready(ip, 90, stop)

                number += 1
                rep.device_started(number)
                rep.status("Прошивка")
                t0 = time.time()
                dev_dir = os.path.join(session_dir, f"{number:03d}")
                ok, info = run_device(s, rep, stop, dev_dir, ip, start_step=start, number=number, fresh=bool(start),
                                      only=only, expected_serial=expected_serial)
                ok, info = _recover(s, rep, stop, number, dev_dir, ok, info, only, expected_serial=expected_serial)
                write_passport(s, rep, number, session_dir, dev_dir, ok, info)
                rep.sound("ok" if ok else "error")
                rep.device_finished(number, ok, time.time() - t0, info)
                if not continuous or stop.is_set():
                    break
                rep.status("Отключите камеру и подключите следующую")
                rep.log("Отключите камеру и подключите следующую", "event")
                ca.wait_until(lambda: not any(ca.is_online(a) for a in dict.fromkeys([s.old_ip, s.new_ip, ip])),
                              None, stop, 2)
                rep.camera_online(ip, False)
    except ca.Cancelled:
        pass
    rep.status("Остановлено" if stop.is_set() else "Готов к работе")
