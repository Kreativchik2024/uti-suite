"""Онлайн-лицензия флешеров: активация ключа на сервере, токен с подписью Ed25519, проверка раз в сутки,
работа без связи не дольше 31 дня. Здесь же — проверка подписи манифеста обновления (uti/updater.py).

Сервер: UTI_SERVER или https://station.example.invalid TLS только со встроенным корнем (configure(ca_file=...)),
без certifi и без хранилища Windows. Ключ станции — настройка station_key в online.json (папка данных).

Токен: base64url(JSON) + "." + base64url(подпись Ed25519). В JSON: machine (код компьютера),
until (дата YYYY-MM-DD), modules (список разделов).
"""

import base64
import json
import logging
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .core import LicenseError, machine_code, state_dir
from .pubkey import TOKEN_PUBLIC_HEX
from . import local

log = logging.getLogger("utilic.online")

# Адреса сервера по порядку (основной и запасной: второй — в другой подсети, для проводных ПК)
SERVERS = ["https://station.example.invalid"]
TIMEOUT = 8                          # сек, обычные запросы
DOWNLOAD_TIMEOUT = 300               # сек, скачивание пакета обновления
GRACE_DAYS = 31                      # без связи с сервером дольше — блокировка
GRACE = GRACE_DAYS * 86400
CHECK_EVERY = 86400                  # проверка токена на сервере раз в сутки
_LICENSE_FILE = "license.online"
_CONFIG_FILE = "online.json"

_ca_file = None
_client_version = "unknown"


class ServerUnavailable(LicenseError):
    """Нет связи с сервером (нет соединения, таймаут, ошибка 5xx)."""


def configure(ca_file=None, client_version=None):
    """Путь к корневому сертификату сервера (встроенный UTI Root CA) и версия программы для сервера."""
    global _ca_file, _client_version
    if ca_file is not None:
        _ca_file = ca_file
    if client_version is not None:
        _client_version = str(client_version)


# ---------------- время и base64 ----------------

def _now(now=None):
    return int(time.time() if now is None else now)


def _utc_today(now):
    return datetime.fromtimestamp(now, timezone.utc).date()


def _server_ts(v):
    """server_time из ответа сервера (ISO 8601 или unix-время) → unix-время, UTC. Не разобрано — None."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return int(v)
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _b64d(s):
    try:
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except (ValueError, TypeError):
        raise LicenseError("токен лицензии повреждён") from None


# ---------------- токен и манифест ----------------

def verify_token(token, public_hex=None):
    """Подпись токена, код компьютера и разбор. Возвращает (until: date, modules: list). Иначе LicenseError."""
    if not isinstance(token, str) or "." not in token:
        raise LicenseError("токен лицензии повреждён — подключитесь к сети")
    body, sig = token.split(".", 1)
    payload, signature = _b64d(body), _b64d(sig)
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_hex or TOKEN_PUBLIC_HEX)).verify(signature, payload)
    except (InvalidSignature, ValueError):
        raise LicenseError("токен лицензии не подлинный") from None
    try:
        claims = json.loads(payload.decode("utf-8"))
        until = date.fromisoformat(str(claims["until"])[:10])
        machine = str(claims["machine"])
        modules = [str(m) for m in claims.get("modules", [])]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise LicenseError("токен лицензии повреждён — подключитесь к сети") from None
    if machine != machine_code():
        raise LicenseError(f"лицензия выдана для другого компьютера ({machine}), а этот — {machine_code()}")
    return until, modules


def verify_manifest(manifest, public_hex):
    """Подпись манифеста обновления: Ed25519 над UTF-8 JSON без поля signature (ключи отсортированы)."""
    if not public_hex:
        raise ValueError("ключ подписи релизов не задан")
    sig_hex = manifest.get("signature") if isinstance(manifest, dict) else None
    if not isinstance(sig_hex, str):
        return False
    body = {k: v for k, v in manifest.items() if k != "signature"}
    payload = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_hex)).verify(bytes.fromhex(sig_hex), payload)
    except (InvalidSignature, ValueError):
        return False
    return True


# ---------------- хранение ----------------

def _path(name):
    return os.path.join(state_dir(), name)


def _load():
    try:
        with open(_path(_LICENSE_FILE), encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            return {}
        if "token" in d:
            d["token"] = local.reveal(d["token"])
        return d
    except (OSError, ValueError):
        return {}


def _save(d):
    data = d.copy()
    if data.get("token"):
        data["token"] = local.protect(data["token"])
    local.write(_path(_LICENSE_FILE), json.dumps(data))


def saved_token():
    """Сохранённый токен лицензии ('' — нет): подтверждает компьютер в других запросах к серверу (счётчики)."""
    return str(_load().get("token") or "")


def client_version():
    return _client_version


def _drop():
    """Сбросить токен: без него работа запрещена до новой активации."""
    try:
        _save({})
    except OSError:
        pass


def station_key():
    """Ключ станции (заголовок X-Station-Key). Пусто по умолчанию: station_key в online.json."""
    try:
        with open(_path(_CONFIG_FILE), encoding="utf-8") as f:
            return local.reveal(json.load(f).get("station_key", "")).strip()
    except (OSError, ValueError, AttributeError):
        return ""


# ---------------- сеть ----------------

def _ssl_context():
    if not _ca_file or not os.path.isfile(_ca_file):
        raise LicenseError("не найден сертификат сервера (UTI Root CA) — связь с сервером невозможна")
    return ssl.create_default_context(cafile=_ca_file)      # только этот корень, без хранилища Windows


def servers():
    """Адреса сервера по порядку: UTI_SERVER (если задан), иначе список из online.json «servers», иначе встроенные."""
    if os.environ.get("UTI_SERVER"):
        return [os.environ["UTI_SERVER"]]
    try:
        with open(_path(_CONFIG_FILE), encoding="utf-8") as f:
            extra = json.load(f).get("servers")
        if isinstance(extra, list) and extra:
            return [str(s) for s in extra]
    except (OSError, ValueError, AttributeError):
        pass
    return list(SERVERS)


def _diag(text):
    """Причина сетевой ошибки — в online.log рядом с лицензией (для диагностики, без секретов)."""
    try:
        with open(_path("online.log"), "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {text}\n")
    except OSError:
        pass


class _StationRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Обновления могут перемещаться внутри сервера, данные станции не пересылаем.
        target = urllib.parse.urlsplit(newurl)
        if req.data is not None or target.scheme != "https" or target.netloc != req.host:
            raise LicenseError("Недопустимое перенаправление сервера станции")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _once(base, method, path, payload, timeout, dest):
    try:
        server = urllib.parse.urlsplit(base)
        if (server.scheme != "https" or not server.hostname or server.port == 0
                or server.username is not None or "?" in base or "#" in base or "\\" in base
                or any(c.isspace() or ord(c) < 32 for c in base)):
            raise ValueError
    except ValueError:
        raise LicenseError("Для станции требуется корректный HTTPS-адрес сервера") from None
    headers = {"Accept": "application/json"}      # ключ станции не нужен: защита — подпись лицензии и обновления
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method=method, headers=headers)
    try:
        opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=_ssl_context()), _StationRedirect()
        )
        with opener.open(req, timeout=timeout) as r:
            if dest:
                with open(dest, "wb") as f:
                    for chunk in iter(lambda: r.read(65536), b""):
                        f.write(chunk)
                return r.status, None
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()          # сервер ответил — это уже не «нет связи»
    except urllib.error.URLError as e:
        _diag(f"URLError: {type(e.reason).__name__}")
        if isinstance(e.reason, ssl.SSLError):
            raise LicenseError("сертификат сервера не признан — установите UTI Root CA") from None
        raise ServerUnavailable("нет связи с сервером") from None
    except ssl.SSLError as e:
        _diag(f"SSLError: {e.errno}")
        raise LicenseError("сертификат сервера не признан — установите UTI Root CA") from None
    except OSError as e:
        _diag(f"OSError: {e.errno}")
        raise ServerUnavailable("нет связи с сервером") from None


def request(method, path, payload=None, timeout=TIMEOUT, dest=None):
    """HTTP к серверу станции по списку адресов: первый ответивший. Сервер ответил кодом ошибки — код возвращается.
    Ни один адрес не ответил → ServerUnavailable."""
    last = None
    for base in servers():
        try:
            return _once(base, method, path, payload, timeout, dest)
        except ServerUnavailable as e:
            last = e
            continue
    raise last or ServerUnavailable("нет связи с сервером")


def call(method, path, payload=None):
    """JSON-запрос: (статус, dict). Тело не JSON — пустой dict."""
    status, raw = request(method, path, payload)
    try:
        body = json.loads(raw.decode("utf-8")) if raw else {}
    except (ValueError, UnicodeDecodeError):
        body = {}
    return status, body if isinstance(body, dict) else {}


def _error_text(body, default):
    return str(body.get("error") or default)


def _store(body, now):
    """Токен из ответа сервера: проверить подпись и компьютер, сохранить. Возвращает (until, modules)."""
    token = body.get("token")
    if not isinstance(token, str) or not token:
        raise LicenseError("сервер не вернул токен лицензии")
    until, modules = verify_token(token)
    ts = _server_ts(body.get("server_time")) or _now(now)
    _save({"token": token, "last_ok": ts, "checked": _now(now)})
    return until, modules


# ---------------- публичные функции ----------------

def activate(key, now=None):
    """Активация ключа на сервере; токен сохраняется. Возвращает (until, modules)."""
    try:
        status, body = call("POST", "/api/station/license/activate",
                            {"key": key.strip(), "machine_code": machine_code(), "client_version": _client_version})
    except ServerUnavailable:
        raise ServerUnavailable("нужна связь с сервером для активации") from None
    if status == 200:
        return _store(body, now)
    if status == 403 and "отозван" in str(body.get("error", "")):
        _drop()
    if 400 <= status < 500:
        raise LicenseError(_error_text(body, f"сервер отказал в активации ({status})"))
    raise ServerUnavailable(f"сервер временно недоступен ({status})")


def _remote_check(token, now):
    status, body = call("POST", "/api/station/license/check",
                        {"token": token, "machine_code": machine_code(), "client_version": _client_version})
    if status == 200:
        return _store(body, now)
    if status == 403:
        _drop()                                  # отозван или отказ сервера — блокировка сразу
        raise LicenseError(_error_text(body, "сервер отказал в лицензии — активируйте ключ заново"))
    if 400 <= status < 500:
        raise LicenseError(_error_text(body, f"проверка лицензии отклонена сервером ({status})"))
    raise ServerUnavailable(f"сервер временно недоступен ({status})")


def reactivate_saved_key(now=None):
    """Токена нет (сброшен сервером, например старой версии отказали), а ключ сохранён — активировать его снова.
    Так новая версия после обязательного обновления работает без повторного ввода ключа. True — активирован."""
    if _load().get("token"):
        return False
    from .core import _find_key
    key = _find_key()
    if not key:
        return False
    try:
        activate(key, now)
    except ServerUnavailable as e:
        log.warning("повторная активация отложена: %s", type(e).__name__)
        return False
    return True


def refresh_if_due(now=None, force=False):
    """Проверка сохранённого токена на сервере: раз в сутки или при force (старт программы).
    Нет связи — молча False: право работы решает status() по правилам 31 дня. Отказ сервера — LicenseError."""
    now = _now(now)
    st = _load()
    if not st.get("token"):
        return False
    if not force and now - int(st.get("checked") or 0) < CHECK_EVERY:
        return False
    try:
        _remote_check(st["token"], now)
    except ServerUnavailable as e:
        log.warning("проверка лицензии отложена: %s", type(e).__name__)
        return False
    return True


def status(now=None):
    """Право работы без сети: токен подлинный, компьютер тот же, срок не истёк, связь была не дольше 31 дня.
    Возвращает (until: date, modules: list). Иначе LicenseError."""
    now = _now(now)
    st = _load()
    if not st.get("token"):
        raise LicenseError("лицензия не активирована (нужна связь с сервером)")
    until, modules = verify_token(st["token"])
    last_ok = int(st.get("last_ok") or 0)
    if last_ok <= 0 or now - last_ok > GRACE:
        raise LicenseError(f"нет связи с сервером больше {GRACE_DAYS} дней — подключитесь к сети")
    if until < _utc_today(now):
        raise LicenseError(f"срок лицензии истёк {until:%d.%m.%Y} — подключитесь к сети")
    return until, modules
