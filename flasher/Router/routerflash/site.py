"""Настроенные роутеры — на сайт учёта, вкладка «Прошивка роутеров» (POST /api/station/router-flash).

Адрес сайта и ключ станции — общие, из раздела «Камера»; исполнители и ПИН — общий вход стартового окна (uti.session).
Нет связи, сайт ещё не обновлён или исполнитель не вошёл — запись ждёт в site_queue.jsonl (папка данных раздела).
ПИН в файл не пишется. Отказ сайта по данным — site_failed.jsonl, чтобы запись не застряла навсегда.
Раздел запущен отдельно от УТИ Флешера — на сайт ничего не отправляется.
"""

import json
import os
import threading
import uuid
from datetime import date, datetime

from . import __version__, core

SHEET = "router_firmware"
_LOCK = threading.Lock()


def _client():
    """(модуль flasher.site, клиент) или (None, None) — запись на сайт выключена или раздел запущен отдельно."""
    try:
        from flasher import site
        from flasher.settings import Settings
        s = Settings.load()
    except Exception:                                       # noqa: BLE001 — нет раздела «Камера» / битые настройки
        return None, None
    return (site, site.Site(s)) if s.site_enabled else (None, None)


def enabled():
    return _client()[1] is not None


def team():
    """[(ФИО, ПИН)] вошедших в стартовом окне."""
    try:
        from uti import session
        return session.team_for(SHEET)
    except Exception:                                       # noqa: BLE001
        return []


def _path(name):
    return os.path.join(core.data_dir(), name)


def _read(name):
    try:
        with open(_path(name), encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]
    except (OSError, ValueError):
        return []


def _write(name, items):
    tmp = _path(name) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    os.replace(tmp, _path(name))


def pending():
    with _LOCK:
        return _read("site_queue.jsonl")


def make_item(workers, info):
    item = {"uid": uuid.uuid4().hex, "workers": list(workers)[:3], "mac_address": info["mac"],
            "router_model": (info.get("model") or "")[:120], "firmware": (info.get("fw") or "")[:120],
            "record_date": date.today().isoformat(), "queued_at": datetime.now().isoformat(timespec="seconds"),
            "notes": f"УТИ Флешер, роутер {__version__}" + (f"; {info['note']}" if info.get("note") else "")}
    return {k: v for k, v in item.items() if v not in (None, "")}


def enqueue(item):
    with _LOCK:
        _write("site_queue.jsonl", _read("site_queue.jsonl") + [item])


def flush(pins, log=lambda msg, kind="info": None):
    """Отправить очередь. pins — {ФИО: ПИН} вошедших. Возвращает (отправлено, осталось, почему ждут)."""
    with _LOCK:
        items = _read("site_queue.jsonl")
        if not items:
            return 0, 0, ""
        api, client = _client()
        if client is None:
            return 0, len(items), "запись на сайт выключена"
        keep, bad, sent, why = [], [], 0, ""
        for it in items:
            missing = [n for n in it.get("workers") or [] if not pins.get(n)]
            if why or missing:
                keep.append(it)
                why = why or ""
                continue
            payload = {k: v for k, v in it.items() if k not in ("workers", "queued_at")}
            payload["workers"] = [{"employee": n, "pin": pins[n]} for n in it["workers"]]
            try:
                res = client._req("POST", "router-flash", payload)
                sent += 1
                log(f"Сайт: роутер {it['mac_address']} записан (#{res.get('id')})"
                    + (" — запись уже была" if res.get("duplicate") else ""), "ok")
            except api.SiteError as e:
                if e.offline or e.status == 404:            # 404 — на сайте ещё нет приёма роутеров: ждём обновления
                    why = "сайт ещё не принимает роутеры, его нужно обновить" if e.status == 404 else str(e)
                    keep.append(it)
                else:
                    bad.append(dict(it, error=str(e), failed_at=datetime.now().isoformat(timespec="seconds")))
                    log(f"Сайт отказал в записи роутера {it['mac_address']}: {e} "
                        f"(сохранено в {_path('site_failed.jsonl')})", "error")
        _write("site_queue.jsonl", keep)
        if bad:
            _write("site_failed.jsonl", _read("site_failed.jsonl") + bad)
        if keep and not why:
            why = "ждут входа: " + ", ".join(sorted({n for it in keep for n in it["workers"] if not pins.get(n)}))
        return sent, len(keep), why
