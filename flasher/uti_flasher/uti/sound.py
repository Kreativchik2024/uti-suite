"""Звуки потока для всех разделов: ok() / error() / attention() / connected().

Сигналы разные по рисунку, чтобы оператор различал их не глядя:
  connected — один короткий высокий «тик» (устройство появилось);
  ok        — три тона вверх (готово);
  error     — два низких длинных и ещё ниже (ошибка);
  attention — два одинаковых средних (нужно действие оператора).
Играются в отдельном потоке (winsound.Beep блокирует), не накладываются друг на друга, любые ошибки
глушатся. Не Windows или нет winsound — тишина. Вкл./выкл. — один флажок «Звук» в стартовом окне
(shell.json → "sound"), его читает enabled().
"""

import sys
import threading
import time

from . import prefs

TONES = {                                   # (частота Гц, длительность мс), 0 Гц — пауза
    "connected": [(1320, 90)],
    "ok": [(880, 140), (1175, 140), (1568, 220)],
    "error": [(330, 350), (0, 120), (330, 350), (0, 120), (262, 600)],
    "attention": [(988, 160), (0, 90), (988, 160)],
}

_lock = threading.Lock()
_enabled = None                             # None — ещё не читали shell.json


def enabled():
    """Флажок «Звук» из настроек оболочки (по умолчанию включён)."""
    global _enabled
    if _enabled is None:
        _enabled = bool(prefs.load().get("sound", True))
    return _enabled


def set_enabled(on):
    """Запомнить в памяти (сохраняет shell.json сама оболочка)."""
    global _enabled
    _enabled = bool(on)


def _beep_seq(seq):
    import winsound
    with _lock:                              # сигналы не накладываются
        for freq, ms in seq:
            try:
                if freq:
                    winsound.Beep(freq, ms)
                else:
                    time.sleep(ms / 1000)
            except Exception:                # noqa: BLE001 — нет звукового устройства и т. п.
                return


def play(event, force=False):
    """Сыграть сигнал event в фоне. Возвращает True, если сигнал запущен."""
    seq = TONES.get(event)
    if not seq or sys.platform != "win32" or not (force or enabled()):
        return False
    try:
        threading.Thread(target=_beep_seq, args=(seq,), daemon=True).start()
        return True
    except Exception:                        # noqa: BLE001
        return False


def ok():
    return play("ok")


def error():
    return play("error")


def attention():
    return play("attention")


def connected():
    return play("connected")
