"""Мост сигналов и фоновые потоки: линия, проверка, исправление, сайт, пинг, печать наклейки."""

import threading

from PySide6.QtCore import QObject, QThread, Signal

from .. import busy_hook
from .. import label as label_print
from ..api import Node
from ..fix import check_and_fix, fix_report_path, number_for
from ..line import Reporter, read_registry, run_line
from ..steps import Context, check


# ---------------- мост рабочего потока к окну ----------------

class Bridge(QObject, Reporter):
    sig_log = Signal(str, str)
    sig_stage = Signal(str, str)
    sig_status = Signal(str)
    sig_state = Signal(str, str)
    sig_started = Signal(int, str, str)
    sig_finished = Signal(int, str, bool, float, str)
    sig_ask = Signal(int, str, str)

    def __init__(self):
        QObject.__init__(self)
        self._answer = None
        self._ev = threading.Event()

    def log(self, msg, kind="info"):
        self.sig_log.emit(msg, kind)

    def stage(self, step, state):
        self.sig_stage.emit(step, state)

    def status(self, text):
        self.sig_status.emit(text)

    def module_state(self, state, text):
        self.sig_state.emit(state, text)

    def module_started(self, number, sn, ip):
        self.sig_started.emit(number, sn, ip)

    def module_finished(self, number, sn, ok, seconds, error=""):
        self.sig_finished.emit(number, sn, ok, seconds, error)

    def ask_error(self, number, step, error):
        self._ev.clear()
        self.sig_ask.emit(number, step, error)
        while not self._ev.wait(0.3):
            pass
        return self._answer

    def answer(self, a):
        self._answer = a
        self._ev.set()


class Worker(QThread):
    def __init__(self, t, gui, bridge, stop, number_override):
        super().__init__()
        self.t, self.gui, self.bridge, self.stop, self.number_override = t, gui, bridge, stop, number_override

    def run(self):
        busy_hook.enter()
        try:
            run_line(self.t, self.gui, self.bridge, self.stop, self.number_override)
        except Exception as e:                    # noqa: BLE001
            self.bridge.log(f"Внутренняя ошибка: {e!r}", "error")
        finally:
            busy_hook.leave()


def _shared_login():
    """Общий вход «УТИ Флешер» (uti.login, uti.session) или None — программа запущена отдельно."""
    try:
        from uti import login, session
    except ImportError:
        return None
    return login, session


class CheckWorker(QThread):
    line = Signal(str, str)                       # ход проверки (ожидание узлов, перезагрузка)
    done = Signal(object)

    def __init__(self, t, ip):
        super().__init__()
        self.t, self.ip = t, ip

    def run(self):
        busy_hook.enter()                         # модуль может перезагружаться — обновление программы ждёт
        try:
            res = check(Context(self.t, None, self.ip, lambda m, k="info": self.line.emit(m, k)), relink=True)
        except Exception as e:                    # noqa: BLE001
            res = str(e)
        finally:
            busy_hook.leave()
        self.done.emit(res)


class FixWorker(QThread):
    """Проверка → исправление расхождений → повторная проверка (manet/fix.py)."""
    line = Signal(str, str)
    done = Signal(object)

    def __init__(self, t, ip, logs_dir):
        super().__init__()
        self.t, self.ip, self.logs_dir = t, ip, logs_dir

    def run(self):
        try:
            ctx = Context(self.t, None, self.ip, lambda m, k="info": self.line.emit(m, k))
            ctx.number = number_for(ctx, read_registry())
            sn = ctx.node.device_info().get("deviceSn", "")
            rep = fix_report_path(self.logs_dir, ctx.number, sn)
            changes, left = check_and_fix(ctx, lambda m, k="info": self.line.emit(m, k), rep)
            self.done.emit((changes, left, rep, ctx.ip))
        except Exception as e:                    # noqa: BLE001
            self.done.emit(str(e))


class SiteThread(QThread):
    """fn() в фоне → done(результат или SiteError)."""
    done = Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as e:                    # noqa: BLE001
            self.done.emit(e)


class Pinger(QThread):
    """Где сейчас модуль: опрашивает все адреса-кандидаты параллельно и отдаёт первый отвечающий
    по порядку приоритета (или "" — нигде нет)."""
    result = Signal(str)

    def __init__(self, ips):
        super().__init__()
        self.ips = list(dict.fromkeys(filter(None, [ips] if isinstance(ips, str) else ips)))

    def run(self):
        if not self.ips:
            self.result.emit("")
            return
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=len(self.ips)) as ex:
            alive = list(ex.map(lambda ip: Node(ip).alive(1.5), self.ips))
        self.result.emit(next((ip for ip, ok in zip(self.ips, alive) if ok), ""))


class LabelWorker(QThread):
    """Печать наклейки модуля связи в фоне (powershell + USBPRINT занимает ~1–2 c)."""
    done = Signal(str, str, bool, str)             # sn, ip, ok, ошибка

    def __init__(self, sn, ip, feed_mm, freq):
        super().__init__()
        self.sn, self.ip, self.feed_mm, self.freq = sn, ip, feed_mm, freq

    def run(self):
        try:
            label_print.print_label(self.sn, self.ip, self.freq, feed_mm=self.feed_mm)
            self.done.emit(self.sn, self.ip, True, "")
        except Exception as e:                      # noqa: BLE001
            self.done.emit(self.sn, self.ip, False, str(e))
