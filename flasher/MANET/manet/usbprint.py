"""Отправка сырых байтов в USB-принтер (класс USBPRINT) через SetupAPI + WriteFile, прямо из процесса.

Копия printer/p2print/usbprint.py. Нужна потому, что собранному UTIFlasher.exe на ПК стенда
запрещено запускать дочерние процессы и писать во временную папку пользователя —
прежняя отправка через PowerShell и временные файлы там не работала.
"""
import ctypes
import uuid
from ctypes import wintypes

USB_MATCH = "vid_28e9&pid_0289"                      # термопринтер P2
USBPRINT_GUID = "28d78fad-5a12-11d1-ae5b-0000f803a8c2"
DIGCF_PRESENT_DEVICEINTERFACE = 0x12
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
CHUNK = 4096


class PrinterError(RuntimeError):
    pass


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("InterfaceClassGuid", GUID), ("Flags", wintypes.DWORD),
                ("Reserved", ctypes.c_size_t)]


def _guid(text):
    u = uuid.UUID(text)
    g = GUID(u.fields[0], u.fields[1], u.fields[2])
    for i, b in enumerate(u.bytes[8:]):
        g.Data4[i] = b
    return g


_setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)

_GetClassDevs = _setupapi.SetupDiGetClassDevsW
_GetClassDevs.argtypes = [ctypes.POINTER(GUID), wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD]
_GetClassDevs.restype = ctypes.c_void_p

_EnumIfaces = _setupapi.SetupDiEnumDeviceInterfaces
_EnumIfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID), wintypes.DWORD,
                        ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)]
_EnumIfaces.restype = wintypes.BOOL

_IfaceDetail = _setupapi.SetupDiGetDeviceInterfaceDetailW
_IfaceDetail.argtypes = [ctypes.c_void_p, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p,
                         wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
_IfaceDetail.restype = wintypes.BOOL

_DestroyList = _setupapi.SetupDiDestroyDeviceInfoList
_DestroyList.argtypes = [ctypes.c_void_p]
_DestroyList.restype = wintypes.BOOL

_CreateFile = _k32.CreateFileW
_CreateFile.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                        wintypes.DWORD, ctypes.c_void_p]
_CreateFile.restype = ctypes.c_void_p

_WriteFile = _k32.WriteFile
_WriteFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                       ctypes.c_void_p]
_WriteFile.restype = wintypes.BOOL

_CloseHandle = _k32.CloseHandle
_CloseHandle.argtypes = [ctypes.c_void_p]
_CloseHandle.restype = wintypes.BOOL

INVALID_HANDLE = ctypes.c_void_p(-1).value


def find_path(match=USB_MATCH):
    """Путь к интерфейсу USBPRINT принтера или None, если он не подключён."""
    g = _guid(USBPRINT_GUID)
    hset = _GetClassDevs(ctypes.byref(g), None, None, DIGCF_PRESENT_DEVICEINTERFACE)
    if hset in (None, INVALID_HANDLE):
        return None
    try:
        i = 0
        while True:
            d = SP_DEVICE_INTERFACE_DATA()
            d.cbSize = ctypes.sizeof(d)
            if not _EnumIfaces(hset, None, ctypes.byref(g), i, ctypes.byref(d)):
                return None
            i += 1
            req = wintypes.DWORD(0)
            _IfaceDetail(hset, ctypes.byref(d), None, 0, ctypes.byref(req), None)
            if not req.value:
                continue
            buf = ctypes.create_string_buffer(req.value)
            ctypes.c_uint32.from_buffer(buf).value = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if not _IfaceDetail(hset, ctypes.byref(d), ctypes.cast(buf, ctypes.c_void_p), req, ctypes.byref(req), None):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            if match.lower() in path.lower():
                return path
    finally:
        _DestroyList(hset)


def send(data, match=USB_MATCH):
    """Пишет задание в принтер. PrinterError — принтер не найден или сбой записи."""
    path = find_path(match)
    if not path:
        raise PrinterError("Принтер P2 не найден — проверьте USB-кабель и питание")
    h = _CreateFile(path, GENERIC_WRITE, 3, None, OPEN_EXISTING, 0, None)
    if h in (None, INVALID_HANDLE):
        raise PrinterError(f"Не удалось открыть принтер (ошибка {ctypes.get_last_error()}) — "
                           "возможно, он занят другой программой")
    try:
        pos = 0
        while pos < len(data):
            chunk = data[pos:pos + CHUNK]
            buf = ctypes.create_string_buffer(chunk, len(chunk))
            written = wintypes.DWORD(0)
            if not _WriteFile(h, ctypes.cast(buf, ctypes.c_void_p), len(chunk), ctypes.byref(written), None):
                raise PrinterError(f"Сбой записи в принтер (ошибка {ctypes.get_last_error()})")
            if written.value == 0:
                raise PrinterError("Принтер не принял данные")
            pos += written.value
    finally:
        _CloseHandle(h)
