"""Печать наклейки модуля связи на термопринтере (ESC/POS, USBPRINT).

Наклейка 48×25 мм (во всю ширину головки): S/N модуля, IP и фиксированная строка диапазона частот.
Отрисовка — средствами Qt (QPainter → растр GS v 0), без зависимости от Pillow.
Отправка — в USB-интерфейс принтера P2 (VID_28E9&PID_0289) прямо из процесса (manet/usbprint.py, ctypes);
запасной путь — встроенный PowerShell (printer/usb_raw_print.ps1). Печать не трогает ход прошивки:
при сбое поднимается LabelError, окно только пишет предупреждение в журнал.
"""

import os
import subprocess
import tempfile

from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, qGray

try:
    from uti import theme
    FONT_UI, FONT_MONO = theme.FONT_UI, theme.FONT_MONO
except Exception:                                   # noqa: BLE001 — раздел без общей темы
    FONT_UI, FONT_MONO = "Arial", "Consolas"

ESC = b"\x1b"
GS = b"\x1d"
INIT = ESC + b"@"                                   # сброс принтера
CREATE_NO_WINDOW = 0x08000000

USB_MATCH = "vid_28e9&pid_0289"                     # VID/PID принтера P2 (как в printer_app)
DOTS_PER_MM = 8                                     # 203 dpi
HEAD_DOTS = 384                                     # ширина печатающей головки (48 мм)
LABEL_W_MM, LABEL_H_MM = 48, 25        # печатаем во всю ширину головки (ровнее ложится на этикетку)
GAP_MM = 6                                          # протяжка после печати (мм) — чтобы наклейка встала под отрыв

FREQ_TITLE = "Диапазон частот"         # подпись; само значение — только с сайта (профиль: label_freq)


def freq_lines(value):
    """(подпись, значение) для наклейки. Значения нет (не задано на сайте) — LabelError."""
    value = (value or "").strip()
    if not value:
        raise LabelError("не задан диапазон частот для наклейки — заполните на сайте «Профиль модулей связи»")
    return FREQ_TITLE, value


class LabelError(RuntimeError):
    pass


# ----------------------------- встроенный отправитель -----------------------------
# Содержимое printer/usb_raw_print.ps1: пишет сырые байты в интерфейс класса USBPRINT.
_PS1_SRC = r'''param([string]$PayloadFile, [string]$Match = 'vid_28e9&pid_0289')

$src = @"
using System;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

public static class UsbPrint {
    static readonly Guid USBPRINT_GUID = new Guid("28d78fad-5a12-11d1-ae5b-0000f803a8c2");

    [StructLayout(LayoutKind.Sequential)]
    struct SP_DEVICE_INTERFACE_DATA { public int cbSize; public Guid InterfaceClassGuid; public int Flags; public IntPtr Reserved; }

    [DllImport("setupapi.dll", SetLastError = true)]
    static extern IntPtr SetupDiGetClassDevs(ref Guid g, IntPtr enumerator, IntPtr hwnd, uint flags);
    [DllImport("setupapi.dll", SetLastError = true)]
    static extern bool SetupDiEnumDeviceInterfaces(IntPtr set, IntPtr devInfo, ref Guid g, uint index, ref SP_DEVICE_INTERFACE_DATA data);
    [DllImport("setupapi.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool SetupDiGetDeviceInterfaceDetail(IntPtr set, ref SP_DEVICE_INTERFACE_DATA data, IntPtr detail, uint size, out uint required, IntPtr devInfo);
    [DllImport("setupapi.dll")]
    static extern bool SetupDiDestroyDeviceInfoList(IntPtr set);
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern SafeFileHandle CreateFile(string name, uint access, uint share, IntPtr sec, uint disp, uint flags, IntPtr tmpl);

    public static string FindPath(string match) {
        Guid g = USBPRINT_GUID;
        IntPtr set = SetupDiGetClassDevs(ref g, IntPtr.Zero, IntPtr.Zero, 0x12); // PRESENT | DEVICEINTERFACE
        try {
            for (uint i = 0; ; i++) {
                SP_DEVICE_INTERFACE_DATA d = new SP_DEVICE_INTERFACE_DATA();
                d.cbSize = Marshal.SizeOf(typeof(SP_DEVICE_INTERFACE_DATA));
                if (!SetupDiEnumDeviceInterfaces(set, IntPtr.Zero, ref g, i, ref d)) break;
                uint req;
                SetupDiGetDeviceInterfaceDetail(set, ref d, IntPtr.Zero, 0, out req, IntPtr.Zero);
                IntPtr buf = Marshal.AllocHGlobal((int)req);
                try {
                    Marshal.WriteInt32(buf, IntPtr.Size == 8 ? 8 : 6);
                    if (!SetupDiGetDeviceInterfaceDetail(set, ref d, buf, req, out req, IntPtr.Zero)) continue;
                    string p = Marshal.PtrToStringUni(IntPtr.Add(buf, 4));
                    if (p.ToLowerInvariant().Contains(match.ToLowerInvariant())) return p;
                } finally { Marshal.FreeHGlobal(buf); }
            }
        } finally { SetupDiDestroyDeviceInfoList(set); }
        return null;
    }

    public static void Write(string path, byte[] data) {
        using (SafeFileHandle h = CreateFile(path, 0x40000000, 3, IntPtr.Zero, 3, 0, IntPtr.Zero)) {
            if (h.IsInvalid) throw new IOException("CreateFile failed, error " + Marshal.GetLastWin32Error());
            using (FileStream fs = new FileStream(h, FileAccess.Write, 4096)) {
                fs.Write(data, 0, data.Length);
                fs.Flush();
            }
        }
    }
}
"@

Add-Type -TypeDefinition $src -Language CSharp

$path = [UsbPrint]::FindPath($Match)
if (-not $path) { Write-Output 'USB printer interface not found'; exit 2 }
Write-Output "Interface: $path"

$bytes = [IO.File]::ReadAllBytes($PayloadFile)
[UsbPrint]::Write($path, $bytes)
Write-Output "Sent $($bytes.Length) bytes"
'''


def send_usb(data):
    """Отправляет готовое ESC/POS-задание в USB-принтер. LabelError — если принтера нет/сбой.

    Сначала напрямую (ctypes): exe на ПК стенда не может запускать PowerShell и писать в %TEMP%.
    PowerShell — только если прямой вызов недоступен (нет ctypes/SetupAPI).
    """
    try:
        from . import usbprint
    except Exception:                               # noqa: BLE001 — не Windows / нет ctypes
        return _send_usb_powershell(data)
    try:
        usbprint.send(data, USB_MATCH)
    except usbprint.PrinterError as e:
        raise LabelError(str(e)) from e
    except OSError as e:
        raise LabelError(f"Сбой USB-принтера: {e}") from e


def _send_usb_powershell(data):
    """Запасной путь: PowerShell + C# (временные файлы в %TEMP%)."""
    tmp = tempfile.mkdtemp(prefix="utilabel_")
    payload = os.path.join(tmp, "job.bin")
    script = os.path.join(tmp, "usb_raw_print.ps1")
    try:
        with open(payload, "wb") as f:
            f.write(data)
        with open(script, "w", encoding="utf-8") as f:
            f.write(_PS1_SRC)
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script,
                 "-PayloadFile", payload, "-Match", USB_MATCH],
                capture_output=True, text=True, timeout=60, creationflags=CREATE_NO_WINDOW,
            )
        except FileNotFoundError as e:
            raise LabelError(f"Не найден powershell: {e}") from e
        except subprocess.TimeoutExpired as e:
            raise LabelError("Принтер не ответил за 60 c") from e
        if result.returncode != 0 or "Sent" not in result.stdout:
            detail = (result.stdout + result.stderr).strip() or "неизвестная ошибка"
            last = detail.splitlines()[-1]
            if "not found" in last.lower():
                last = "USB-принтер не найден (проверьте кабель и питание)"
            raise LabelError(last)
    finally:
        for p in (payload, script):
            try:
                os.remove(p)
            except OSError:
                pass
        try:
            os.rmdir(tmp)
        except OSError:
            pass


# ----------------------------- отрисовка -----------------------------
def _fit_font(family, text, max_w, hi, lo=9, bold=True):
    """Наибольший размер шрифта (в пикселях), при котором text умещается в max_w по ширине."""
    f = QFont(family)
    f.setBold(bold)
    size = hi
    while size > lo:
        f.setPixelSize(size)
        if QFontMetrics(f).horizontalAdvance(text) <= max_w:
            break
        size -= 1
    f.setPixelSize(size)
    return f


def _scaled(font, k):
    f = QFont(font)
    f.setPixelSize(max(8, int(font.pixelSize() * k)))
    return f


def render_label(sn, ip, freq):
    """QImage 43×25 мм (Grayscale8) с S/N, IP и строкой частот, по центру по вертикали."""
    w, h = LABEL_W_MM * DOTS_PER_MM, LABEL_H_MM * DOTS_PER_MM
    img = QImage(w, h, QImage.Format_Grayscale8)
    img.fill(255)
    cw = w - 2 * 12                                 # поля по 12 точек
    sn = (sn or "").strip()
    ip = (ip or "").strip()

    # S/N длинный (deviceSn — 32 hex): при необходимости в две строки
    if len(sn) > 18:
        half = (len(sn) + 1) // 2
        sn_parts = [sn[:half], sn[half:]]
    else:
        sn_parts = [sn or "—"]

    cap = QFont(FONT_UI); cap.setPixelSize(15); cap.setBold(False)
    longest = max(sn_parts, key=len)
    mono = _fit_font(FONT_MONO, longest, cw, hi=26, bold=True)
    ipf = _fit_font(FONT_MONO, "IP " + (ip or "—"), cw, hi=28, bold=True)
    f1 = _fit_font(FONT_UI, freq[0], cw, hi=22, bold=False)
    f2 = _fit_font(FONT_UI, freq[1], cw, hi=26, bold=True)

    rows = [(cap, "S/N")] + [(mono, p) for p in sn_parts] + \
           [(ipf, "IP " + (ip or "—")), (f1, freq[0]), (f2, freq[1])]

    gap = 4
    avail = h - 2 * 6

    def total():
        return sum(QFontMetrics(f).height() for f, _ in rows) + gap * (len(rows) - 1)

    if total() > avail:                              # не влезает по высоте — уменьшить всё пропорционально
        k = avail / total()
        rows = [(_scaled(f, k), t) for f, t in rows]

    p = QPainter(img)
    try:
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setPen(QColor(0, 0, 0))
        y = max(6, (h - total()) // 2)
        for f, t in rows:
            fm = QFontMetrics(f)
            p.setFont(f)
            p.drawText(12, y + fm.ascent(), t)
            y += fm.height() + gap
    finally:
        p.end()
    return img


def image_to_raster(img):
    """Команда GS v 0: растровая картинка ESC/POS (1 бит на точку, 1 = чёрная)."""
    w, h = img.width(), img.height()
    wb = (w + 7) // 8
    data = bytearray()
    for y in range(h):
        for xb in range(wb):
            byte = 0
            for bit in range(8):
                x = xb * 8 + bit
                if x < w and qGray(img.pixel(x, y)) < 128:
                    byte |= 0x80 >> bit
            data.append(byte)
    header = GS + b"v0" + b"\x00" + bytes([wb & 0xFF, wb >> 8, h & 0xFF, h >> 8])
    return header + bytes(data)


def _feed(dots):
    out = b""
    while dots > 0:
        step = min(dots, 255)
        out += ESC + b"J" + bytes([step])
        dots -= step
    return out


def build_job(sn, ip, freq, feed_mm=GAP_MM):
    return INIT + image_to_raster(render_label(sn, ip, freq)) + _feed(int(feed_mm) * DOTS_PER_MM)


def print_label(sn, ip, freq_value, feed_mm=GAP_MM):
    """Печатает наклейку модуля связи. freq_value — диапазон частот с сайта.
    LabelError — значение не задано, принтер недоступен или сбой."""
    send_usb(build_job(sn, ip, freq_lines(freq_value), feed_mm))
