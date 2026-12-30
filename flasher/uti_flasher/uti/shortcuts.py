r"""Ярлыки после обновления через сайт.

Обновление ставит программу в новую папку <родитель>\UTIFlasher_<версия>, старую удаляет uti/cleanup.py — ярлык
на рабочем столе оставался на удалённой папке, и его делали заново. Новая версия при запуске переводит на себя
ярлыки прошлых версий из той же папки: рабочий стол, меню «Пуск», панель задач.
Ярлык не записался (нет прав, антивирус) — его старую версию не удаляем: старый exe сам передаёт запуск новому
(updater.newer_installed), и ярлык продолжает работать.
"""

import ctypes
import os
import re
import sys
import uuid

from .cleanup import _NAME, _log, _ver

# рабочий стол, общий рабочий стол, «Пуск» пользователя и общий, закреплённые на панели задач
KNOWN = ("B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "C4AA340D-F20F-4863-AFEF-F87EF2E6BA25",
         "A77F5D77-2E2B-44C3-A6A2-ABA601054A51", "0139D44E-6AFE-49F2-8690-3DAFCAE6FFB8",
         "9E3995AB-1F9C-4F13-B827-48B24B6C7174")
CLSID_LINK = "00021401-0000-0000-C000-000000000046"
IID_LINK = "000214F9-0000-0000-C000-000000000046"
IID_FILE = "0000010B-0000-0000-C000-000000000046"


def _guid(text):
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def _call(obj, index, *args):
    """Метод COM-объекта по номеру; аргументы — пары (тип, значение). Код ошибки — OSError."""
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *(t for t, _ in args))
    hr = proto(table[index])(obj, *(v for _, v in args))
    if hr < 0:
        raise OSError(f"ярлык: ошибка 0x{hr & 0xFFFFFFFF:08X}")


class Link:
    """Ярлык Windows (IShellLinkW). Цель читается как записана — Windows её не разыскивает."""
    W, I, P = ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p

    def __init__(self, path=None):
        self.path = path
        self.obj, self.file = ctypes.c_void_p(), ctypes.c_void_p()
        ole = ctypes.OleDLL("ole32")
        ole.CoCreateInstance(_guid(CLSID_LINK), None, 1, _guid(IID_LINK), ctypes.byref(self.obj))
        try:
            _call(self.obj, 0, (self.P, ctypes.cast(_guid(IID_FILE), self.P)), (self.P, ctypes.addressof(self.file)))
            if path:
                _call(self.file, 5, (self.W, path), (ctypes.c_uint32, 0))
        except OSError:
            self.close()
            raise

    def close(self):
        for o in (self.file, self.obj):
            if o:
                _call(o, 2)
                o.value = None

    def target(self):
        buf = ctypes.create_unicode_buffer(1024)
        _call(self.obj, 3, (self.W, buf), (self.I, 1024), (self.P, None), (ctypes.c_uint32, 4))
        return buf.value

    def folder(self):
        buf = ctypes.create_unicode_buffer(1024)
        _call(self.obj, 8, (self.W, buf), (self.I, 1024))
        return buf.value

    def icon(self):
        buf, n = ctypes.create_unicode_buffer(1024), ctypes.c_int()
        _call(self.obj, 16, (self.W, buf), (self.I, 1024), (self.P, ctypes.addressof(n)))
        return buf.value, n.value

    def set(self, target, folder=None, icon=None):
        _call(self.obj, 20, (self.W, target))
        if folder is not None:
            _call(self.obj, 9, (self.W, folder))
        if icon is not None:
            _call(self.obj, 17, (self.W, icon[0]), (self.I, icon[1]))

    def save(self, path=None):
        _call(self.file, 6, (self.W, path or self.path), (self.I, 1))


def folders():
    out = []
    shell, ole = ctypes.windll.shell32, ctypes.windll.ole32
    for text in KNOWN:
        p = ctypes.c_void_p()
        if shell.SHGetKnownFolderPath(_guid(text), 0, None, ctypes.byref(p)) == 0:
            out.append(ctypes.wstring_at(p))
        ole.CoTaskMemFree(p)
    return out


def _links(dirs):
    """Ярлыки, в которых упоминается папка версии (остальные не открываем)."""
    mark = "utiflasher_"
    for d in dirs:
        for root, _, names in os.walk(d):
            for n in names:
                if not n.lower().endswith(".lnk"):
                    continue
                path = os.path.join(root, n)
                try:
                    with open(path, "rb") as f:
                        raw = f.read(1 << 20).lower()
                except OSError:
                    continue
                if mark.encode() in raw or mark.encode("utf-16-le") in raw:
                    yield path


def _moved(path, parent, here, cur):
    r"""(новый путь, имя старой папки), если path — внутри <родитель>\UTIFlasher_<версия ниже этой>; иначе None."""
    m = re.match(re.escape(parent.rstrip("\\")) + r"\\([^\\]+)(\\.*)?$", os.path.normpath(path or "."), re.IGNORECASE)
    v = _NAME.match(m.group(1)) if m else None
    if not v or _ver(v.group(1)) >= cur:
        return None
    return here + (m.group(2) or ""), m.group(1)


def repoint(here=None, dirs=None):
    """Перевести ярлыки прошлых версий на эту. Возвращает имена папок, чьи ярлыки исправить не удалось
    (их нельзя удалять). Ошибки не мешают запуску."""
    if sys.platform != "win32" or (here is None and not getattr(sys, "frozen", False)):
        return set()
    here = os.path.normpath(here or os.path.dirname(sys.executable))
    mine = _NAME.match(os.path.basename(here))
    if not mine:                                  # запущено не из папки версии: путь не меняется, чинить нечего
        return set()
    cur, parent, keep = _ver(mine.group(1)), os.path.dirname(here), set()
    ole = ctypes.windll.ole32
    inited = ole.CoInitializeEx(None, 2) >= 0     # 2 — однопоточная модель, как у Qt
    try:
        for path in _links(folders() if dirs is None else dirs):
            old = None
            try:
                link = Link(path)
                try:
                    hit = _moved(link.target(), parent, here, cur)
                    if not hit:
                        continue
                    new, old = hit
                    wd, icon = _moved(link.folder(), parent, here, cur), link.icon()
                    ic = _moved(icon[0], parent, here, cur)
                    link.set(new, wd and wd[0], ic and (ic[0], icon[1]))
                    link.save()
                finally:
                    link.close()
                ctypes.windll.shell32.SHChangeNotify(0x2000, 5, ctypes.c_wchar_p(path), None)   # обновить значок
                _log(parent, f"ярлык обновлён: {path} -> {new}")
            except Exception as e:                # noqa: BLE001 — ярлык не должен мешать запуску
                _log(parent, f"ярлык не обновлён: {path}: {e}")
                if old:
                    keep.add(old.lower())
    except Exception as e:                        # noqa: BLE001
        _log(parent, f"ярлыки не проверены: {e!r}")
    finally:
        if inited:
            ole.CoUninitialize()
    return keep
