"""Общий вход сотрудников в «УТИ Флешер»: один раз в стартовом окне — для всех разделов.

До 3 сотрудников (ФИО + ПИН), ПИН проверяет сайт учёта. Для каждого запоминается, в каких вкладках сайта
(участках) у него есть доступ: разделы берут только тех, кому можно писать в их вкладку.
ПИН хранится только в памяти программы, на диск не пишется. «Выйти» — вход снимается во всех разделах.
Нет связи с сайтом — вход принимается без проверки (allowed=None), ПИН проверится при отправке записей.
"""

# вкладка сайта (sheet) → раздел программы
SHEETS = {"night_camera_assembly": "camera", "camera_bracket": "camera", "comm_module": "manet",
          "mini_pc": "minipc"}

# Вкладка роутеров на том же участке, отдельно ПИН для неё не проверяется (сайт до обновления её не знает):
# пишет тот, у кого есть доступ хотя бы к одной проверенной вкладке. Окончательно проверяет сайт при записи.
SAME_SECTION = {"router_firmware"}

_team = []           # [(ФИО, ПИН)], первый — основной
_allowed = None      # {sheet: {ФИО, …}}; None — не проверено (нет связи)
_listeners = []


def set_team(team, allowed):
    global _team, _allowed
    _team = [(n, p) for n, p in team]
    _allowed = None if allowed is None else {k: set(v) for k, v in allowed.items()}
    _notify()


def clear():
    set_team([], {})


def team():
    return list(_team)


def team_for(sheet):
    """[(ФИО, ПИН)] сотрудников, которым можно писать во вкладку sheet (порядок входа сохраняется)."""
    if _allowed is None:
        return list(_team)
    ok = set().union(*_allowed.values()) if sheet in SAME_SECTION else _allowed.get(sheet, set())
    return [(n, p) for n, p in _team if n in ok]


def label():
    if not _team:
        return ""
    return _team[0][0] + (f" + {len(_team) - 1}" if len(_team) > 1 else "")


def subscribe(fn):
    """fn() вызывается при входе/выходе. Ошибки обработчика (окно закрыто) не мешают остальным."""
    _listeners.append(fn)


def unsubscribe_owner(owner):
    _listeners[:] = [fn for fn in _listeners if getattr(fn, "__self__", None) is not owner]


def _notify():
    for fn in list(_listeners):
        try:
            fn()
        except Exception:                                   # noqa: BLE001 — окно раздела уже удалено
            _listeners.remove(fn)
