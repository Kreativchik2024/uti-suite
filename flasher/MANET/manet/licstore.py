"""Хранилище лицензий модулей связи на сервере. По умолчанию — сайт учёта (страница администратора
«Лицензии модулей связи», API станций comm-licenses); запасные варианты — SFTP или общая папка (lic_host).

На сервере: ~/<lic_dir>/<папка партии>/{Licence_….dat, …Serial Number….xlsx}. Программа зеркалит хранилище
в свою папку (кэш) и работает с копией: сервер недоступен — берётся последняя скачанная копия.
Выложить: зеркалирование локальной папки на сервер (только .dat и .xlsx).

Вместо адреса сервера можно указать путь к общей папке (\\\\server\\share или C:\\…) — тогда без SFTP.
"""

import hashlib
import json
import os
import posixpath
import shutil
import stat

EXTS = (".dat", ".xlsx")


def wanted(name):
    return name.lower().endswith(EXTS) and not name.startswith("~$")


def _safe_rel(rel):
    """Путь, пришедший с сервера: части — обычные имена без «..», «\\», «:», пустых. Иначе None."""
    rel = str(rel or "")
    if "\\" in rel or ":" in rel:
        return None
    parts = rel.split("/")
    for p in parts:
        if not p or p in (".", "..") or ".." in p:
            return None
    return "/".join(parts)


def _inside(root, rel):
    """Локальный путь внутри root для безопасного rel, иначе None."""
    safe = _safe_rel(rel)
    if safe is None:
        return None
    base = os.path.abspath(root)
    dst = os.path.abspath(os.path.join(base, *safe.split("/")))
    try:
        return dst if os.path.commonpath([base, dst]) == base else None
    except ValueError:
        return None


def _known_hosts_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "UTIFlasher", "known_hosts_uti.json")


def _check_host_key(hostname, key):
    """Доверие при первом подключении (TOFU): отпечаток запоминается, дальше должен совпадать."""
    import paramiko
    fp = hashlib.sha256(key.asbytes()).hexdigest()
    path = _known_hosts_path()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    saved = data.get(hostname)
    if saved is None:
        data[hostname] = fp
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        except OSError as e:
            raise paramiko.SSHException(f"не удалось сохранить отпечаток ключа сервера: {e}") from None
    elif saved != fp:
        raise paramiko.SSHException(f"ключ сервера изменился, возможна подмена ({hostname})")


def _host_policy(paramiko):
    class _TofuPolicy(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            _check_host_key(hostname, key)
    return _TofuPolicy()


class LocalStore:
    """Общая папка Windows / локальный путь."""

    def __init__(self, root):
        self.root = root

    def list(self):
        out = {}
        for r, _, fs in os.walk(self.root):
            for f in fs:
                if wanted(f):
                    p = os.path.join(r, f)
                    rel = os.path.relpath(p, self.root).replace("\\", "/")
                    st = os.stat(p)
                    out[rel] = (st.st_size, int(st.st_mtime))
        return out

    def get(self, rel, dst):
        shutil.copy2(os.path.join(self.root, *rel.split("/")), dst)

    def put(self, src, rel):
        p = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        shutil.copy2(src, p)

    def remove(self, rel):
        os.remove(os.path.join(self.root, *rel.split("/")))

    def close(self):
        pass


class SiteStore:
    """Сайт учёта: партии загружает администратор (страница «Лицензии модулей связи»),
    программа скачивает по ключу станции: GET api/station/comm-licenses и …/download?path=."""

    def __init__(self, t):
        from .site import Site
        self.site = Site(t, timeout=15)
        self._mtimes = {}

    def list(self):
        files = self.site._req("GET", "comm-licenses").get("files", [])
        out = {}
        for f in files:
            if wanted(f["path"]):
                out[f["path"]] = (int(f["size"]), int(f["mtime"]))
        return out

    def get(self, rel, dst):
        from urllib.parse import quote
        from .site import SiteError
        try:
            r = self.site.http.get(f"{self.site.url}/api/station/comm-licenses/download?path={quote(rel)}",
                                   headers={"X-Station-Key": self.site.key}, timeout=60)
        except Exception as e:                    # noqa: BLE001
            raise SiteError(f"нет связи с сайтом ({type(e).__name__})", offline=True) from e
        if r.status_code != 200:
            raise SiteError(f"сайт не отдал {rel}: HTTP {r.status_code}", status=r.status_code)
        with open(dst, "wb") as f:
            f.write(r.content)

    def put(self, src, rel):
        raise OSError("на сайт лицензии загружает администратор: страница «Лицензии модулей связи»")

    def remove(self, rel):
        raise OSError("удалять партии — на странице «Лицензии модулей связи»")

    def close(self):
        pass


class SftpStore:
    def __init__(self, host, port, user, password, root, timeout=8):
        import paramiko
        self.client = paramiko.SSHClient()
        self.client.set_missing_host_key_policy(_host_policy(paramiko))
        self.client.connect(host, port=int(port or 22), username=user, password=password, timeout=timeout,
                            banner_timeout=timeout, auth_timeout=timeout, allow_agent=False, look_for_keys=False)
        self.sftp = self.client.open_sftp()
        self.sftp.get_channel().settimeout(60)
        self.root = root.strip("/") or "manet_licenses"
        self._mkdirs(self.root)

    def _mkdirs(self, d):
        cur = ""
        for part in d.split("/"):
            cur = posixpath.join(cur, part) if cur else part
            try:
                self.sftp.stat(cur)
            except OSError:
                self.sftp.mkdir(cur)

    def list(self):
        out = {}

        def walk(d, rel):
            for a in self.sftp.listdir_attr(d):
                r = posixpath.join(rel, a.filename) if rel else a.filename
                if stat.S_ISDIR(a.st_mode or 0):
                    walk(posixpath.join(d, a.filename), r)
                elif wanted(a.filename):
                    out[r] = (a.st_size, int(a.st_mtime or 0))
        walk(self.root, "")
        return out

    def get(self, rel, dst):
        src = posixpath.join(self.root, rel)
        self.sftp.get(src, dst)
        st = self.sftp.stat(src)
        os.utime(dst, (st.st_mtime, st.st_mtime))

    def put(self, src, rel):
        p = posixpath.join(self.root, rel)
        self._mkdirs(posixpath.dirname(p))
        self.sftp.put(src, p)
        m = int(os.path.getmtime(src))
        self.sftp.utime(p, (m, m))

    def remove(self, rel):
        self.sftp.remove(posixpath.join(self.root, rel))

    def close(self):
        try:
            self.client.close()
        except Exception:                         # noqa: BLE001
            pass


def open_store(t):
    host = (t.lic_host or "").strip()
    if not host or host.lower() == "site":   # по умолчанию — сайт учёта (адрес и ключ станции из «Сайт учёта»)
        return SiteStore(t)
    if os.path.isabs(host) or host.startswith("\\\\"):
        return LocalStore(os.path.join(host, t.lic_dir) if t.lic_dir else host)
    return SftpStore(host, t.lic_port, t.lic_user, t.lic_password, t.lic_dir)


def _local_list(root):
    return LocalStore(root).list() if os.path.isdir(root) else {}


def download(t, cache, log=print):
    """Сервер → кэш: новые/изменённые скачать, удалённые на сервере — удалить. (скачано, удалено, всего)."""
    os.makedirs(cache, exist_ok=True)
    store = open_store(t)
    try:
        remote = store.list()
        local = _local_list(cache)
        got = 0
        for rel, (size, mtime) in remote.items():
            if local.get(rel) == (size, mtime):
                continue
            dst = _inside(cache, rel)
            if dst is None:                       # имя с сервера выводит за папку кэша — пропустить
                log(f"пропущено небезопасное имя на сервере: {rel!r}")
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".part"
            store.get(rel, tmp)
            os.replace(tmp, dst)
            os.utime(dst, (mtime, mtime))
            got += 1
        gone = 0
        for rel in set(local) - set(remote):
            os.remove(os.path.join(cache, *rel.split("/")))
            gone += 1
        for r, ds, fs in os.walk(cache, topdown=False):       # пустые папки
            if r != cache and not os.listdir(r):
                os.rmdir(r)
        return got, gone, len(remote)
    finally:
        store.close()


def upload(t, src, log=print, delete=False):
    """Локальная папка → сервер (только .dat/.xlsx). delete — удалить на сервере то, чего нет локально."""
    if not os.path.isdir(src):
        raise OSError(f"нет папки: {src}")
    store = open_store(t)
    try:
        remote = store.list()
        local = _local_list(src)
        put = 0
        for rel, sig in local.items():
            if remote.get(rel) == sig:
                continue
            store.put(os.path.join(src, *rel.split("/")), rel)
            put += 1
        gone = 0
        if delete:
            for rel in set(remote) - set(local):
                store.remove(rel)
                gone += 1
        return put, gone, len(local)
    finally:
        store.close()
