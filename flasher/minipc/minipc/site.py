"""Отправка подтверждённых прошивок в «Мини ПК». ПИН остаются в общей сессии."""

import json
import threading
import uuid
from collections.abc import Callable
from datetime import date
from pathlib import Path

from . import core, fingerprints as fp

SHEET = "mini_pc"
Log = Callable[[str, str], None]
_lock = threading.Lock()


def enabled() -> bool:
    try:
        from flasher.settings import Settings
    except ImportError:
        return False
    return bool(Settings.load().site_enabled)


def queue_dir() -> Path:
    return Path(core.BASE_DIR) / "mini_pc_queue"


REFERENCES = "minipc-references"


def publish(client, ref):
    if not any(row["fingerprint"] == ref.key for row in client._req("GET", REFERENCES)["items"]):
        ref.rows()
        if client._req("POST", REFERENCES, ref.payload())["fingerprint"] != ref.key:
            raise ValueError("Сайт не подтвердил эталон")


def prepared_reference(ref, log):
    fp.save(ref)
    log(f"Эталон {ref.name} · SHA-256: {ref.key}", "info")
    if enabled():
        from flasher.site import Site
        from flasher.settings import Settings
        try:
            publish(Site(Settings.load(), timeout=20), ref)
            log("Эталон доступен на сайте.", "select")
        except Exception as exc:
            log(f"Эталон сохранён локально. Повтор при учёте платы ({type(exc).__name__}).", "warn")


def candidates(cid, log):
    client, remote, preferred = None, {}, None
    try:
        if enabled():
            from flasher.site import Site
            from flasher.settings import Settings
            client = Site(Settings.load(), timeout=15)
            data = client._req("GET", f"{REFERENCES}?cid={cid}")
            remote = {r["fingerprint"]: r for r in data["items"]}
            preferred = data.get("preferred")
    except Exception as exc:
        log(f"Каталог сайта недоступен ({type(exc).__name__}). Проверяю локальные эталоны.", "warn")
    builtin = fp.golden()
    keys = dict.fromkeys([preferred, *remote, *(p.stem for p in fp.folder().glob("*.json")), builtin.key])
    for key in keys:
        if not key:
            continue
        try:
            if key == builtin.key:
                ref = builtin
            else:
                try:
                    ref = fp.cached(key)
                    ref.rows()
                except Exception:
                    if key not in remote or not fp.HEX.fullmatch(key):
                        raise
                    ref = fp.decode(client._req("GET", f"{REFERENCES}/{key}")["item"], key)
                    ref.rows()
                    try:
                        fp.save(ref)
                    except OSError:
                        log("Не удалось сохранить копию эталона.", "warn")
            yield ref
        except Exception as exc:
            log(f"Пропущен недоступный эталон {key[:12]} ({type(exc).__name__}).", "warn")


def record(serial: str, source: str, log: Log, cid="", fingerprint="") -> None:
    from uti import session

    workers = [name for name, _ in session.team_for(SHEET)]
    if not workers:
        log("Нет исполнителя для «Мини ПК». Запись на сайт пропущена.", "warn")
        return
    uid = uuid.uuid4().hex
    item = {
        "uid": uid,
        "workers": workers,
        "serial_number": serial,
        "serial_source": source,
        "record_date": date.today().isoformat(),
        "notes": "УТИ Флешер · загрузка с eMMC подтверждена",
    }
    if cid and fingerprint:
        item.update(cid=cid, fingerprint=fingerprint)
    folder = queue_dir()
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"{uid}.tmp"
    tmp.write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
    tmp.replace(tmp.with_suffix(".json"))
    retry(log)


def retry(log: Log) -> None:
    if queue_dir().is_dir():
        threading.Thread(target=flush, args=(log,), daemon=True).start()


def flush(log: Log) -> None:
    from flasher import site
    from flasher.settings import Settings
    from uti import session

    with _lock:
        try:
            settings = Settings.load()
            if not settings.site_enabled:
                return
            client = site.Site(settings)
            for path in sorted(queue_dir().glob("*.json")):
                item = json.loads(path.read_text(encoding="utf-8"))
                pins = dict(session.team_for(SHEET))
                if not all(pins.get(name) for name in item["workers"]):
                    continue
                item["workers"] = [{"employee": name, "pin": pins[name]} for name in item["workers"]]
                if "fingerprint" in item:
                    try:
                        publish(client, fp.cached(item["fingerprint"]))
                    except Exception as exc:
                        if getattr(exc, "offline", False):
                            log("Нет связи с каталогом. Учёт и привязка платы остались в очереди.", "warn")
                            return
                        log(f"Эталон не опубликован ({type(exc).__name__}). Отправляю учёт без привязки.", "warn")
                        item.pop("cid")
                        item.pop("fingerprint")
                try:
                    result = client._req("POST", "minipc-flash", item)
                except site.SiteError as exc:
                    if exc.status == 422:
                        path.replace(path.with_suffix(".failed"))
                        log(f"Сайт отклонил номер {item['serial_number']}. Запись сохранена в {path.stem}.failed.", "error")
                        continue
                    log("Сайт не принял запись. Повтор при следующем запуске или прошивке.", "warn")
                    return
                path.unlink()
                state = "уже учтён" if result.get("duplicate") else "записан"
                log(f"Сайт: мини-ПК {item['serial_number']} {state} (№{result['id']}).", "select")
        except Exception as exc:
            log(f"Ошибка очереди сайта: {type(exc).__name__}", "error")
