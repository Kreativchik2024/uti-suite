"""Мост сигналов, фоновые потоки линии, пинг, профиль, синхронизация, звуки."""

import sys
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, QThread, Signal

from .. import __version__
from .. import camera_api as ca
from .. import busy_hook, learn
from ..pipeline import Reporter, run_line


# ------------------------------------------------------------------ звук
SOUNDS = {                                   # (частота Гц, длительность мс), 0 Гц — пауза
    "connected": [(1320, 90)],
    "ok": [(880, 140), (1175, 140), (1568, 220)],
    "error": [(330, 350), (0, 120), (330, 350), (0, 120), (262, 600)],
    "attention": [(988, 160), (0, 90), (988, 160)],
}


_sound_lock = threading.Lock()


def _uti_sound():
    try:
        from uti import sound                 # общий модуль звука УТИ Флешера (флажок «Звук» в стартовом окне)
        return sound
    except ImportError:                       # раздел без оболочки — свои сигналы ниже
        return None


def play_sound(event):
    """Сигнал в отдельном потоке (winsound.Beep блокирует) — окно и прошивка не ждут.
    В УТИ Флешере — через uti/sound.py: звучит, только если включены и «Звук» в стартовом окне, и звуки
    в настройках Камеры (её флажок проверяют места вызова)."""
    snd = _uti_sound()
    if snd is not None:
        snd.play(event)
        return
    seq = SOUNDS.get(event)
    if not seq or sys.platform != "win32":
        return

    def run():
        import winsound
        with _sound_lock:                    # сигналы не накладываются друг на друга
            for freq, ms in seq:
                try:
                    if freq:
                        winsound.Beep(freq, ms)
                    else:
                        time.sleep(ms / 1000)
                except Exception:            # нет звукового устройства — системный звук
                    try:
                        winsound.MessageBeep(winsound.MB_ICONHAND if event == "error" else winsound.MB_OK)
                    except Exception:
                        pass
                    return
    threading.Thread(target=run, daemon=True).start()


# ------------------------------------------------------------------ фоновая работа
class Bridge(QObject, Reporter):
    sig_log = Signal(str, str)
    sig_stage = Signal(str, str)
    sig_progress = Signal(int, str)
    sig_status = Signal(str)
    sig_dev_start = Signal(int)
    sig_dev_done = Signal(int, bool, float, dict)
    sig_online = Signal(str, bool)
    sig_error = Signal(int, str, str, str, bool, str)  # устройство, этап, ошибка, S/N, брак, S/N ночника
    sig_review = Signal(dict)                  # оценка снимков оператором
    sig_sound = Signal(str)
    sig_identified = Signal(object, str, object, bool)   # № устройства, серийный номер, признаки, «похоже, прошита»

    def previously_flashed(self, settings, serial):
        from .. import site
        api = site.Site(settings, timeout=5)
        try:
            chain = api.camera(serial)
            self.lookup_result = (serial, chain)
            return any(row.get("sheet") == site.FLASH_SHEET and not row.get("fault_code") for row in chain)
        except site.SiteError as exc:
            self.lookup_result = (serial, str(exc))
            return False
        finally:
            api.http.close()

    def camera_identified(self, number, serial, signs=(), likely=False):
        self.sig_identified.emit(number, serial, list(signs), bool(likely))

    def __init__(self):
        QObject.__init__(self)
        self.flashed_ip = FLASHED_IP
        self.lookup_result = None
        self._decided = threading.Event()
        self._decision = ("skip", None)
        self._reviewed = threading.Event()
        self._review = None

    def ask_review(self, req, stop):
        """Из рабочего потока: показывает снимки и ждёт «Всё хорошо» / «Брак»."""
        self._reviewed.clear()
        self.sig_review.emit(dict(req))
        while not self._reviewed.wait(0.2):
            if stop.is_set():
                return "stop"
        return self._review

    def review_decide(self, answer):
        self._review = answer
        self._reviewed.set()

    def ask_after_error(self, number, step, error, stop, serial="", operator_defect=False, thermal_serial=""):
        """Вызывается из рабочего потока: показывает панель ошибки и ждёт решения оператора."""
        self._decided.clear()
        self.sig_error.emit(number, step or "", error, serial or "", operator_defect, thermal_serial)
        while not self._decided.wait(0.2):
            if stop.is_set():
                return "stop", None
        return self._decision

    def decide(self, kind, step=None):
        """Вызывается из окна (кнопки панели ошибки)."""
        self._decision = (kind, step)
        self._decided.set()

    def log(self, msg, kind="info"):
        self.sig_log.emit(str(msg), kind)

    def stage(self, step, state):
        if step:
            self.sig_stage.emit(step, state)

    def progress(self, pct, text=""):
        self.sig_progress.emit(int(pct), text)

    def status(self, text):
        self.sig_status.emit(text)

    def device_started(self, number):
        self.sig_dev_start.emit(number)

    def device_finished(self, number, ok, seconds, info):
        self.sig_dev_done.emit(number, ok, seconds, dict(info))

    def camera_online(self, ip, online):
        self.sig_online.emit(ip, online)

    def sound(self, event):
        self.sig_sound.emit(event)


class Worker(QThread):
    def __init__(self, settings, bridge, stop, continuous, start_step=None, only=None, expected_serial=None):
        super().__init__()
        self.settings, self.bridge, self.stop, self.continuous = settings, bridge, stop, continuous
        self.start_step = start_step
        self.only = only
        self.expected_serial = expected_serial

    def run(self):
        busy_hook.enter()
        try:
            run_line(self.settings, self.bridge, self.stop, self.continuous, self.start_step, self.only,
                     expected_serial=self.expected_serial)
        except Exception as e:                      # чтобы окно не падало
            self.bridge.log(f"Сбой: {e}", "error")
        finally:
            busy_hook.leave()


FLASHED_IP = "192.0.2.10"


class Pinger(QThread):
    """Проверка адресов параллельно. На адресе прошитой камеры читаем только S/N."""
    result = Signal(list)
    detected = Signal(str)

    def __init__(self, ips, probe_user=None, *, user="admin"):
        super().__init__()
        self.ips = list(dict.fromkeys(ip for ip in ips if ip))
        self.probe_user = probe_user
        self.user = user

    def run(self):
        from concurrent.futures import ThreadPoolExecutor
        def present(ip):
            return ca.camera_present(ip, self.user)

        if len(self.ips) < 2:
            alive = list(map(present, self.ips))
        else:
            with ThreadPoolExecutor(max_workers=min(3, len(self.ips))) as ex:
                alive = list(ex.map(present, self.ips))
        online = [ip for ip, ok in zip(self.ips, alive) if ok]
        self.result.emit(online)
        if self.probe_user and FLASHED_IP in online:
            sn = ca.serial_from_realm(FLASHED_IP, self.probe_user)
            if sn and len(sn) <= 64 and all(c.isalnum() or c in "-_" for c in sn):
                self.detected.emit(sn)


class ProfileThread(QThread):
    """Профиль камер с сайта (прошивки, конфигурация, параметры) — в фоне: прошивка 65 МБ качается не в окне."""
    done = Signal(bool, str, object)                 # ok, текст, профиль

    def __init__(self, s, bridge):
        super().__init__()
        self.s, self.bridge = s, bridge

    def run(self):
        from .. import profile as cam_profile
        try:
            prof, got = cam_profile.download(self.s, log=lambda t: self.bridge.log(t, "event"))
            self.done.emit(True, ("скачано: " + ", ".join(got)) if got else "", prof)
        except Exception as e:                           # noqa: BLE001 — сеть, сайт, диск
            self.done.emit(False, str(e), None)


class SyncThread(QThread):
    """Обмен обучением с сервером в фоне: окно и прошивка не ждут сеть."""
    done = Signal(bool, str)
    last = {"ok": None, "text": "ещё не было", "time": ""}     # для окна «Обучение»

    def __init__(self, s):
        super().__init__()
        self.s = s

    def run(self):
        from .. import sync
        try:
            rep = sync.sync(self.s, learn.get(self.s.dataset_dir()), __version__)
            ok, text = True, sync.describe(rep)
        except Exception as e:                           # noqa: BLE001 — сеть, пароль, диск
            ok, text = False, f"{type(e).__name__}: {e}"
        SyncThread.last = {"ok": ok, "text": text, "time": datetime.now().strftime("%d.%m %H:%M:%S")}
        self.done.emit(ok, text)
