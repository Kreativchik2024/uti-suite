"""Занятость программы: идёт операция (прошивка) — установка обновления ждёт.

enter() / leave() — парные вызовы (в try/finally вокруг операции); счётчик, чтобы
параллельные операции не сбрасывали флаг друг другу.
Копия модуля uti_flasher/uti/busy.py (пакеты независимы, общий импорт не используется).
"""

import threading

_lock = threading.Lock()
_count = 0


def enter():
    global _count
    with _lock:
        _count += 1


def leave():
    global _count
    with _lock:
        _count = max(0, _count - 1)


def is_busy():
    with _lock:
        return _count > 0
