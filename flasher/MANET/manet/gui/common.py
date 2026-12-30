"""Общее для окна MANET: тема, цвета состояний, мелкие помощники."""


try:
    from uti import theme                       # общая тема (uti_flasher/uti/theme.py)
except ImportError:                             # раздел запущен отдельно: подключаем uti из соседней папки
    import os as _os, sys as _sys
    _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))), "uti_flasher"))
    from uti import theme


C = theme.C

QSS = theme.QSS                       # общая тема: uti/theme.py

STATE_LOOK = {"pending": ("○", C["muted"]), "active": ("●", C["text"]), "done": ("✔", C["green"]),
              "error": ("✘", C["red"]), "skip": ("–", C["disabled"])}


KIND_COLORS = {"info": C["info"], "event": C["cyan"], "ok": C["green"], "warn": C["amber"], "error": C["red"]}

caption = theme.caption                             # подписи — общие (uti/theme.py)
busy_while = getattr(theme, "busy_while", lambda *_: None)   # индикатор занятости окна (uti/cursors.py)


class _Silent:
    """Заглушка модуля uti (старая оболочка без sound/taskbar): любой вызов ничего не делает."""

    def __getattr__(self, _name):
        return lambda *a, **k: None


try:
    from uti import sound, taskbar                # звуки потока и прогресс на панели задач (общие)
except ImportError:
    sound = taskbar = _Silent()

set_tone = getattr(theme, "set_tone", lambda *a, **k: None)
notify = getattr(theme, "notify", lambda *a, **k: None)
bind_keys = getattr(theme, "bind_keys", lambda *a, **k: (None, []))
ask_stop = getattr(theme, "ask_stop", lambda *a, **k: True)

# общие подписи (uti/theme.LABELS); старая оболочка без них — свои слова
_LABELS = getattr(theme, "LABELS", {})


def label(key, default):
    return _LABELS.get(key, default)


from uti import widgets as uw  # noqa: E402, F401 — реэкспорт для модулей интерфейса


def card():
    """Карточка раздела: отступы 12/10, шаг 8 (компактнее общей карточки)."""
    return theme.card(margins=(12, 10, 12, 10), spacing=8)


def fmt_time(sec):
    sec = int(sec)                                   # часы, а не «75:12» минут
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"
