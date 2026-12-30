"""
Сайт учёта (Laravel, /api/station/*): запись прошитых камер и кронштейнов с камерой.

  флешер      → POST camera-flash    → вкладка «Ночная камера в сборе с дневной»
  считыватель → POST camera-bracket  → вкладка «Кронштейн с камерой»
  GET camera/<номер>                 → цепочка: кто прошил, кто собрал кронштейн

Доступ — ключ станции (заголовок X-Station-Key), исполнитель — ФИО + ПИН, как на сайте.

Нет связи с сайтом — запись ложится в очередь (site_queue.jsonl в папке данных) и
отправляется позже. ПИН в очередь НЕ пишется: он хранится только в памяти, пока оператор
вошёл в программу; записи другого оператора ждут, пока он снова войдёт.
"""

import json
import os
import threading
import uuid
from datetime import date, datetime

import requests

from .settings import data_dir

FLASH_SHEET = "night_camera_assembly"
BRACKET_SHEET = "camera_bracket"
STATUS_OPTIONS = {
    "camera_status": ["Работает", "Не работает"],
    "night_camera_status": ["Работает", "Не работает"],
    "speed_sensor_status": ["Работает", "Не работает", "Требует замены"],
    "suspension_status": ["Работает", "Не работает"],
}


class SiteError(RuntimeError):
    """offline=True — нет связи / сервер недоступен (запись можно повторить позже);
    False — сайт ответил отказом (неверный ПИН, ошибка в данных, неверный ключ)."""

    def __init__(self, message, offline=False, status=None):
        super().__init__(message)
        self.offline = offline
        self.status = status


_SSL_CTX = None


def windows_ssl_context():
    """Доверие ТОЛЬКО к встроенному корню сайта «UTI Root CA» (закрепление). Системные хранилища Windows
    и общий список certifi не используются: иначе любой установленный в систему посторонний корень мог бы
    подписать поддельный сертификат для адреса сайта. Без встроенного корня https не работает (ошибка)."""
    global _SSL_CTX
    if _SSL_CTX is not None:
        return _SSL_CTX
    import ssl
    files = bundled_ca_files()
    if not files:
        raise ssl.SSLError("не найден встроенный корневой сертификат сайта (assets/certs)")
    ctx = ssl.create_default_context(cafile=files[0])   # закреплён на корень сайта, больше ничего
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.check_hostname = True
    _SSL_CTX = ctx
    return ctx


def bundled_ca_files():
    """Сертификаты .pem из assets/certs (в сборке — в папке _internal)."""
    import sys
    from .settings import app_dir
    d = os.path.join(getattr(sys, "_MEIPASS", app_dir()), "assets", "certs")
    try:
        return [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.lower().endswith(".pem")]
    except OSError:
        return []


class _WinTrustAdapter(requests.adapters.HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        kwargs["ssl_context"] = windows_ssl_context()
        return super().init_poolmanager(*args, **kwargs)


def client_version():
    """Версия «УТИ Флешер» для заголовка X-Client-Version. Запуск не из УТИ Флешера — пусто (сайт откажет)."""
    try:
        from uti import __version__
    except ImportError:
        return ""
    return __version__


class Site:
    def __init__(self, s, timeout=8):
        self.url = (getattr(s, "site_url", "") or "").strip().rstrip("/")
        self.key = (getattr(s, "site_key", "") or "").strip()
        self.timeout = timeout
        self.http = requests.Session()
        self.http.mount("https://", _WinTrustAdapter())
        self.http.headers["X-Client-Version"] = client_version()   # старые копии сайт не обслуживает

    def _req(self, method, path, payload=None):
        if not self.url:
            raise SiteError("Адрес сайта не указан (Настройки → Сайт учёта)")
        try:
            r = self.http.request(method, f"{self.url}/api/station/{path}", json=payload, timeout=self.timeout,
                                  headers={"X-Station-Key": self.key, "Accept": "application/json"})
        except requests.exceptions.SSLError as e:
            raise SiteError("сертификат сайта не признан: установите в Windows корневой сертификат сайта "
                            "(UTI Root CA) или проверьте адрес", offline=True) from e
        except requests.RequestException as e:
            raise SiteError(f"нет связи с сайтом ({type(e).__name__})", offline=True) from e
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code == 404 and "could not be found" in str(data.get("message", "")):
            raise SiteError("на сервере нет API станций — выложите новую версию сайта (и php artisan migrate)",
                            status=404)
        throttled = r.status_code == 429 and "ПИН" not in str(data.get("error", ""))   # не блокировка ПИН
        if r.status_code >= 500 or throttled:
            raise SiteError(f"сайт недоступен (HTTP {r.status_code})", offline=True, status=r.status_code)
        if r.status_code >= 400 or not data.get("ok"):
            msg = data.get("error") or data.get("message") or f"HTTP {r.status_code}"
            errs = data.get("errors") or {}
            if errs:
                msg = "; ".join(m for v in errs.values() for m in v)
            raise SiteError(msg, status=r.status_code)
        return data

    # --- запросы ---
    def ping(self):
        return self._req("GET", "ping")

    def employees(self, sheets=(FLASH_SHEET, BRACKET_SHEET)):
        """ФИО с ПИН и доступом к участкам вкладок sheets — сайт не отдаёт станции всех сотрудников.
        Сайт старше 05.12.2026 параметр не знает и отдаёт всех с ПИН."""
        query = ("?sheets=" + ",".join(sheets)) if sheets else ""
        return self._req("GET", "employees" + query).get("employees", [])

    def verify(self, employee, pin, sheet):
        return self._req("POST", "verify", {"employee": employee, "pin": pin, "sheet": sheet})

    def camera(self, serial):
        return self._req("GET", f"camera/{serial}").get("chain", [])

    def fault_codes(self, sheet):
        """Справочник кодов неисправностей вкладки: [{code, description, hint, group}]."""
        return self._req("GET", f"fault-codes?sheet={sheet}").get("codes", [])

    def send(self, item, pins):
        """item — запись очереди (kind flash/bracket), pins — {ФИО: ПИН} всех её исполнителей.
        Возвращает ответ сайта (id, url, duplicate)."""
        payload = {k: v for k, v in item.items() if k not in ("kind", "queued_at", "employee", "workers")}
        payload["workers"] = [{"employee": n, "pin": pins[n]} for n in item_workers(item)]
        return self._req("POST", "camera-flash" if item["kind"] == "flash" else "camera-bracket", payload)


def fault_codes_cached(s, sheet):
    """Коды с сайта; нет связи — последний сохранённый список (fault_codes_<вкладка>.json).
    Возвращает (коды, ошибка или None)."""
    path = os.path.join(data_dir(), f"fault_codes_{sheet}.json")
    try:
        codes = Site(s, timeout=5).fault_codes(sheet)
        try:
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(codes, f, ensure_ascii=False)
            os.replace(path + ".tmp", path)
        except OSError:
            pass
        return codes, None
    except SiteError as e:
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f), str(e)
        except (OSError, ValueError):
            return [], str(e)


# ============================== очередь ==============================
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


def failed():
    with _LOCK:
        return _read(failed_path())


MAX_WORKERS = 3


def item_workers(item):
    """Исполнители записи очереди (в старых записях — одно поле employee)."""
    return list(item.get("workers") or [item["employee"]])


def make_item(kind, workers, **fields):
    """Новая запись: workers — ФИО исполнителей (до 3, первый — основной; строка — один);
    uid — чтобы повтор после обрыва связи не создал на сайте дубль."""
    workers = [workers] if isinstance(workers, str) else list(workers)[:MAX_WORKERS]
    item = {"kind": kind, "uid": uuid.uuid4().hex, "employee": workers[0], "workers": workers,
            "record_date": date.today().isoformat(), "queued_at": datetime.now().isoformat(timespec="seconds")}
    item.update({k: v for k, v in fields.items() if v not in (None, "")})
    return item


def enqueue(item):
    with _LOCK:
        items = _read(queue_path())
        items.append(item)
        _write(queue_path(), items)


def flush(s, pins, log=print, report=None):
    """Отправить очередь. pins — {ФИО: ПИН} вошедших операторов. Возвращает (отправлено, осталось).
    report (dict) — почему остались: offline — нет связи с сайтом, waiting — кто из исполнителей
    оставшихся записей не вошёл в программу (без его ПИН запись не отправить).
    Отказ сайта (неверные данные/ПИН) — запись уходит в site_failed.jsonl, чтобы не застрять навсегда."""
    report = {} if report is None else report
    report.update(offline=False, waiting=[])
    with _LOCK:
        items = _read(queue_path())
        if not items:
            return 0, 0
        site = Site(s)
        keep, sent, failed = [], 0, []
        offline = False
        waiting = set()
        for it in items:
            missing = [n for n in item_workers(it) if not pins.get(n)]
            if missing:                                  # кто-то из исполнителей не вошёл — ждём его
                waiting.update(missing)
                keep.append(it)
                continue
            if offline:
                keep.append(it)
                continue
            try:
                res = site.send(it, pins)
                sent += 1
                what = "кронштейн с камерой" if it["kind"] == "bracket" else "камера"
                if it["kind"] == "flash" and it.get("fault_code"):
                    what = "камера (БРАК)"
                log(f"Сайт: {what} {it.get('camera_serial')} записан{'' if it['kind'] == 'bracket' else 'а'} "
                    f"(#{res.get('id')}){' — уже была' if res.get('duplicate') else ''}", "ok")
            except SiteError as e:
                if e.offline:
                    offline = True
                    keep.append(it)
                else:
                    failed.append(dict(it, error=str(e), failed_at=datetime.now().isoformat(timespec="seconds")))
                    log(f"Сайт отказал в записи камеры {it.get('camera_serial')}: {e} "
                        f"(запись сохранена в {failed_path()})", "error")
        _write(queue_path(), keep)
        if failed:
            _write(failed_path(), _read(failed_path()) + failed)
        report.update(offline=offline, waiting=sorted(waiting))
        return sent, len(keep)
