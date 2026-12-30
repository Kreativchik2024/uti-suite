"""Профиль прошивки камер с сайта учёта (Администрирование → «Профиль камер»): прошивка дневной камеры,
прошивка тепловизора, конфигурация дневной камеры и параметры (сеть, версия ПО, зум, тайм-ауты).

Как у модуля связи (manet/profile.py): профиль скачивается с сайта (GET /api/station/camera-profile,
файлы — /api/station/camera-profile/file/<вид>, проверка sha256), копия — в папке данных (profile/),
чтобы работать без связи. apply() накладывает профиль на настройки.
Параметры прошивки (settings.PROFILE_PARAMS) есть ТОЛЬКО здесь: в коде и в settings.json их нет, без профиля
прошивка не запускается. Файлы: с сайта или свои (переключатель «Файлы прошивки»); свои запоминаются
в s._profile_local и в settings.json сохраняются именно они.
"""

import hashlib
import json
import os
import re
import threading

from . import secrets
from .settings import PROFILE_PARAMS, data_dir

# вид файла на сайте = поле Settings; значение — этап (строка файла в окне)
FILES = {"day_fw": "upgrade", "thermal_fw": "thermal", "day_cfg": "config"}
PARAMS = PROFILE_PARAMS
KEEP = 2                     # сколько файлов каждого вида держать (текущий + предыдущий — вдруг идёт прошивка)

_LOCK = threading.Lock()


def profile_dir():
    return os.path.join(data_dir(), "profile")


def _json_path():
    return os.path.join(profile_dir(), "profile.json")


def _safe(name):
    """Имя с сайта — только базовое имя без опасных знаков."""
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(str(name or "")))
    return name.strip("._") or "file"


def file_path(kind, name):
    return os.path.join(profile_dir(), kind, _safe(name))


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cached():
    return _read_profile(_json_path())


def _read_profile(path):
    """Копия профиля: зашифрована DPAPI (под этого пользователя Windows). Старая открытая — читается
    и сразу перешифровывается. Не расшифровалась (другой ПК/пользователь) — None: профиль скачается заново."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
    except OSError:
        return None
    text, plain = secrets.unprotect(raw.strip())
    try:
        prof = json.loads(text) if text else None
    except ValueError:
        return None
    if plain and isinstance(prof, dict):
        try:
            _write_profile(path, prof)
        except OSError:
            pass
    return prof if isinstance(prof, dict) else None


def _write_profile(path, prof):
    """Записать копию профиля зашифрованной. Сбой шифрования — SecretError (открытым текстом не пишем)."""
    data = secrets.protect(json.dumps(prof, ensure_ascii=False))
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(data)
    os.replace(path + ".tmp", path)



def _prune(kind, keep_name):
    """Оставить KEEP последних файлов вида (занятый прошивкой файл не удалится — пропускаем)."""
    d = os.path.join(profile_dir(), kind)
    try:
        names = sorted((n for n in os.listdir(d) if not n.endswith(".part")),
                       key=lambda n: os.path.getmtime(os.path.join(d, n)), reverse=True)
    except OSError:
        return
    extra = [n for n in names if n != keep_name][KEEP - 1:]
    for n in extra:
        try:
            os.remove(os.path.join(d, n))
        except OSError:
            pass


def download(s, log=None):
    """Скачать профиль и новые рабочие файлы. Возвращает (профиль, [скачанные имена]).
    Ошибки связи — SiteError (тогда работаем по последней копии)."""
    from .site import Site, SiteError
    site = Site(s, timeout=15)
    prof = site._req("GET", "camera-profile")
    got = []
    with _LOCK:
        for kind, f in (prof.get("files") or {}).items():
            if kind not in FILES or not f or not f.get("name"):
                continue
            dst = file_path(kind, f["name"])
            if os.path.isfile(dst) and _sha256(dst) == f.get("sha256"):
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if log:
                log(f"Профиль камер: скачивается {os.path.basename(dst)}")
            part = dst + ".part"
            try:
                with site.http.get(f"{site.url}/api/station/camera-profile/file/{kind}", stream=True,
                                   headers={"X-Station-Key": site.key}, timeout=(15, 120)) as r:
                    if r.status_code != 200:
                        raise SiteError(f"сайт не отдал файл {f['name']}: HTTP {r.status_code}", status=r.status_code)
                    h = hashlib.sha256()
                    with open(part, "wb") as out:
                        for chunk in r.iter_content(1 << 20):
                            out.write(chunk)
                            h.update(chunk)
            except Exception as e:                       # noqa: BLE001 — сеть оборвалась / сайт не отдал
                try:
                    os.remove(part)
                except OSError:
                    pass
                if isinstance(e, SiteError):
                    raise
                raise SiteError(f"нет связи с сайтом ({type(e).__name__})", offline=True) from e
            if f.get("sha256") and h.hexdigest() != f["sha256"]:
                os.remove(part)
                raise SiteError(f"файл {f['name']} скачан с ошибкой (sha256 не совпадает)")
            os.replace(part, dst)
            got.append(os.path.basename(dst))
            _prune(kind, os.path.basename(dst))
        os.makedirs(profile_dir(), exist_ok=True)
        _write_profile(_json_path(), prof)
    return prof, got


def overrides(prof, files=True):
    """{поле Settings: значение с сайта} — только то, что есть (файл скачан, параметр сохранён на сайте)."""
    out = {}
    for k, v in ((prof or {}).get("params") or {}).items():
        if k in PARAMS and v is not None:
            out[k] = v
    for kind, f in (((prof or {}).get("files") or {}) if files else {}).items():
        if kind in FILES and f and f.get("name"):
            p = file_path(kind, f["name"])
            if os.path.isfile(p):
                out[kind] = p
    return out


def apply(s, prof=None):
    """Наложить профиль (переданный или последнюю копию) на настройки s. Параметры — всегда с сайта;
    файлы — с сайта, если не выбраны «свои». Возвращает профиль или None."""
    local = s.__dict__.setdefault("_profile_local", {})
    prof = prof or cached()
    over = overrides(prof, files=getattr(s, "profile_from_site", True))
    for k in list(local):                    # то, что сайт больше не задаёт, — обратно локальное
        if k not in over:
            setattr(s, k, local.pop(k))
    for k, v in over.items():
        if k not in local:
            local[k] = getattr(s, k)
        setattr(s, k, v)
    s.__dict__["_profile"] = prof if over else None
    return prof if over else None


def overridden(s, field):
    return field in s.__dict__.get("_profile_local", {})


def local_value(s, field):
    """Локальное значение поля (то, что выбрал оператор), даже если сейчас действует значение с сайта."""
    return s.__dict__.get("_profile_local", {}).get(field, getattr(s, field))


def set_local(s, field, value):
    """Записать выбор оператора: поле задано сайтом — запоминается локальное (действует сайт), иначе — как обычно."""
    local = s.__dict__.get("_profile_local", {})
    if field in local:
        local[field] = value
    else:
        setattr(s, field, value)


def describe(s):
    prof = s.__dict__.get("_profile")
    if not prof:
        return ""
    names = [os.path.basename(getattr(s, k)) for k in FILES if overridden(s, k)]
    n = sum(1 for k in PARAMS if overridden(s, k))
    upd = (prof.get("updated_at") or "")[:16].replace("T", " ")
    parts = []
    if names:
        parts.append("файлы: " + ", ".join(names))
    if n:
        parts.append(f"параметров: {n}")
    return "Профиль камер с сайта — " + "; ".join(parts) + (f" (изменён {upd})" if upd else "")
