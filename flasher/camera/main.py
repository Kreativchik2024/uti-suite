"""Точка входа Camera Flasher.

CameraFlasher.exe              — графический интерфейс
CameraFlasher.exe --selftest   — проверка, что в сборке есть всё нужное (результат: selftest.txt в папке данных программы)
CameraFlasher.exe --reader     — сразу окно считывателя номера камеры (сборка кронштейна)
CameraFlasher.exe --flasher    — сразу окно прошивки
Флешер и считыватель — одна программа: переход кнопками «🏷 Считыватель» / «📷 Флешер».
"""

import os
import sys


def selftest():
    from flasher.settings import data_dir
    lines, ok = [], True

    def check(name, fn):
        nonlocal ok
        try:
            lines.append(f"OK    {name}: {fn()}")
        except Exception as e:                    # noqa: BLE001
            ok = False
            lines.append(f"FAIL  {name}: {e!r}")

    def vision_check():
        import numpy as np
        import cv2
        from flasher import vision
        img = np.full((540, 960, 3), 120, np.uint8)
        sheet = np.full((300, 300, 3), 245, np.uint8)
        pts = np.array([[150, 30], [225, 120], [175, 120], [175, 270], [125, 270], [125, 120], [75, 120]], np.int32)
        cv2.fillPoly(sheet, [pts], (20, 20, 20))
        img[120:420, 330:630] = sheet
        # в папку данных программы, не во временную: на части компьютеров неподписанной программе
        # временная папка недоступна (антивирус/политика), а прошивке она и не нужна
        p = os.path.join(data_dir(), "cf_selftest.jpg")
        cv2.imencode(".jpg", img)[1].tofile(p)
        r = vision.detect_arrow(p)
        sharp, _ = vision.image_metrics(p)
        os.remove(p)
        if not r or not r["up"]:
            raise RuntimeError(f"стрелка не распознана: {r}")
        return f"стрелка {r['angle']:.0f}°, резкость {sharp:.0f}"

    check("PySide6", lambda: __import__("PySide6").__version__)
    check("requests", lambda: __import__("requests").__version__)
    check("pyserial", lambda: __import__("serial").__version__)
    check("COM-порты", lambda: len(__import__("serial.tools.list_ports", fromlist=["x"]).comports()))
    check("анализ снимков (OpenCV, numpy, Pillow)", vision_check)
    check("настройки", lambda: __import__("flasher.settings", fromlist=["x"]).Settings.load().site_url)

    def ssh_check():
        # всё, что нужно SFTP для общего обучения (без cryptography paramiko не соединяется)
        import paramiko
        from paramiko import rsakey, ed25519key, ecdsakey, transport    # noqa: F401
        from cryptography.hazmat.primitives.asymmetric import x25519    # noqa: F401
        return f"paramiko {paramiko.__version__}"
    check("SSH для общего обучения", ssh_check)
    check("сайт учёта и считыватель", lambda: (__import__("flasher.site", fromlist=["x"]).queue_path(),
                                               __import__("flasher.reader", fromlist=["x"]).FIELDS)[0])
    check("модуль синхронизации", lambda: __import__("flasher.sync", fromlist=["x"]).this_pc() or "—")

    def net_check():
        import time
        import numpy as np
        import cv2
        from flasher import neural
        if not neural.available():
            raise RuntimeError(neural.error())
        p = os.path.join(data_dir(), "cf_selftest_net.jpg")
        cv2.imencode(".jpg", np.random.default_rng(0).integers(0, 255, (512, 640, 3), np.uint8))[1].tofile(p)
        t = time.time()
        v = neural.thermal_vector(p)
        os.remove(p)
        if v.shape != (3840,) or not np.isfinite(v).all():
            raise RuntimeError(f"неверный ответ сети: {v.shape}")
        return f"{neural.MODEL_NAME}, {(time.time() - t) * 1000:.0f} мс на снимок"
    check("нейросеть тепловизора", net_check)
    from flasher import version_string
    lines.insert(0, f"Camera Flasher {version_string()}")
    lines.append(f"Папка данных: {data_dir()}")
    out = os.path.join(data_dir(), "selftest.txt")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n" + ("ВСЁ В ПОРЯДКЕ" if ok else "ЕСТЬ ОШИБКИ") + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    # одна программа: флешер и считыватель — окна одного exe. --reader (или старый ярлык на
    # CameraReader.exe) — сразу считыватель, --flasher — флешер, иначе — по настройке start_mode
    exe = os.path.basename(sys.executable if getattr(sys, "frozen", False) else sys.argv[0]).lower()
    mode = True if ("--reader" in sys.argv or "reader" in exe) else False if "--flasher" in sys.argv else None
    from flasher.gui import run
    sys.exit(run(reader=mode))
