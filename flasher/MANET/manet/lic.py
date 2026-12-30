"""Лицензия раздела «Модуль связи» (общий модуль utilic из C:/example/licensing).
В сборке utilic лежит внутри программы; из исходников — берётся из соседней папки licensing."""

import os
import sys

MODULE = "manet"

if not getattr(sys, "frozen", False):
    _p = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "licensing")
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

from utilic import LicenseError, check, machine_code  # noqa: E402,F401


def check_manet():
    return check(MODULE)
