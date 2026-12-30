"""Сбор ошибок всех разделов: локальная очередь и отправка на сайт УТИ.

Текст исключения и строки исходника могут содержать данные устройства.
Для диагностики оставляем тип ошибки, имена функций и номера строк.
"""

import json
import os
import platform
import sys
import threading
import traceback
import uuid
from datetime import datetime, timezone

from utilic import machine_code, online
from . import __version__

_QUEUE_FILE = "client_errors.jsonl"
_MAX_REPORTS = 100
_io_lock = threading.RLock()
_flush_lock = threading.Lock()


def _path():
    return os.path.join(online.state_dir(), _QUEUE_FILE)


def _read():
    rows = []
    try:
        with open(_path(), encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                    continue
                # Старые версии сохраняли полный traceback, включая текст ответа сервера.
                if row.pop("_format", None) != 2:
                    row = {key: row.get(key) for key in ("id", "section", "occurred_at")}
                    row.update(message="[СКРЫТО]", exception="Exception", traceback="[СКРЫТО]", context={})
                rows.append(row)
    except (OSError, UnicodeError):
        return []
    return rows


def _write(rows):
    tmp = _path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(dict(row, _format=2), ensure_ascii=False) + "\n")
    os.replace(tmp, _path())


def _section(text):
    text = text.lower().replace("\\", "/")
    for marker, name in (("routerflash/", "router"), ("/flasher/", "camera"), ("/manet/", "manet"),
                         ("/minipc/", "minipc")):
        if marker in text:
            return name
    return None


def capture(exc, section=None):
    frames = []
    for frame, line in traceback.walk_tb(exc.__traceback__):
        code = frame.f_code
        section = section or _section(code.co_filename)
        frames.append(f"{code.co_name}:{line}")
    kind = type(exc).__name__[:200]
    location = frames[-1] if frames else ""
    return {
        "id": str(uuid.uuid4()),
        "section": section or "shell",
        "exception": kind,
        "message": f"{kind}: {location}" if location else kind,
        "traceback": "\n".join(frames)[-30000:] or kind,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "context": {
            "os": platform.platform()[:200],
            "python": platform.python_version(),
            "thread": "main" if threading.current_thread() is threading.main_thread() else "worker",
        },
    }


def enqueue(report):
    with _io_lock:
        rows = _read()[-(_MAX_REPORTS - 1):]
        rows.append(report)
        _write(rows)


def report(exc, section=None):
    """Поставить ошибку в очередь и запустить отправку, не прерывая работу раздела."""
    try:
        enqueue(capture(exc, section))
    except OSError:
        return
    flush_async()


def flush(send=None):
    """Отправить очередь. Возвращает число принятых сервером отчётов."""
    if not _flush_lock.acquire(blocking=False):
        return 0
    accepted = 0
    try:
        rows = _read()
        delivered = set()
        token = online.saved_token()
        if not token:
            return 0
        call = send or online.call
        for row in rows:
            payload = dict(row, token=token, machine_code=machine_code(), client_version=__version__)
            try:
                status, _body = call("POST", "/api/station/client-errors", payload)
            except Exception:                    # noqa: BLE001 — диагностика не должна создавать новую ошибку
                break
            if status not in (200, 201, 422):
                break
            delivered.add(row["id"])
            if status != 422:  # отклонённую запись повторять бессмысленно
                accepted += 1
        with _io_lock:
            current = _read()
            _write([row for row in current if row.get("id") not in delivered])
        return accepted
    except OSError:
        return accepted
    finally:
        _flush_lock.release()


def flush_async():
    threading.Thread(target=flush, name="uti-error-report", daemon=True).start()


def install():
    """Перехват необработанных исключений главного и рабочих потоков."""
    old_sys_hook = sys.excepthook

    def sys_hook(exc_type, exc, tb):
        if exc is not None:
            report(exc)
        if old_sys_hook is sys.__excepthook__:
            if sys.stderr:
                print(exc_type.__name__, file=sys.stderr)
        else:
            old_sys_hook(exc_type, exc, tb)

    old_thread_hook = threading.excepthook

    def thread_hook(args):
        if args.exc_value is not None:
            report(args.exc_value)
        if old_thread_hook is threading.__excepthook__:
            if sys.stderr and args.exc_type is not SystemExit:
                print(args.exc_type.__name__, file=sys.stderr)
        else:
            old_thread_hook(args)

    sys.excepthook = sys_hook
    threading.excepthook = thread_hook
    flush_async()
