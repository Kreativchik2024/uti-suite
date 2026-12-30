"""Положение и размер окон: запоминаются при закрытии, при открытии — на том же мониторе.

Хранение — как у счётчиков (uti/counters.py): %LOCALAPPDATA%\\UTIFlasher\\windows.json, а если туда писать
нельзя (антивирус не пускает неподписанный exe) — data\\windows.json рядом с программой. При чтении по каждому
окну берётся самая свежая запись из найденных файлов.

Запись: {ключ: {"geo": saveGeometry() в base64, "rect": [x, y, ш, в] — внешняя рамка окна в обычном
(не развёрнутом) состоянии, "max": развёрнуто ли, "t": время}}.

Сохранённое НЕ применяется, если окно не помещается в рабочую область монитора, на котором оно было
(монитор отключён; раньше был большой монитор, теперь ноутбук 14"; масштаб 150 % — экран «стал ниже»).
Тогда окно раскладывается как раньше (вызывающий делает свой _fill_size / fit_on_screen).
"""

import json
import os
import sys
import threading
import time

_lock = threading.Lock()
TOLERANCE = 10          # px: невидимые края рамки Windows и округления при масштабе


def _dirs():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    exe_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
        else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return [os.path.join(base, "UTIFlasher2"), os.path.join(exe_dir, "data")]


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def load_all():
    """{ключ: запись} — по каждому окну самая свежая запись из всех файлов."""
    out = {}
    for d in _dirs():
        for k, v in _read(os.path.join(d, "windows.json")).items():
            if isinstance(v, dict) and (k not in out or float(v.get("t") or 0) > float(out[k].get("t") or 0)):
                out[k] = v
    return out


def _write(data):
    for d in _dirs():
        try:
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, "windows.json")
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(path + ".tmp", path)
            return True
        except OSError:
            continue
    return False


def put(key, entry):
    """Записать одно окно (остальные не трогаются)."""
    with _lock:
        data = load_all()
        data[key] = dict(entry, t=time.time())
        return _write(data)


def get(key):
    return load_all().get(key)


# ---------------- решение «применять или нет» (без Qt — для тестов) ----------------
def fits(rect, avail, tol=TOLERANCE):
    """rect и avail — (x, y, ш, в). True — окно целиком в рабочей области (с допуском tol)."""
    try:
        x, y, w, h = (int(v) for v in rect)
        ax, ay, aw, ah = (int(v) for v in avail)
    except (TypeError, ValueError):
        return False
    if w <= 0 or h <= 0:
        return False
    return (w <= aw + tol and h <= ah + tol and x >= ax - tol and y >= ay - tol
            and x + w <= ax + aw + tol and y + h <= ay + ah + tol)


def pick_screen(rect, screens, tol=TOLERANCE):
    """Номер экрана (из списка рабочих областей (x, y, ш, в)), в который окно помещается целиком, или None.
    Сначала — экран, где центр окна; окно «между мониторами» не применяется (вернёт None)."""
    try:
        x, y, w, h = (int(v) for v in rect)
    except (TypeError, ValueError):
        return None
    cx, cy = x + w // 2, y + h // 2
    for i, (ax, ay, aw, ah) in enumerate(screens):
        if ax <= cx < ax + aw and ay <= cy < ay + ah:
            return i if fits(rect, (ax, ay, aw, ah), tol) else None
    return None


# ---------------- Qt ----------------
def _rect(r):
    return [r.x(), r.y(), r.width(), r.height()]


def _outer_normal(w):
    """Внешняя рамка окна в обычном состоянии: normalGeometry + поля рамки Windows (заголовок, края)."""
    g, f = w.geometry(), w.frameGeometry()
    left, top = g.x() - f.x(), g.y() - f.y()
    right, bottom = f.right() - g.right(), f.bottom() - g.bottom()
    n = w.normalGeometry() if (w.isMaximized() or w.isFullScreen()) else g
    if n.isEmpty():
        n = g
    return [n.x() - left, n.y() - top, n.width() + left + right, n.height() + top + bottom]


def save(w, key):
    """Запомнить окно. Полноэкранный режим («издалека», F11) и свёрнутое окно не запоминаются —
    остаётся прежняя запись."""
    try:
        if w.isFullScreen() or w.isMinimized() or getattr(w, "_far_active", False):
            return False
        geo = bytes(w.saveGeometry().toBase64()).decode("ascii")
        return put(key, {"geo": geo, "rect": _outer_normal(w), "max": bool(w.isMaximized())})
    except Exception:                               # noqa: BLE001 — запись геометрии не должна мешать работе
        return False


def restore(w, key):
    """Применить сохранённое положение и размер. True — применено; False — нет записи или окно не помещается
    на свой монитор (тогда вызывающий раскладывает окно сам, как раньше)."""
    entry = get(key)
    if not entry or not entry.get("geo"):
        return False
    try:
        from PySide6.QtCore import QByteArray
        from PySide6.QtGui import QGuiApplication
        screens = QGuiApplication.screens()
        idx = pick_screen(entry.get("rect"), [_rect(s.availableGeometry()) for s in screens])
        if idx is None:
            return False
        rect = entry["rect"]
        if rect[2] < w.minimumWidth() or rect[3] < w.minimumHeight():
            return False                            # окно стало требовать больше места — раскладка заново
        return bool(w.restoreGeometry(QByteArray.fromBase64(entry["geo"].encode("ascii"))))
    except Exception:                               # noqa: BLE001
        return False


class _Keeper:
    """Фильтр событий: окно скрывается или закрывается — запомнить его положение."""

    def __init__(self, key):
        from PySide6.QtCore import QObject

        class F(QObject):
            def eventFilter(self, obj, ev):                     # noqa: N802
                from PySide6.QtCore import QEvent
                if ev.type() in (QEvent.Close, QEvent.Hide) and obj.isWindow():
                    save(obj, key)
                return False
        self.filter = F()


def remember(w, key):
    """Запоминать окно при каждом закрытии/скрытии. Возвращает фильтр (живёт вместе с окном)."""
    k = _Keeper(key)
    k.filter.setParent(w)
    w.installEventFilter(k.filter)
    w._geometry_keeper = k
    return k.filter
