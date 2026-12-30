"""Прогресс на кнопке окна в панели задач Windows (ITaskbarList3) — на чистом ctypes, без comtypes.

progress(win, pct)  — зелёная полоса 0–100 %;   busy(win) — бегущая (без процента);
error(win)          — красная;                  paused(win) — жёлтая;   clear(win) — убрать.

Вызывать только из GUI-потока. hwnd берётся из окна при каждом вызове (int(win.winId())): окно могло
пересоздаться. Любая ошибка молча игнорируется — индикатор вспомогательный. Не Windows — ничего не делает.

Таблица методов (vtable): IUnknown 0–2 (QueryInterface, AddRef, Release), ITaskbarList 3–7 (HrInit, AddTab,
DeleteTab, ActivateTab, SetActiveAlt), ITaskbarList2 8 (MarkFullscreenWindow), ITaskbarList3 9 — SetProgressValue,
10 — SetProgressState.
"""

import sys

CLSID_TASKBARLIST = "{56FDF344-FD6D-11d0-958A-0006974C3401}"
IID_ITASKBARLIST3 = "{ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf}"
VT_HRINIT, VT_SET_PROGRESS_VALUE, VT_SET_PROGRESS_STATE = 3, 9, 10

NOPROGRESS, INDETERMINATE, NORMAL, ERROR, PAUSED = 0, 1, 2, 4, 8

_obj = None                                  # указатель на ITaskbarList3 (c_void_p) после HrInit
_failed = False                              # COM недоступен — больше не пытаться
_last = {}                                   # hwnd → последний процент (для ошибки/паузы на том же уровне)


def _taskbar():
    """ITaskbarList3, созданный один раз. None — недоступно (не Windows, нет COM, ошибка)."""
    global _obj, _failed
    if _obj is not None or _failed:
        return _obj
    if sys.platform != "win32":
        _failed = True
        return None
    try:
        import ctypes
        from ctypes import byref, c_void_p

        class GUID(ctypes.Structure):
            _fields_ = [("d1", ctypes.c_ulong), ("d2", ctypes.c_ushort), ("d3", ctypes.c_ushort),
                        ("d4", ctypes.c_ubyte * 8)]

        ole32 = ctypes.windll.ole32
        ole32.CoInitialize(None)             # в потоке Qt COM уже есть — S_FALSE, это нормально
        clsid, iid = GUID(), GUID()
        if ole32.CLSIDFromString(CLSID_TASKBARLIST, byref(clsid)) or ole32.IIDFromString(IID_ITASKBARLIST3, byref(iid)):
            raise OSError("GUID")
        ptr = c_void_p()
        hr = ole32.CoCreateInstance(byref(clsid), None, 1, byref(iid), byref(ptr))   # CLSCTX_INPROC_SERVER
        if hr != 0 or not ptr.value:
            raise OSError(hr)
        if _method(ptr, VT_HRINIT)(ptr) != 0:
            raise OSError("HrInit")
        _obj = ptr
    except Exception:                        # noqa: BLE001 — индикатор не обязателен
        _failed = True
        _obj = None
    return _obj


def _method(ptr, index, *argtypes):
    """Метод COM-объекта по номеру в таблице: первый аргумент — сам объект (this)."""
    import ctypes
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    return proto(vtbl[index])


def _hwnd(win):
    try:
        return int(win.winId())
    except Exception:                        # noqa: BLE001 — окно закрыто
        return 0


def _call(win, state=None, pct=None):
    obj = _taskbar()
    hwnd = _hwnd(win)
    if obj is None or not hwnd:
        return False
    try:
        import ctypes
        if state is not None:
            _method(obj, VT_SET_PROGRESS_STATE, ctypes.c_void_p, ctypes.c_int)(obj, hwnd, int(state))
        if pct is not None:
            _method(obj, VT_SET_PROGRESS_VALUE, ctypes.c_void_p, ctypes.c_ulonglong, ctypes.c_ulonglong)(
                obj, hwnd, int(pct), 100)
        return True
    except Exception:                        # noqa: BLE001
        return False


def progress(win, pct):
    """Обычная (зелёная) полоса: pct 0–100."""
    pct = max(0, min(100, int(pct or 0)))
    _last[_hwnd(win)] = pct
    return _call(win, NORMAL, pct)


def busy(win):
    """Идёт работа без процента (ожидание устройства, проверка)."""
    return _call(win, INDETERMINATE)


def error(win):
    """Красная полоса на последнем проценте (не меньше 100 %, если процента не было)."""
    pct = _last.get(_hwnd(win)) or 100
    return _call(win, ERROR, pct)


def paused(win):
    pct = _last.get(_hwnd(win)) or 100
    return _call(win, PAUSED, pct)


def clear(win):
    """Убрать индикатор (сброс, конец работы, закрытие окна)."""
    _last.pop(_hwnd(win), None)
    return _call(win, NOPROGRESS)
