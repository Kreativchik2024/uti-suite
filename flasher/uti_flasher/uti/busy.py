"""Занятость программы: идёт операция (прошивка) — установка обновления ждёт.

set_busy(True) / set_busy(False) — парные вызовы (в try/finally вокруг операции); счётчик, чтобы
параллельные операции не сбрасывали флаг друг другу.
"""

import threading

_lock = threading.Lock()
_count = 0


def set_busy(on):
    global _count
    with _lock:
        _count = max(0, _count + (1 if on else -1))


def enter():
    """То же, что set_busy(True): так зовут разделы (routerflash, *busy_hook)."""
    set_busy(True)


def leave():
    set_busy(False)


def is_busy():
    with _lock:
        return _count > 0
