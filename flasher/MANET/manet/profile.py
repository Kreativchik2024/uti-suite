"""Профиль прошивки с сайта учёта («Профиль модулей связи»): значения инструкции + рабочий .msconf.

Скачивается перед каждым запуском потока и вместе с лицензиями; копия — в папке данных (profile/), чтобы
работать без связи. apply() накладывает профиль на Target и настройки окна. Параметры прошивки есть ТОЛЬКО
здесь: в коде и в manet_settings.json их нет (steps.PROFILE_TARGET_KEYS).
"""

import hashlib
import json
import os

from . import secrets
from .steps import PROFILE_GUI_KEYS, Target

GUI_KEYS = set(PROFILE_GUI_KEYS)          # параметры профиля, которые идут в настройки окна, а не в Target


def profile_dir(t):
    return os.path.join(os.path.dirname(t.lic_cache) if t.lic_cache else ".", "profile")


def _json_path(t):
    return os.path.join(profile_dir(t), "profile.json")


def cached(t):
    return _read_profile(_json_path(t))


def _msconf_plain(path):
    """Содержимое копии .msconf (байты как на сайте) — для сверки sha256."""
    with open(path, encoding="utf-8-sig") as f:
        raw = f.read()
    if raw.startswith(secrets.PREFIX):
        text, _ = secrets.unprotect(raw.strip())
        if not text:
            raise ValueError("не расшифровывается")
        return text.encode("utf-8")
    with open(path, "rb") as f:
        return f.read()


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



def download(t):
    """Скачать профиль с сайта. Возвращает (профиль, скачан_ли_новый_msconf)."""
    from .site import Site, SiteError
    site = Site(t, timeout=15)
    prof = site._req("GET", "comm-profile")
    os.makedirs(profile_dir(t), exist_ok=True)
    new_ms = False
    ms = prof.get("msconf")
    if ms:
        dst = os.path.join(profile_dir(t), ms["name"])
        have = None
        if os.path.isfile(dst):
            try:
                have = hashlib.sha256(_msconf_plain(dst)).hexdigest()
            except (OSError, ValueError):
                have = None
        if have != ms.get("sha256"):
            try:
                r = site.http.get(f"{site.url}/api/station/comm-profile/msconf", headers={"X-Station-Key": site.key},
                                  timeout=30)
            except Exception as e:                # noqa: BLE001
                raise SiteError(f"нет связи с сайтом ({type(e).__name__})", offline=True) from e
            if r.status_code != 200:
                raise SiteError(f"сайт не отдал .msconf: HTTP {r.status_code}", status=r.status_code)
            if ms.get("sha256") and hashlib.sha256(r.content).hexdigest() != ms["sha256"]:
                raise SiteError(".msconf скачан с ошибкой (sha256 не совпадает)")
            # на диске — только зашифрованным (DPAPI); расшифровка — в памяти при импорте (steps.load_msconf)
            enc = secrets.protect(r.content.decode("utf-8"))      # BOM (если есть) сохраняется — sha256 тот же
            with open(dst + ".part", "w", encoding="utf-8") as f:
                f.write(enc)
            os.replace(dst + ".part", dst)
            new_ms = True
    _write_profile(_json_path(t), prof)
    return prof, new_ms


def apply(t, gui, prof=None):
    """Наложить профиль (с сайта или последнюю копию) на Target и gui. Возвращает профиль или None."""
    prof = prof or cached(t)
    if not prof:
        return None
    fields = set(Target.__dataclass_fields__)
    for k, v in (prof.get("params") or {}).items():
        if k in GUI_KEYS:
            gui[k] = v
        elif k in fields and v is not None:
            setattr(t, k, v)
    ms = prof.get("msconf")
    if ms:
        p = os.path.join(profile_dir(t), ms["name"])
        if os.path.isfile(p):
            t.msconf = p
    return prof


def describe(prof):
    if not prof:
        return "профиль с сайта ещё не скачан"
    ms = (prof.get("msconf") or {}).get("name") or "нет рабочего .msconf"
    upd = (prof.get("updated_at") or "")[:16].replace("T", " ")
    return f"профиль с сайта: {ms}" + (f", параметры от {upd}" if upd else "")
