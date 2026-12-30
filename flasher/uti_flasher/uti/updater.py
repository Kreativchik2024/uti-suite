"""Обновления УТИ Флешера: манифест с сервера (подпись ключом выпуска), пакет zip, проверка размера и sha256,
распаковка рядом в <родитель>\\UTIFlasher_<версия>, запуск новой версии и выход из текущей.

Ключ выпуска (utilic.pubkey.RELEASE_PUBLIC_HEX) пока пуст — обновления не устанавливаются, в журнал пишется
«ключ подписи релизов не задан». Установка не начинается, пока программа занята (uti/busy.py и открытые разделы).
Старые версии удаляет uti/cleanup.py при старте новой.
"""

import hashlib
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QMessageBox

from . import __version__, busy
from utilic import LicenseError, online
from utilic.pubkey import RELEASE_PUBLIC_HEX

log = logging.getLogger("uti.updater")
_NAME = re.compile(r"^UTIFlasher_(\d+(?:\.\d+)*)$", re.IGNORECASE)


class UpdateError(RuntimeError):
    pass


def _ver(v):
    """'0.10' → (0, 10): версии сравниваются как числа, а не как строки."""
    try:
        return tuple(int(x) for x in str(v).strip().split("."))
    except ValueError:
        raise UpdateError(f"некорректный номер версии: {v!r}") from None


def is_required(m):
    """Обновление обязательное: так помечено в манифесте или эта версия ниже min_version."""
    if not m:
        return False
    if m.get("required"):
        return True
    try:
        return bool(m.get("min_version")) and _ver(__version__) < _ver(m.get("min_version"))
    except UpdateError:
        return False


def _required_path():
    from .paths import app_dir
    return os.path.join(app_dir(), "data", "update_required.json")


def save_required(m):
    """Запомнить обязательное обновление на диске: после перезапуска и без связи разделы остаются закрыты."""
    import json
    try:
        os.makedirs(os.path.dirname(_required_path()), exist_ok=True)
        with open(_required_path(), "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False)
    except OSError:
        log.exception("не удалось запомнить обязательное обновление")


def clear_required():
    try:
        os.remove(_required_path())
    except FileNotFoundError:
        pass
    except OSError:
        log.exception("не удалось удалить отметку обязательного обновления")


def load_required():
    """Сохранённый манифест обязательного обновления, если он подписан и версия новее этой; иначе None
    (устаревшая отметка удаляется). Подделка файла не помогает: подпись проверяется ключом выпуска."""
    import json
    try:
        with open(_required_path(), encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        return None
    try:
        ok = (bool(RELEASE_PUBLIC_HEX) and isinstance(m, dict) and online.verify_manifest(m, RELEASE_PUBLIC_HEX)
              and _ver(m.get("version")) > _ver(__version__) and is_required(m))
    except (UpdateError, ValueError, TypeError):
        ok = False
    if not ok:
        clear_required()
        return None
    return m


def install_parent():
    """Папка, где лежат UTIFlasher_<версия>, — если программа запущена из такой папки (собранный exe), иначе None."""
    if not getattr(sys, "frozen", False):
        return None
    exe_dir = os.path.dirname(sys.executable)
    return os.path.dirname(exe_dir) if _NAME.match(os.path.basename(exe_dir)) else None


def newer_installed(parent=None):
    """UTIFlasher.exe самой новой версии из соседних папок UTIFlasher_<версия>, если она новее этой; иначе None.
    Старый exe (ярлык, запуск из старой папки) при старте передаёт работу новой версии."""
    parent = parent or install_parent()
    if not parent:
        return None
    best, best_v = None, _ver(__version__)
    current = _NAME.fullmatch(os.path.basename(os.path.dirname(sys.executable)))
    if current and getattr(sys, "frozen", False):
        best_v = max(best_v, _ver(current[1]))
    try:
        names = os.listdir(parent)
    except OSError:
        return None
    for name in names:
        mm = _NAME.match(name)
        exe = os.path.join(parent, name, "UTIFlasher.exe")
        if not mm or not os.path.isfile(exe):
            continue
        try:
            v = _ver(mm.group(1))
        except UpdateError:
            continue
        if v > best_v:
            best, best_v = exe, v
    return best


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_update():
    """Манифест, если на сервере версия новее этой. None — обновлений нет или ключ релизов не задан."""
    if not RELEASE_PUBLIC_HEX:
        log.warning("ключ подписи релизов не задан — обновления не устанавливаются")
        return None
    status, m = online.call("GET", "/api/station/update/manifest")
    if status != 200 or not m:
        raise UpdateError(f"манифест обновления не получен ({status})")
    if not online.verify_manifest(m, RELEASE_PUBLIC_HEX):
        raise UpdateError("подпись манифеста обновления не сходится — обновление отклонено")
    if _ver(m.get("version")) <= _ver(__version__):
        return None
    return m


def download_and_install(m):
    """Скачать пакет, проверить размер и sha256, распаковать в <родитель>\\UTIFlasher_<версия>.
    Возвращает путь к новому UTIFlasher.exe. Ошибки — UpdateError (или LicenseError при связи)."""
    if busy.is_busy():
        raise UpdateError("идёт операция — установка после её окончания")
    if not RELEASE_PUBLIC_HEX:
        raise UpdateError("ключ подписи релизов не задан")
    parent = install_parent()
    if parent is None:
        raise UpdateError("программа запущена не из папки UTIFlasher_<версия> — обновление не установлено, "
                          "скачайте версию вручную")
    version = str(m.get("version"))
    _ver(version)
    target = os.path.join(parent, f"UTIFlasher_{version}")
    if os.path.isfile(os.path.join(target, "UTIFlasher.exe")):
        return os.path.join(target, "UTIFlasher.exe")         # уже установлена рядом — просто запускаем её
    if os.path.exists(target):
        raise UpdateError(f"папка {target} уже есть, но в ней нет UTIFlasher.exe")
    tmp = tempfile.mkdtemp(prefix="uti_update_")
    try:
        zip_path = os.path.join(tmp, "update.zip")
        status, _ = online.request("GET", f"/api/station/update/package/{version}",
                                   timeout=online.DOWNLOAD_TIMEOUT, dest=zip_path)
        if status != 200:
            raise UpdateError(f"пакет обновления не скачан ({status})")
        if os.path.getsize(zip_path) != int(m.get("size", -1)):
            raise UpdateError("размер пакета не совпадает с манифестом — установка отменена")
        if _sha256(zip_path) != str(m.get("sha256", "")).lower():
            raise UpdateError("контрольная сумма пакета не совпадает — установка отменена")
        part = target + ".part"
        shutil.rmtree(part, ignore_errors=True)
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(part)
        if not os.path.isfile(os.path.join(part, "UTIFlasher.exe")):
            shutil.rmtree(part, ignore_errors=True)
            raise UpdateError("в пакете нет UTIFlasher.exe")
        os.rename(part, target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return os.path.join(target, "UTIFlasher.exe")


def install_and_restart(m):
    """Установка и запуск новой версии; текущий процесс завершается (hard_exit). Не возвращается при успехе."""
    exe = download_and_install(m)
    subprocess.Popen([exe], cwd=os.path.dirname(exe), close_fds=True,
                     env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))
    from .shell import hard_exit        # ленивый импорт: shell.py импортирует этот модуль
    hard_exit(0)


class UpdateController(QObject):
    """Фон: лицензия и проверка обновлений при старте и каждые 30 минут; установка — когда программа не занята.
    Обязательное обновление (required или версия ниже min_version): разделы закрыты (blocked()), пока оно не
    установлено. Отметка хранится на диске (data/update_required.json) — перезапуск и отсутствие связи блокировку
    не снимают; снимает её только ответ сервера «новее нет» или установка. Открытые разделы при обязательном
    обновлении закрываются, как только не идёт операция (close_sections)."""

    licenseChanged = Signal()
    statusChanged = Signal(str)              # строка статуса обновления (показывается в стартовом окне)
    _bg = Signal(str, object)
    PERIOD_MS = 30 * 60 * 1000
    SHARE_MS = 5 * 60 * 1000

    def __init__(self, parent, is_busy, close_sections=None):
        super().__init__(parent)
        self._parent = parent
        self._is_busy = is_busy              # callable: True, пока идёт операция или открыт раздел
        self._close_sections = close_sections   # callable → True, если все разделы закрылись
        self.pending = load_required()       # обязательное обновление с прошлого запуска — блокирует сразу
        self._installing = False
        self._dialog = False
        self._retry_at = 0.0
        self._first = True
        self._jobs_lock = threading.Lock()
        self._jobs_thread = None
        self._queued = 0
        self._stopping = threading.Event()
        self.status = ""
        self._bg.connect(self._on_bg)
        self._idle = QTimer(self)
        self._idle.timeout.connect(self._tick)
        self._idle.start(2000)
        self._periodic = QTimer(self)
        self._periodic.timeout.connect(self.check_async)
        self._periodic.start(self.PERIOD_MS)
        self._share = QTimer(self)                   # «Итог смены» собирается со всех копий — числа нужны свежие
        self._share.timeout.connect(self.share_async)
        self._share.start(self.SHARE_MS)
        self.check_async()

    def blocked(self):
        return is_required(self.pending)

    def _status(self, text):
        """Строка статуса: сигнал только при изменении текста (можно вызывать из фонового потока)."""
        if text != self.status:
            self.status = text
            self.statusChanged.emit(text)

    def check_async(self):
        self._schedule(2)

    def share_async(self):
        """Отправить учёт дня на сайт. Ошибки не показываем: уйдёт в следующий раз, строки не теряются."""
        self._schedule(1)

    def _schedule(self, job):
        # 2 — полная проверка уже включает отправку смены (1).
        with self._jobs_lock:
            if self._installing or self._stopping.is_set():
                return
            self._queued = max(job, self._queued)
            if self._jobs_thread is None:
                self._jobs_thread = threading.Thread(target=self._drain, daemon=True, name="uti-sync")
                self._jobs_thread.start()

    def _drain(self):
        from . import counters
        while True:
            with self._jobs_lock:
                job, self._queued = self._queued, 0
                if not job or self._stopping.is_set() or self._installing:
                    self._jobs_thread = None
                    return
            try:
                if job == 2:
                    self._worker()
                else:
                    counters.sync_shift()
            except Exception:
                log.exception("Фоновая синхронизация")

    def stop_background(self):
        for timer in (self._periodic, self._share, self._idle):
            timer.stop()
        self._stopping.set()
        with self._jobs_lock:
            worker = self._jobs_thread
        if worker is not None:
            worker.join(timeout=0.25)

    # ---- фоновые потоки (сигналы — в главный поток) ----

    def _worker(self):
        force, self._first = self._first, False
        self._status("Обновления: проверка на сервере…")
        try:
            online.reactivate_saved_key()            # токен сброшен (старой версии отказали) — ключ сохранён
            if self._stopping.is_set():
                return
            online.refresh_if_due(force=force)
        except LicenseError as e:
            log.warning("лицензия: %s", e)
        except Exception:                                   # noqa: BLE001
            log.exception("проверка лицензии")
        if self._stopping.is_set():
            return
        try:
            from . import counters
            counters.sync()                                 # свои числа — на сайт, в ответ сумма всех копий
            if self._stopping.is_set():
                return
            counters.sync_shift()                           # учёт дня — в «Итог смены» всех копий
        except Exception:                                   # noqa: BLE001
            log.exception("общий счётчик")
        if self._stopping.is_set():
            return
        self._bg.emit("lic", None)
        try:
            m = check_update()
        except Exception as e:                              # noqa: BLE001 — нет связи, подпись и т.п.
            log.warning("обновление: %s", e)
            # проверка не удалась — известное обязательное обновление остаётся в силе
            if is_required(self.pending):
                self._status(f"Требуется версия {self.pending.get('version')} — сервер сейчас недоступен ({e})")
            else:
                self._status(f"Обновления: проверка не удалась ({e})")
            return
        if m:
            req = is_required(m)
            if req:
                save_required(m)
            else:
                clear_required()
            extra = " — установится после окончания операции" if busy.is_busy() else ""
            if req:
                extra += " (обязательное: разделы закрыты до установки)"
            self._status(f"Доступна версия {m.get('version')}{extra}")
        else:
            clear_required()                                # сервер ответил: новее нет
            self._status(f"Программа версии {__version__}, новых версий нет")
        self._bg.emit("manifest", m)

    def _install_worker(self, m):
        try:
            # m мог устареть (окно висело, отметка с прошлого запуска): сервер хранит пакет только последней
            # версии и на прежнюю отвечает 404 — поэтому манифест берём заново
            fresh = check_update()
            if fresh is None:                               # выпуск на сервере отозван или заменён не более новым
                clear_required()
                self._bg.emit("gone", None)
                return
            if is_required(fresh):
                save_required(fresh)
            if fresh.get("version") != m.get("version"):
                self._status(f"Загрузка и установка версии {fresh.get('version')}…")
            install_and_restart(fresh)
        except Exception as e:                              # noqa: BLE001
            log.exception("установка обновления")
            self._bg.emit("error", str(e) or repr(e))

    def _on_bg(self, kind, payload):
        if kind == "lic":
            self.licenseChanged.emit()
        elif kind == "manifest":
            if not self._installing:
                self.pending = payload
            self.licenseChanged.emit()
        elif kind == "gone":
            self._installing, self.pending = False, None
            self._status(f"Программа версии {__version__}, новых версий нет")
            self.licenseChanged.emit()
        elif kind == "error":
            self._installing = False
            self._retry_at = time.time() + 600
            self._status(f"Обновление не установлено: {payload}. Повтор через 10 минут.")
            QMessageBox.warning(self._parent, "Обновление не установлено", str(payload))

    # ---- установка в главном потоке ----

    def _tick(self):
        m = self.pending
        if not m or self._installing or self._dialog or time.time() < self._retry_at:
            return
        req = is_required(m)
        from . import counters
        if counters.local_only:
            # Не устанавливать поверх Beta пакет стабильного канала. blocked() остаётся в силе.
            if req and not busy.is_busy() and self._is_busy() and self._close_sections:
                self._close_sections()
            self._status(("Требуется обновление. " if req else "Доступно обновление. ")
                         + "Для стенда установите актуальную сборку Beta отдельно.")
            return
        # необязательное ждёт, пока закроют разделы; обязательное — только окончания операции (прошивки)
        if busy.is_busy() or (not req and self._is_busy()):
            self._status(f"Версия {m.get('version')} установится после окончания операции")
            return
        self._dialog = True
        try:
            notes = str(m.get("notes") or "")
            if req:
                box = QMessageBox(QMessageBox.Warning, "Требуется обновление",
                                  f"Вышла версия {m.get('version')} (сейчас {__version__}). Разделы программы "
                                  f"недоступны до установки обновления — открытые разделы будут закрыты."
                                  f"\n\n{notes}", QMessageBox.NoButton, self._parent)
                ok = box.addButton("Установить", QMessageBox.AcceptRole)
                box.setEscapeButton(ok)
                box.exec()
                go = True
                if self._is_busy() and self._close_sections is not None and not self._close_sections():
                    self._retry_at = time.time() + 60       # раздел не закрылся (идёт операция) — через минуту
                    return
            else:
                go = QMessageBox.question(
                    self._parent, "Обновление",
                    f"Доступна версия {m.get('version')} (сейчас {__version__}).\n\n{notes}\n\n"
                    "Установить сейчас? Программа перезапустится.") == QMessageBox.Yes
        finally:
            self._dialog = False
        if go:
            self._installing = True
            self._status(f"Загрузка и установка версии {m.get('version')}…")
            threading.Thread(target=self._install_worker, args=(m,), daemon=True).start()
        else:
            self.pending = None                             # спросим снова при следующей проверке
