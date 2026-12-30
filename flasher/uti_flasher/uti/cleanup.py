r"""Обновление с сервера: очистка старых версий рядом с установленной.

На компьютере разработки автоматическая очистка отключена локальной меткой вне сборки.
На рабочих станциях на локальных дисках ищутся папки, в имени которых есть
flasher/флешер (UTIFlasher, UTIFlasher_0.7.3, UTIFlasher_old, Flasher, Flasher — копия, УТИ Флешер, ...)
и внутри которых есть UTIFlasher.exe. Все такие папки, кроме текущей запущенной, удаляются целиком
вместе с data.
Текущая папка, её вложенные папки и папки-предки не трогаются; занятые и защищённые папки пропускаются.
Ярлыки (рабочий стол, «Пуск», панель задач), ведущие на удалённые копии или в никуда, удаляются.
Работает только в собранной программе (из исходников ничего не удаляет). Ошибки пишутся в журнал
data\UTIFlasher_cleanup.log рядом с программой и не роняют программу.

inherit_data — перенос data предыдущей версии в новую при обновлении через сайт.
"""

import ctypes
import datetime
import os
import re
import shutil
import stat
import sys
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator

_NAME = re.compile(r"^UTIFlasher_(\d+(?:\.\d+)*)$", re.IGNORECASE)
_DEL_SUFFIX = ".old-del"
_EMPTY_NAME = re.compile(r".*(?:flasher|флешер).*\.old-del", re.IGNORECASE)
_KEEP_DIR = "UTIFlasher_data_keep"
_LOG = "UTIFlasher_cleanup.log"
_SKIP_NAMES = {"$recycle.bin", "system volume information", "config.msi", "$winreagent", "$sysreset", "recovery"}
_SKIP_ROOT = {"windows", "windows.old", "$windows.~bt", "$windows.~ws", "msocache"}
_REPARSE = 0x400
_process = None


def protected_station():
    # Публичная копия не удаляет другие установки Флешера.
    return True


def _empty_tree(path):
    """Only real empty directories, including otherwise empty nested leftovers."""
    if _is_reparse(os.lstat(path)):
        return False
    with os.scandir(path) as entries:
        return all(e.is_dir(follow_symlinks=False) and _empty_tree(e.path) for e in entries)


def _empty_remnant(path):
    if not _EMPTY_NAME.fullmatch(os.path.basename(path)):
        return False
    try:
        return _empty_tree(path)
    except OSError:
        return False


def _remove_empty_tree(path):
    if _is_reparse(os.lstat(path)):
        raise OSError("папка является ссылкой")
    with os.scandir(path) as entries:
        children = [e.path for e in entries if e.is_dir(follow_symlinks=False)]
    for child in children:
        _remove_empty_tree(child)
    os.rmdir(path)


def _ver(v):
    return tuple(int(x) for x in v.split("."))


def _log(parent, text):
    try:
        with open(os.path.join(parent, _LOG), "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {text}\n")
    except OSError:
        pass


def _logger(path):
    """Функция записи в журнал очистки (или None, если писать некуда)."""
    if not path:
        return None

    def write(text):
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {text}\n")
        except OSError:
            pass
    return write


def _cleanup_log_path(current_exe):
    exe_dir = os.path.dirname(os.path.abspath(current_exe))
    for d in (os.path.join(exe_dir, "data"), exe_dir,
              os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "UTIFlasher")):
        try:
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, _LOG)
            with open(path, "a", encoding="utf-8"):
                pass
            return path
        except OSError:
            continue
    return None


def local_drives():
    """Корни локальных несъёмных дисков (C:\\, D:\\, ...). Сетевые и съёмные не трогаем."""
    if sys.platform != "win32":
        return []
    try:
        k = ctypes.windll.kernel32
        mask = k.GetLogicalDrives()
        out = []
        for i in range(26):
            if mask & (1 << i):
                root = f"{chr(65 + i)}:\\"
                if k.GetDriveTypeW(ctypes.c_wchar_p(root)) == 3:      # DRIVE_FIXED
                    out.append(root)
        return out
    except Exception:                                # noqa: BLE001
        return []


def _has_exe(path):
    try:
        with os.scandir(path) as it:
            return any(e.name.lower() == "utiflasher.exe" and e.is_file(follow_symlinks=False) for e in it)
    except OSError:
        return False


def _is_reparse(st):
    return bool(getattr(st, "st_file_attributes", 0) & _REPARSE)


def _current_variants(current_dir):
    """Путь текущей папки как записан и как реальный путь (на случай запуска через ссылку/junction)."""
    out = []
    for p in (os.path.abspath(current_dir), os.path.realpath(current_dir)):
        p = os.path.normcase(p)
        if p not in out:
            out.append(p)
    return out


def _protected(path, current_dir):
    """Текущая папка, её подпапки и предки — не удаляем."""
    if not current_dir:
        return False
    a = os.path.normcase(os.path.abspath(path))
    for c in _current_variants(current_dir):
        try:
            if os.path.commonpath([a, c]) in (a, c):
                return True
        except ValueError:
            continue
    return False


def _iter_copies(roots: Iterable[str], current_exe: str | None = None, *, remnants_only=False, log=None,
                 verified=False) -> Iterator[str]:
    """Найти папки-копии программы в roots (в имени есть flasher/флешер и есть UTIFlasher.exe).
    Папки-ссылки/точки монтирования не обходятся, системные каталоги Windows пропускаются."""
    current_dir = os.path.dirname(os.path.abspath(current_exe)) if current_exe else None
    current = _current_variants(current_dir) if current_dir else []
    ancestors = set()
    for folder in current:
        while folder != os.path.dirname(folder):
            folder = os.path.dirname(folder)
            ancestors.add(folder)
    # Сначала спускаемся к соседям текущей версии, не обходя весь диск до первого удаления.
    for root in sorted(roots, key=lambda p: os.path.normcase(os.path.abspath(p)) not in ancestors):
        root = os.path.abspath(root)
        base = os.path.normcase(root)
        if not os.path.isdir(root) or any(base == c or base.startswith(c + os.sep) for c in current):
            continue
        stack = [root]
        while stack:
            d = stack.pop()
            try:
                with os.scandir(d) as it:
                    entries = list(it)
            except OSError:
                continue
            if verified and d != root and os.path.normcase(d) not in ancestors:
                if any(e.name.casefold() == "utiflasher.exe" for e in entries):
                    yield d
                    continue
                if _NAME.fullmatch(os.path.basename(d)):
                    try:
                        if _empty_tree(d):
                            yield d
                            continue
                    except OSError:
                        continue
            priority = []
            for e in entries:
                try:
                    if not e.is_dir(follow_symlinks=False):
                        continue
                    if _is_reparse(e.stat(follow_symlinks=False)):
                        continue
                except OSError:
                    continue
                p = e.path
                low = e.name.lower()
                if verified and low == _KEEP_DIR.lower():
                    continue
                if low in _SKIP_NAMES:
                    continue
                if low in _SKIP_ROOT and d == root:
                    continue
                key = os.path.normcase(p)
                if key in current:
                    continue
                if key in ancestors:
                    priority.append(p)
                    continue
                # Обновление распаковывается параллельно с поиском копий.
                if low.startswith("utiflasher_") and low.endswith(".part"):
                    continue
                version = _NAME.match(e.name)
                if version:
                    from . import __version__
                    if _ver(version.group(1)) > _ver(__version__):
                        continue
                if _EMPTY_NAME.fullmatch(low):
                    if _empty_remnant(p):
                        yield p
                        continue
                    if not _has_exe(p):
                        if log:
                            log(f"остаток .old-del не пуст, содержит ссылку или недоступен: {p}")
                        continue
                if low == "o1" and os.path.isfile(os.path.join(p, "Golden.o1")):
                    continue
                if remnants_only:
                    stack.append(p)
                    continue
                if not verified and ("flasher" in low or "флешер" in low) and _has_exe(p):
                    if os.path.isfile(os.path.join(p, "O1", "Golden.o1")):
                        continue
                    yield p
                    continue
                stack.append(p)                     # имя похоже, но exe нет — вдруг копия вложена глубже
            stack.extend(priority)


def find_copies(roots: Iterable[str], current_exe: str | None = None) -> list[str]:
    """Вернуть список копий без удаления."""
    return list(_iter_copies(roots, current_exe))


def _retry_rm(func: Callable, path: str, error: BaseException) -> None:
    if not isinstance(error, PermissionError) or func not in (os.unlink, os.remove, os.rmdir):
        raise error
    if _is_reparse(os.lstat(path)):
        raise error
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    func(path)


def _rmtree(path: str) -> None:
    """Оставить EXE до конца, чтобы незавершённую очистку можно было продолжить."""
    with os.scandir(path) as scan:
        entries = sorted(scan, key=lambda e: e.name.lower() == "utiflasher.exe")
    for entry in entries:
        if entry.is_dir(follow_symlinks=False):
            if sys.version_info >= (3, 12):
                shutil.rmtree(entry.path, onexc=_retry_rm)
            else:
                shutil.rmtree(entry.path, onerror=lambda f, p, e: _retry_rm(f, p, e[1]))
        else:
            try:
                os.unlink(entry.path)
            except PermissionError as error:
                _retry_rm(os.unlink, entry.path, error)
    os.rmdir(path)


def _remove_one(path: str, log: Callable[[str], None] | None = None) -> str | None:
    """Вернуть фактический путь для повтора или None после полного удаления."""
    path = os.path.abspath(path)
    tmp = path
    try:
        if os.path.isfile(os.path.join(path, "O1", "Golden.o1")):
            if log:
                log(f"сохранён переносной комплект Golden: {path}")
            return path
        if _is_reparse(os.lstat(path)):
            return path
        if not _has_exe(path):
            if not _empty_remnant(path):
                return path
            # Только rmdir: если между проверкой и удалением появился файл, он останется.
            _remove_empty_tree(path)
            if log:
                log(f"удалена пустая папка после очистки: {path}")
            return None
        # Не удалять целиком папку с пользовательскими файлами рядом с программой.
        with os.scandir(path) as entries:
            if any(e.name.lower() not in {"utiflasher.exe", "_internal", "data", "desktop.ini"}
                   or _is_reparse(e.stat(follow_symlinks=False)) for e in entries):
                if log:
                    log(f"сохранена папка с дополнительными файлами или ссылками: {path}")
                return path
        if not path.lower().endswith(_DEL_SUFFIX):
            dest = path + _DEL_SUFFIX
            # Не заменять и не трогать чужой/занятый остаток предыдущего удаления.
            if os.path.lexists(dest):
                dest = f"{path}.retry-{os.getpid()}-{time.monotonic_ns()}{_DEL_SUFFIX}"
            os.rename(path, dest)
            tmp = dest
    except OSError as e:
        if log:
            log(f"пропущено (занято или нет прав): {path}: {e}")
        return path
    try:
        _rmtree(tmp)
        if os.path.lexists(tmp):
            raise OSError("папка осталась на диске")
    except OSError as e:
        if log:
            log(f"удаление не завершено: {tmp}: {e}")
        return tmp
    if log:
        log(f"удалена копия программы: {path}")
    return None


def remove_copies(paths, current_exe=None, log=None):
    """Удалить перечисленные папки-копии (кроме защищённых). Возвращает (удалённые, пропущенные)."""
    current_dir = os.path.dirname(os.path.abspath(current_exe)) if current_exe else None
    removed, skipped = [], []
    for path in paths:
        if _protected(path, current_dir) or os.path.isfile(os.path.join(path, "O1", "Golden.o1")):
            continue
        pending = _remove_one(path, log)
        if pending is None:
            removed.append(os.path.abspath(path))
        else:
            skipped.append(pending)
    return removed, skipped


def _target_inside(target, dirs):
    t = os.path.normcase(os.path.abspath(target))
    for d in dirs:
        dd = os.path.normcase(os.path.abspath(d))
        try:
            if os.path.commonpath([t, dd]) == dd:
                return True
        except ValueError:
            continue
    return False


def _is_old_target(target):
    """Ярлык на UTIFlasher.exe, которого уже нет (старая копия удалена/переименована)."""
    t = (target or "").strip()
    return bool(t) and os.path.basename(t).lower() == "utiflasher.exe" and not os.path.exists(t)


def remove_old_shortcuts(current_exe, deleted=(), dirs=None, log=None):
    """Удалить ярлыки, ведущие на удалённые копии или на несуществующий UTIFlasher.exe.
    Ярлык на текущую программу и ярлыки на другие программы не трогаются."""
    if sys.platform != "win32":
        return []
    from . import shortcuts
    cur = os.path.normcase(os.path.abspath(current_exe))
    folders = shortcuts.folders() if dirs is None else list(dirs)
    deleted = [os.path.abspath(d) for d in deleted]
    removed = []
    ole = ctypes.windll.ole32
    inited = ole.CoInitializeEx(None, 2) >= 0
    try:
        for base in folders:
            if not base or not os.path.isdir(base):
                continue
            for root, _, names in os.walk(base):
                for name in names:
                    if not name.lower().endswith(".lnk"):
                        continue
                    path = os.path.join(root, name)
                    try:
                        link = shortcuts.Link(path)
                        try:
                            target = link.target()
                        finally:
                            link.close()
                    except Exception:            # noqa: BLE001 — битый/чужой ярлык не должен мешать очистке
                        continue
                    t = (target or "").strip()
                    if not t:
                        continue
                    if os.path.normcase(os.path.abspath(t)) == cur:
                        continue
                    if not ((deleted and _target_inside(t, deleted)) or _is_old_target(t)):
                        continue
                    try:
                        os.remove(path)
                    except OSError as e:
                        if log:
                            log(f"ярлык не удалён: {path}: {e}")
                        continue
                    removed.append(path)
                    if log:
                        log(f"удалён старый ярлык: {path} -> {t}")
                    try:
                        ctypes.windll.shell32.SHChangeNotify(0x2000, 5, ctypes.c_wchar_p(path), None)
                    except Exception:            # noqa: BLE001
                        pass
    except Exception as e:                       # noqa: BLE001 — очистка не должна ронять программу
        if log:
            log(f"ярлыки не проверены: {e!r}")
    finally:
        if inited:
            ole.CoUninitialize()
    return removed


def remove_all_copies(roots=None, current_exe=None, dirs=None, log=None):
    """Удалить все копии программы, кроме текущей, и их ярлыки.
    Возвращает {"removed": [...], "skipped": [...], "shortcuts": [...]}.
    Без current_exe работает только в собранном exe (из исходников ничего не делает)."""
    if roots is None and protected_station():
        return {"removed": [], "skipped": [], "shortcuts": []}
    if current_exe is None:
        if sys.platform != "win32" or not getattr(sys, "frozen", False):
            return {"removed": [], "skipped": [], "shortcuts": []}
        current_exe = sys.executable
    current_exe = os.path.abspath(current_exe)
    if log is None:
        log = _logger(_cleanup_log_path(current_exe))
    roots = local_drives() if roots is None else list(roots)
    if log:
        log(f"начат поиск копий: {roots!r}")
    removed, skipped = remove_copies(_iter_copies(roots, current_exe, log=log), current_exe, log)
    if log:
        log(f"поиск завершён: удалено {len(removed)}, пропущено {len(skipped)}")
    links = remove_old_shortcuts(current_exe, removed, dirs, log)
    return {"removed": removed, "skipped": skipped, "shortcuts": links}


def _older_siblings(exe, log):
    """Проверить соседей напрямую, даже когда путь установки не виден при обходе диска."""
    from . import __version__

    current = os.path.dirname(os.path.abspath(exe))
    parent = os.path.dirname(current)
    if not _NAME.fullmatch(os.path.basename(current)) and os.path.basename(current).lower() != "utiflasher":
        return []
    older = []
    try:
        with os.scandir(parent) as entries:
            for entry in entries:
                name = entry.name
                if name.lower().endswith(_DEL_SUFFIX):
                    name = re.sub(r"\.retry-\d+-\d+$", "", name[:-len(_DEL_SUFFIX)])
                match = _NAME.fullmatch(name)
                if not match or _ver(match[1]) >= _ver(__version__) or _protected(entry.path, current):
                    continue
                try:
                    if (entry.is_dir(follow_symlinks=False) and not _is_reparse(entry.stat(follow_symlinks=False))
                            and (_has_exe(entry.path) or _empty_remnant(entry.path))):
                        older.append(entry.path)
                except OSError as exc:
                    if log:
                        log(f"не удалось проверить версию {entry.path}: {exc}")
    except OSError as exc:
        if log:
            log(f"не удалось прочитать папку версий {parent}: {exc}")
    return older


def _clean_versions(exe, log):
    pending = _older_siblings(exe, log)
    removed = []
    if log:
        log(f"соседних старых версий: {len(pending)}")
    # Старый процесс, его очистка и DLL могут освободиться в разное время.
    for delay in (0, 1, 2, 4, 8, 15):
        if not pending:
            break
        if delay:
            time.sleep(delay)
        done, pending = remove_copies(pending, exe, log)
        removed.extend(done)
        pending = [p for p in pending if os.path.lexists(p)]
    return removed, pending


def _known_binary(exe):
    """Проверить продукт и версию по ресурсам Windows, независимо от имени папки."""
    from . import __version__
    try:
        import win32api
        info = win32api.GetFileVersionInfo(exe, "\\")
        ms, ls = info["FileVersionMS"], info["FileVersionLS"]
        version = (ms >> 16, ms & 65535, ls >> 16, ls & 65535)
        if not (0 < version[0] and version <= (_ver(__version__) + (0,) * 4)[:4]):
            return False
        for language, page in win32api.GetFileVersionInfo(exe, r"\VarFileInfo\Translation"):
            key = f"\\StringFileInfo\\{language:04X}{page:04X}\\"
            if (win32api.GetFileVersionInfo(exe, key + "OriginalFilename").lower() == "utiflasher.exe"
                    and win32api.GetFileVersionInfo(exe, key + "ProductName") == "УТИ Флешер"):
                return True
    except Exception:
        return False
    return False


def _retire(path, current, log):
    """Удалять только файлы флешера. В смешанной папке сторонние файлы остаются."""
    if protected_station() or _protected(path, current) or os.path.isdir(os.path.join(path, "O1")):
        return False
    if _is_reparse(os.lstat(path)):
        return False
    if _empty_remnant(path):
        _remove_empty_tree(path)
        return True
    exe = os.path.join(path, "UTIFlasher.exe")
    if not os.path.lexists(exe):
        if _NAME.fullmatch(os.path.basename(path)) and _empty_tree(path):
            _remove_empty_tree(path)
            return True
        return False
    if _is_reparse(os.lstat(exe)) or not _known_binary(exe):
        if log:
            log(f"пропуск: продукт или версия не подтверждены: {path}")
        return False
    internal = os.path.join(path, "_internal")
    data = os.path.join(path, "data")
    # Занятый EXE оставляем вместе с библиотеками до следующей попытки.
    os.remove(exe)
    if (os.path.isdir(internal) and not _is_reparse(os.lstat(internal))
            and os.path.isfile(os.path.join(internal, "assets", "certs", "uti_root_ca.pem"))
            and os.path.isfile(os.path.join(internal, "base_library.zip"))):
        shutil.rmtree(internal)
    if os.listdir(path) == ["data"] and os.path.isdir(data) and not _is_reparse(os.lstat(data)):
        # Не перемещаем data в произвольной папке, где она может принадлежать другой программе.
        name = os.path.basename(path)
        if _NAME.fullmatch(name) or name.lower() == "utiflasher":
            keep = os.path.join(os.path.dirname(path), _KEEP_DIR)
            if not os.path.lexists(keep):
                os.mkdir(keep)
            if not _is_reparse(os.lstat(keep)):
                dest = os.path.join(keep, name)
                if not os.path.lexists(dest):
                    os.mkdir(dest)
                if _is_reparse(os.lstat(dest)):
                    return True
                dest = os.path.join(dest, f"data_{time.time_ns()}")
                os.rename(data, dest)
                if log:
                    log(f"данные сохранены: {dest}")
    if not os.listdir(path):
        os.rmdir(path)
    elif log:
        log(f"EXE удалён, дополнительные файлы сохранены: {path}")
    return True


def _clean_release(here, log):
    from . import __version__, shortcuts
    if (protected_station() or os.path.basename(here).casefold() != f"utiflasher_{__version__}"
            or not _known_binary(sys.executable) or os.path.isdir(os.path.join(here, "O1"))):
        return 0
    roots = local_drives()
    if os.path.splitdrive(here)[0].upper() + "\\" not in roots:
        return 0
    keep = shortcuts.repoint()
    pending = _iter_copies(roots, sys.executable, verified=True, log=log)
    removed = []
    for delay in (0, 2, 5, 15):
        if delay:
            if not pending:
                break
            time.sleep(delay)
        retry = []
        for path in pending:
            if os.path.basename(path).lower() in keep:
                continue
            try:
                if _retire(path, here, log):
                    removed.append(path)
                    if log:
                        log(f"удалена копия: {path}")
            except OSError as exc:
                if log:
                    log(f"не удалось завершить очистку: {path}: {exc}")
                retry.append(path)
        pending = retry
    if log:
        log(f"удалено: {len(removed)}, занято или недоступно: {len(pending)}")
    return int(bool(pending))


def run_cleanup():
    """Однократная очистка в отдельном процессе, без запуска интерфейса."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return 2
    if protected_station():
        return 0
    log = _logger(_cleanup_log_path(sys.executable))
    try:
        if log:
            log(f"процесс очистки запущен, PID {os.getpid()}: {sys.executable}")
        here = os.path.dirname(os.path.abspath(sys.executable))
        from . import RELEASE
        if RELEASE:
            return _clean_release(here, log)
        if os.path.isdir(os.path.join(here, "O1")):
            roots = local_drives()
            if log:
                log(f"переносная сборка: поиск только пустых .old-del на {roots!r}")
            paths = _iter_copies(roots, sys.executable, remnants_only=True, log=log)
            return _finish_remnants(paths, here, log)
        if _NAME.fullmatch(os.path.basename(here)):
            drive = os.path.splitdrive(here)[0] + "\\"
            if ctypes.windll.kernel32.GetDriveTypeW(drive) != 3:
                if log:
                    log("пропуск: каталог установки не на локальном несъёмном диске")
                return 1
            removed, pending = _clean_versions(sys.executable, log)
            if log:
                log(f"старые версии: удалено {len(removed)}, осталось {len(pending)}")
            remove_old_shortcuts(sys.executable, removed, None, log)
        result = remove_all_copies(current_exe=sys.executable, log=log)
        if result["skipped"]:
            time.sleep(2)                        # старый exe мог ещё завершаться (переход на новую версию)
            more, left = remove_copies(result["skipped"], sys.executable, log)
            if more:
                result["removed"] += more
                links = remove_old_shortcuts(sys.executable, more, None, log)
                if links and log:
                    log(f"удалено ярлыков после повтора: {len(links)}")
            if log and left:
                log(f"очистка при запуске: не удалось удалить {len(left)} папок (заняты или нет прав)")
            if left:
                return 1
        return 0
    except Exception as e:                       # noqa: BLE001 — очистка не должна ронять программу
        if log:
            log(f"ошибка очистки при запуске: {e!r}")
        return 1


def _finish_remnants(paths, here, log):
    pending = []
    for delay in (0, 1, 2, 4, 8, 15):
        if delay:
            if not pending:
                break
            time.sleep(delay)
            paths, pending = pending, []
        for path in paths:
            if _protected(path, here) or not _empty_remnant(path):
                continue
            try:
                _remove_empty_tree(path)
                if log:
                    log(f"удалена пустая папка: {path}")
            except OSError as exc:
                pending.append(path)
                if log:
                    log(f"не удалось удалить {path}: {exc}")
    return int(bool(pending))


def _launch(argument):
    return subprocess.Popen(
        [sys.executable, argument], cwd=os.path.dirname(sys.executable),
        env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"), close_fds=True,
    )


def start_background_cleanup():
    """Закрытие окна через TerminateProcess не должно обрывать обход диска."""
    global _process
    if sys.platform != "win32" or not getattr(sys, "frozen", False) or protected_station():
        return None
    if _process is not None and _process.poll() is None:
        return _process
    log = _logger(_cleanup_log_path(sys.executable))
    try:
        _process = _launch("--cleanup-copies")
        if log:
            log(f"запрошена очистка, PID {_process.pid}")
        return _process
    except OSError as exc:
        if log:
            log(f"не удалось запустить очистку: {exc}")
        return None


def isolated_check():
    """Самопроверка EXE: только временные макеты, без дисков и ярлыков пользователя."""
    with tempfile.TemporaryDirectory(prefix="uti-cleanup-") as root:
        from . import __version__
        current = os.path.join(root, f"UTIFlasher_{__version__}")
        old = os.path.join(root, "UTIFlasher_0.1")
        for folder in (current, old):
            os.mkdir(folder)
            with open(os.path.join(folder, "UTIFlasher.exe"), "xb") as f:
                f.write(b"fixture")
        exe = os.path.join(current, "UTIFlasher.exe")
        os.mkdir(old + _DEL_SUFFIX)
        removed, pending = _clean_versions(exe, None)
        return 0 if (set(removed) == {old, old + _DEL_SUFFIX} and not pending and os.path.isfile(exe)
                     and not os.path.exists(old) and not os.path.exists(old + _DEL_SUFFIX)) else 1


def check_subprocess():
    if not getattr(sys, "frozen", False):
        return "только EXE"
    code = _launch("--cleanup-selftest").wait(timeout=30)
    if code:
        raise RuntimeError(f"самопроверка очистки: код {code}")
    return "OK"


def _data_sources(parent, cur):
    """Папки data прошлых установок, новые первыми: соседние UTIFlasher_<версия меньше текущей>
    и сохранённые в UTIFlasher_data_keep\\<имя>\\data*."""
    found = []
    try:
        names = os.listdir(parent)
    except OSError:
        return []
    for name in names:
        mm = _NAME.match(name)
        if mm and _ver(mm.group(1)) < cur:
            found.append((_ver(mm.group(1)), 1, os.path.join(parent, name, "data")))
    keep = os.path.join(parent, _KEEP_DIR)
    for name in (os.listdir(keep) if os.path.isdir(keep) else []):
        mm = _NAME.match(name)
        if not mm:
            continue
        d = os.path.join(keep, name)
        for sub in sorted(os.listdir(d), reverse=True):          # data_<дата> новее data
            if sub.startswith("data"):
                found.append((_ver(mm.group(1)), 0, os.path.join(d, sub)))
    found.sort(reverse=True)
    return [p for _, _, p in found if os.path.isdir(p) and os.listdir(p)]


def inherit_data(log=None):
    r"""Новая версия, установленная обновлением в <родитель>\UTIFlasher_<версия>, получает data предыдущей:
    настройки, обучающие примеры и модели камеры, журналы, лицензию. Без этого каждая версия начинала
    с пустого набора — «нет модели» у ночной камеры (2026-11-25). Только если своей data ещё нет.
    Старая data не трогается (её потом удалит очистка при запуске). Возвращает путь источника или None."""
    if not getattr(sys, "frozen", False):
        return None
    here = os.path.dirname(sys.executable)
    m = _NAME.match(os.path.basename(here))
    target = os.path.join(here, "data")
    if not m or os.path.exists(target):
        return None
    parent = os.path.dirname(here)
    for src in _data_sources(parent, _ver(m.group(1))):
        tmp = target + ".part"
        try:
            if os.path.exists(tmp):
                shutil.rmtree(tmp)
            shutil.copytree(src, tmp)
            os.rename(tmp, target)
        except OSError as e:
            _log(parent, f"data не перенесена из {src}: {e}")
            shutil.rmtree(tmp, ignore_errors=True)
            if log:
                log(f"не удалось перенести data из {src}: {e}")
            raise
        _log(parent, f"data прошлой версии скопирована: {src} -> {target}")
        return src
    return None
