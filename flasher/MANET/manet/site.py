"""Сайт учёта (Laravel, /api/station/*): запись прошитых модулей связи во вкладку «Модуль связи».

  POST comm-module-flash  {serial_number (S/N целиком), ip_address (последнее число), workers:[{employee, pin}]}
  GET  employees / POST verify {sheet: comm_module} — вход оператора (ФИО + ПИН, как на сайте)

Нет связи с сайтом (или на сервере ещё старая версия без comm-module-flash) — запись ложится в очередь
(site_queue.jsonl в папке данных) и отправляется позже. ПИН в очередь НЕ пишется: он хранится только в памяти,
пока оператор вошёл; записи другого оператора ждут, пока он снова войдёт. Отказ сайта по данным/ПИН —
в site_failed.jsonl, чтобы запись не застряла навсегда. Сделано по образцу camera/flasher/site.py.
"""

import json
import os
import ssl
import sys
import threading
import uuid
from datetime import date, datetime
from urllib.parse import quote

import requests

from .line import app_dir, data_dir

SHEET = "comm_module"
MAX_WORKERS = 3


class SiteError(RuntimeError):
    """offline=True — нет связи / сервер недоступен (запись можно повторить позже);
    False — сайт ответил отказом (неверный ПИН, ошибка в данных, неверный ключ)."""

    def __init__(self, message, offline=False, status=None):
        super().__init__(message)
        self.offline = offline
        self.status = status


# ---------------- сертификат сайта ----------------

_SSL_CTX = None


def bundled_ca_files():
    """Корневой сертификат сайта (UTI Root CA) из assets/certs (в сборке — в _internal)."""
    d = os.path.join(getattr(sys, "_MEIPASS", app_dir()), "assets", "certs")
    try:
        return [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.lower().endswith(".pem")]
    except OSError:
        return []


def ssl_context():
    """Доверие ТОЛЬКО к встроенному корню сайта «UTI Root CA» (закрепление, как в camera/flasher/site.py).
    Хранилище Windows и certifi не используются: иначе посторонний корень, установленный в систему,
    мог бы подписать поддельный сертификат сайта и получить ключ станции и ПИН. Без корня — ошибка."""
    global _SSL_CTX
    if _SSL_CTX is not None:
        return _SSL_CTX
    files = bundled_ca_files()
    if not files:
        raise ssl.SSLError("не найден встроенный корневой сертификат сайта (assets/certs)")
    ctx = ssl.create_default_context(cafile=files[0])
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.check_hostname = True
    _SSL_CTX = ctx
    return ctx


class _TrustAdapter(requests.adapters.HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        try:
            kwargs["ssl_context"] = ssl_context()
        except ssl.SSLError:
            # нет встроенного корня: пустое доверие — https не пройдёт проверку (SiteError «сертификат не признан»),
            # но окно не падает при создании Site и к системным корням не откатывается
            empty = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            empty.verify_mode = ssl.CERT_REQUIRED
            kwargs["ssl_context"] = empty
        return super().init_poolmanager(*args, **kwargs)


# ---------------- запросы ----------------

def client_version():
    """Версия «УТИ Флешер» для заголовка X-Client-Version. Запуск не из УТИ Флешера — пусто (сайт откажет)."""
    try:
        from uti import __version__
    except ImportError:
        return ""
    return __version__


class Site:
    def __init__(self, t, timeout=8):
        self.url = (getattr(t, "site_url", "") or "").strip().rstrip("/")
        self.key = (getattr(t, "site_key", "") or "").strip()
        self.timeout = timeout
        self.http = requests.Session()
        self.http.trust_env = False                     # VPN/прокси не должны перехватывать запросы к сайту
        self.http.headers["X-Client-Version"] = client_version()   # старые копии сайт не обслуживает
        self.http.mount("https://", _TrustAdapter())

    def _req(self, method, path, payload=None):
        if not self.url:
            raise SiteError("адрес сайта не указан (блок «Сайт учёта»)")
        try:
            r = self.http.request(method, f"{self.url}/api/station/{path}", json=payload, timeout=self.timeout,
                                  headers={"X-Station-Key": self.key, "Accept": "application/json"})
        except requests.exceptions.SSLError as e:
            raise SiteError("сертификат сайта не признан — проверьте адрес", offline=True) from e
        except requests.RequestException as e:
            raise SiteError(f"нет связи с сайтом ({type(e).__name__})", offline=True) from e
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code == 404 and "could not be found" in str(data.get("message", "")):
            # на сервере ещё нет записи модулей связи — держим в очереди, пока сайт не обновят
            raise SiteError("на сервере нет записи модулей связи — нужно выложить новую версию сайта",
                            offline=True, status=404)
        throttled = r.status_code == 429 and "ПИН" not in str(data.get("error", ""))
        if r.status_code >= 500 or throttled:
            raise SiteError(f"сайт недоступен (HTTP {r.status_code})", offline=True, status=r.status_code)
        if r.status_code >= 400 or not data.get("ok"):
            msg = data.get("error") or data.get("message") or f"HTTP {r.status_code}"
            errs = data.get("errors") or {}
            if errs:
                msg = "; ".join(m for v in errs.values() for m in v)
            raise SiteError(msg, status=r.status_code)
        return data

    def ping(self):
        return self._req("GET", "ping")

    def employees(self, sheets=(SHEET,)):
        """ФИО с ПИН и доступом к участку «Модуля связи» (сайт старше 05.12.2026 отдаёт всех с ПИН)."""
        query = ("?sheets=" + ",".join(sheets)) if sheets else ""
        return self._req("GET", "employees" + query).get("employees", [])

    def verify(self, employee, pin):
        """Вход оператора. Старый сайт (без вкладки comm_module в API станций) отвечает 422 «значение для
        sheet некорректно» — ПИН он тогда вообще не проверял (2026-11-20 «верный ПИН не принимает»).
        В этом случае ПИН проверяется через вкладку камер: ПИН у сотрудника один. Нет доступа к участку
        камер — вход всё равно пускаем: при отправке записи (после обновления сайта) ПИН проверится снова."""
        try:
            return self._req("POST", "verify", {"employee": employee, "pin": pin, "sheet": SHEET})
        except SiteError as e:
            if not (e.status == 422 and "sheet" in str(e)):
                raise
        try:
            res = self._req("POST", "verify", {"employee": employee, "pin": pin, "sheet": "night_camera_assembly"})
        except SiteError as e:
            if e.status == 403 and "участк" in str(e):        # ПИН верный, просто нет участка камер
                return {"ok": True, "employee": employee, "old_site": True}
            raise
        return dict(res, old_site=True)

    def seen(self, serial):
        """Прошлые записи модуля: {"count", "record_date", "workers", "health", "status_text"}.
        Сайт без этого адреса (до выкладки) — {} без ошибки."""
        try:
            return self._req("GET", f"seen?sheet={SHEET}&serial={quote(str(serial), safe='')}")
        except SiteError as e:
            if e.status == 404:
                return {}
            raise

    def fault_codes(self):
        """Справочник кодов неисправностей вкладки: [{code, description, hint, group}]."""
        return self._req("GET", f"fault-codes?sheet={SHEET}").get("codes", [])

    def send(self, item, pins):
        payload = {k: v for k, v in item.items() if k not in ("queued_at", "workers", "node")}
        payload["workers"] = [{"employee": n, "pin": pins[n]} for n in item["workers"]]
        return self._req("POST", "comm-module-flash", payload)


def fault_codes_cached(t):
    """Коды с сайта; нет связи — последний сохранённый список. Без исключений: брак можно описать и словами."""
    path = os.path.join(data_dir(), "fault_codes.json")
    try:
        codes = Site(t, timeout=4).fault_codes()
    except SiteError:
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return []
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(codes, f, ensure_ascii=False)
    except OSError:
        pass
    return codes


def camera_flasher_settings():
    """settings.json Camera Flasher на этом компьютере (или {})."""
    for p in (os.path.join(os.environ.get("LOCALAPPDATA", ""), "CameraFlasher", "settings.json"),
              os.path.join(os.path.expanduser("~"), "Documents", "CameraFlasher", "settings.json")):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            continue
    return {}


def camera_flasher_site():
    """Адрес сайта и ключ станции из настроек Camera Flasher на этом компьютере (тот же сайт, тот же ключ)."""
    for p in (os.path.join(os.environ.get("LOCALAPPDATA", ""), "CameraFlasher", "settings.json"),
              os.path.join(os.path.expanduser("~"), "Documents", "CameraFlasher", "settings.json")):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if d.get("site_url"):                 # ключ у Camera Flasher зашифрован DPAPI ("dpapi:...")
                from .secrets import unprotect
                return d.get("site_url", ""), unprotect(d.get("site_key", ""))[0]
        except (OSError, ValueError):
            continue
    return "", ""


# ---------------- очередь ----------------

_LOCK = threading.Lock()


def queue_path():
    return os.path.join(data_dir(), "site_queue.jsonl")


def failed_path():
    return os.path.join(data_dir(), "site_failed.jsonl")


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]
    except (OSError, ValueError):
        return []


def _write(path, items):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def pending():
    with _LOCK:
        return _read(queue_path())


def make_item(workers, serial, ip, node=None, notes=None, fault_code=None):
    """Запись для сайта. IP — только последнее число. uid — защита от дубля."""
    workers = [workers] if isinstance(workers, str) else list(workers)[:MAX_WORKERS]
    item = {"uid": uuid.uuid4().hex, "workers": workers, "serial_number": serial,
            "ip_address": str(ip).rsplit(".", 1)[-1] if ip else None,
            "record_date": date.today().isoformat(), "queued_at": datetime.now().isoformat(timespec="seconds"),
            "node": node, "notes": notes, "fault_code": fault_code}
    return {k: v for k, v in item.items() if v not in (None, "")}


def enqueue(item):
    with _LOCK:
        items = _read(queue_path())
        items.append(item)
        _write(queue_path(), items)


def flush(t, pins, log=print):
    """Отправить очередь. pins — {ФИО: ПИН} вошедших. Возвращает (отправлено, осталось, причина_ожидания)."""
    with _LOCK:
        items = _read(queue_path())
        if not items:
            return 0, 0, ""
        site = Site(t)
        keep, sent, bad = [], 0, []
        offline_reason, waiting = "", set()
        for it in items:
            missing = [n for n in it["workers"] if not pins.get(n)]
            if missing:
                waiting.update(missing)
                keep.append(it)
                continue
            if offline_reason:
                keep.append(it)
                continue
            try:
                res = site.send(it, pins)
                sent += 1
                log(f"Сайт: модуль {it['serial_number'][:8]}… (node{it.get('node', '?')}) записан "
                    f"(#{res.get('id')}){' — запись уже была, обновлена' if res.get('duplicate') else ''}", "ok")
            except SiteError as e:
                if e.offline:
                    offline_reason = str(e)
                    keep.append(it)
                else:
                    bad.append(dict(it, error=str(e), failed_at=datetime.now().isoformat(timespec="seconds")))
                    log(f"Сайт отказал в записи модуля {it['serial_number'][:8]}…: {e} (сохранено в {failed_path()})",
                        "error")
        _write(queue_path(), keep)
        if bad:
            _write(failed_path(), _read(failed_path()) + bad)
        why = offline_reason or (f"ждут входа: {', '.join(sorted(waiting))}" if waiting else "")
        return sent, len(keep), why
