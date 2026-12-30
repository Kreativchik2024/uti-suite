"""Журнал «следует» за работой — логика перенесена в общий модуль uti/widgets.py (LogFollower, follow).

Имя модуля оставлено для совместимости: `from .logfollow import follow` продолжает работать.
"""

from .common import uw

LogFollower, follow, PAUSE_S, NEAR_PX = uw.LogFollower, uw.follow, uw.PAUSE_S, uw.NEAR_PX
