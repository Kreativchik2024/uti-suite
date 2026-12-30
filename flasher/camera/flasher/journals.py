"""Архивация завершённых журналов камер и чтение их при разметке."""
import io
import os
import re
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def open_journal(path):
    path = Path(path)
    if path.exists():
        with path.open(encoding="utf-8", errors="replace") as stream:
            yield stream
    else:
        with zipfile.ZipFile(path.with_suffix(".zip")) as archive, archive.open(path.name) as raw:
            with io.TextIOWrapper(raw, encoding="utf-8", errors="replace") as stream:
                yield stream


def _archive(path, cutoff):
    target = path.with_suffix(".zip")
    if path.is_symlink() or not path.is_file() or target.exists():
        return 0
    original = path.stat()
    if original.st_mtime >= cutoff or original.st_size < 512:
        return 0
    # Создание с 'x': две линии не могут перезаписать архив друг друга.
    archive = zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED)
    try:
        with archive:
            archive.write(path, path.name)
        saved = original.st_size - target.stat().st_size
        if saved <= 0:
            target.unlink()
            return 0
        with zipfile.ZipFile(target) as check, check.open(path.name) as packed, path.open("rb") as source:
            while chunk := source.read(65536):
                if packed.read(len(chunk)) != chunk:
                    raise OSError("Содержимое архива отличается от журнала")
            if packed.read(1):
                raise OSError("Длина архива отличается от журнала")
        current = path.stat()
        if not os.path.samestat(original, current) or current.st_mtime_ns != original.st_mtime_ns:
            raise OSError("Журнал изменился во время архивации")
    except Exception:
        target.unlink(missing_ok=True)
        raise
    path.unlink()
    return saved


def archive_old(logs, days, stop, now=None):
    """Только logs/<сеанс>/<номер>/journal.log. Возвращает число архивов, экономию и число ошибок."""
    root = Path(logs)
    if days <= 0 or not root.is_dir():
        return 0, 0, 0
    cutoff = (time.time() if now is None else now) - days * 86400
    count = saved = errors = 0
    for session in root.iterdir():
        if stop.is_set():
            break
        if not re.fullmatch(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d", session.name):
            continue
        if session.is_symlink() or session.is_junction() or not session.is_dir():
            continue
        for folder in session.iterdir():
            if stop.is_set():
                return count, saved, errors
            if not folder.name.isdigit() or folder.is_symlink() or folder.is_junction():
                continue
            try:
                delta = _archive(folder / "journal.log", cutoff)
                count += int(delta > 0)
                saved += delta
            except (OSError, ValueError, zipfile.BadZipFile):
                errors += 1
    return count, saved, errors
