"""Общий счётчик операций УТИ Флешера на этом компьютере: сколько прошито и проверено за всё время.

Разделы вызывают add("manet_flash") и т. п. после успешной операции (через try/except ImportError —
запущенный отдельно раздел ничего не считает). Главное окно показывает totals().

Хранение: %LOCALAPPDATA%\\UTIFlasher\\counters.json, а если туда писать нельзя (антивирус не даёт
неподписанному exe) — data\\counters.json рядом с программой. При чтении по каждому счётчику берётся
наибольшее значение из найденных файлов: так число не «откатится», если запись переехала в запасную папку.
Файл помнит код компьютера: папку с программой скопировали на другой ПК вместе с data — там счёт с нуля,
чужие числа не попадут в общий счётчик дважды.

Общий счётчик всех копий: sync() отправляет числа этого ПК на сайт (POST /api/station/counters, подтверждение —
токен лицензии) и получает сумму по всем копиям; последняя сумма хранится в counters_all.json (видна и без сети).
"""

import csv
import io
import json
import os
import sys
import threading
import time
from collections.abc import Iterator

# Порядок — как на главном окне: ключ → подпись
ITEMS = [
    ("camera_flash", "Камер прошито"),
    ("thermal_flash", "Тепловизоров прошито"),
    ("camera_check", "Камер проверено"),
    ("bracket", "Кронштейнов записано"),
    ("manet_flash", "Модулей связи прошито"),
    ("manet_check", "Модулей связи проверено"),
    ("minipc_flash", "Мини-ПК прошито"),
    ("router_flash", "Роутеров настроено"),
]
LABELS = dict(ITEMS)

# раздел каждого счётчика и порядок разделов (группы в стартовом окне, «Итог смены»)
SECTION_OF = {"camera_flash": "camera", "thermal_flash": "camera", "camera_check": "camera", "bracket": "camera",
              "manet_flash": "manet", "manet_check": "manet", "minipc_flash": "minipc", "router_flash": "router"}
SECTIONS = [("camera", "Камера"), ("manet", "Модуль связи"), ("minipc", "Мини-ПК"), ("router", "Роутер")]
SECTION_TITLES = dict(SECTIONS)
# короткие подписи внутри группы раздела (название раздела — заголовком группы)
SHORT = {"camera_flash": "прошито", "thermal_flash": "тепловизоров", "camera_check": "проверено",
         "bracket": "кронштейнов", "manet_flash": "прошито", "manet_check": "проверено",
         "minipc_flash": "прошито", "router_flash": "настроено"}
# «Готово сегодня» на плитке и график по часам — устройства, а не операции: одно устройство считается один раз по
# номеру (_device_add). Тепловизор входит в прошивку камеры, проверка камеры без прошивки и записи — ещё не готово
TILE_EXCLUDE = {"thermal_flash", "camera_check"}
DAY_KEEP = 400                         # сколько дней хранить дневной учёт

_lock = threading.Lock()
_machine = None
local_only = False


def _machine_code():
    """Код этого компьютера (utilic); None — пакет лицензий недоступен."""
    global _machine
    if _machine is None:
        try:
            from utilic import machine_code
            _machine = machine_code()
        except Exception:                   # noqa: BLE001
            _machine = ""
    return _machine or None


def _dirs():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
    else:
        exe_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return [os.path.join(base, "UTIFlasher2"), os.path.join(exe_dir, "data")]


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _local_snapshots(filename: str) -> Iterator[dict]:
    """Старые файлы без кода ПК учитываем, копии с другого ПК пропускаем."""
    machine = _machine_code()
    for directory in _dirs():
        data = _read(os.path.join(directory, filename))
        source = data.get("machine")
        if machine and source and source != machine:
            continue
        yield data


def _load():
    """Счётчики и дата начала учёта — по всем файлам, по каждому ключу наибольшее."""
    counts, since = {}, None
    for data in _local_snapshots("counters.json"):
        for key, count in (data.get("counts") or {}).items():
            if isinstance(count, int) and count > counts.get(key, 0):
                counts[key] = count
        start = data.get("since")
        if isinstance(start, str) and (since is None or start < since):
            since = start
    return counts, since


def _save(counts, since):
    data = {"since": since, "machine": _machine_code(), "counts": counts}
    return _write_first("counters.json", data)


def history_path():
    return os.path.join(_dirs()[-1], "operations.sqlite3")


def add(key, n=1, seconds=None, operator=None, serial=None):
    """Засчитать операцию (и в общий счёт, и в учёт дня). seconds — время на устройство (для среднего),
    operator — кто работал (нет — вошедшие в стартовом окне), serial — номер устройства: повтор того же номера
    за день не прибавляет «готово». Ошибки записи не мешают работе раздела."""
    if key not in LABELS or n <= 0:
        return
    try:
        with _lock:
            counts, since = _load()
            counts[key] = counts.get(key, 0) + n
            _save(counts, since or time.strftime("%Y-%m-%d"))
    except Exception:                       # noqa: BLE001 — счётчик не должен ронять прошивку
        pass
    _day_add(key, "ok", n, seconds, operator, serial=serial)
    from . import history
    history.record(history_path(), key, "ok", serial, n, seconds)


def fail(key, seconds=None, operator=None, serial=None):
    """Устройство с ошибкой — только в учёт дня (общий счётчик и сайт считают лишь сделанное)."""
    if key in LABELS:
        _day_add(key, "err", 1, seconds, operator)
        from . import history
        history.record(history_path(), key, "err", serial, seconds=seconds)


def totals():
    """[(ключ, подпись, число)] в порядке ITEMS и дата начала учёта ('ГГГГ-ММ-ДД' или None)."""
    with _lock:
        counts, since = _load()
    return [(k, label, counts.get(k, 0)) for k, label in ITEMS], since


def _write_first(name, data):
    for directory in _dirs():
        try:
            os.makedirs(directory, exist_ok=True)
            path = os.path.join(directory, name)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
            return True
        except OSError:
            continue
    return False


def sync():
    """Отправить свои числа на сайт и сохранить сумму всех копий. True — сумма обновлена.
    Нет токена лицензии, нет связи, отказ сервера — False (показывается последняя полученная сумма)."""
    if local_only:
        return False
    try:
        from utilic import online
        token = online.saved_token()
        me = _machine_code()
        if not token or not me:
            return False
        items, since = totals()
        status, body = online.call("POST", "/api/station/counters", {
            "token": token, "machine_code": me, "client_version": online.client_version(),
            "since": since, "counts": {k: n for k, _l, n in items}})
    except Exception:                       # noqa: BLE001 — сеть, сервер: счётчик не важнее работы
        return False
    if status != 200 or not isinstance(body.get("totals"), dict):
        return False
    data = {"totals": {k: int(v) for k, v in body["totals"].items() if k in LABELS and isinstance(v, int)},
            "copies": int(body.get("copies") or 0), "since": body.get("since"), "at": time.strftime("%Y-%m-%d %H:%M")}
    with _lock:
        _write_first("counters_all.json", data)
    return True


def all_totals():
    """Последняя сумма всех копий с сайта: ({ключ: число}, копий, с даты, когда получена) или None — ещё не было."""
    best = None
    for d in _dirs():
        data = _read(os.path.join(d, "counters_all.json"))
        if isinstance(data.get("totals"), dict) and (best is None or str(data.get("at")) > str(best.get("at"))):
            best = data                     # самая свежая из найденных
    if best is None:
        return None
    return best["totals"], int(best.get("copies") or 0), best.get("since"), best.get("at")


# sync_shift() отправляет данные этого ПК в общий «Итог смены».
# counters_day.json: {"machine": код ПК, "days": {"ГГГГ-ММ-ДД": {"ключ|оператор": {"ok", "err", "sec", "n"}}}}
# sec/n — сумма времени и число устройств со временем (для среднего). Чтение — по каждому полю наибольшее
# из найденных файлов (как counters.json: запись могла переехать в запасную папку).
DAY_FILE = "counters_day.json"
_FIELDS = ("ok", "err", "sec", "n")


def _default_operator():
    try:
        from . import session
        return ", ".join(n for n, _p in session.team())
    except Exception:                       # noqa: BLE001
        return ""


def _day_load():
    days = {}
    for data in _local_snapshots(DAY_FILE):
        for day, rows in (data.get("days") or {}).items():
            if not isinstance(rows, dict):
                continue
            totals = days.setdefault(day, {})
            for key, row in rows.items():
                if not isinstance(row, dict):
                    continue
                current = totals.setdefault(key, dict.fromkeys(_FIELDS, 0))
                for field in _FIELDS:
                    value = row.get(field, 0)
                    if isinstance(value, (int, float)) and value > current[field]:
                        current[field] = value
    return days


def _day_add(key, field, n=1, seconds=None, operator=None, date=None, serial=None):
    try:
        with _lock:
            days = _day_load()
            day = date or time.strftime("%Y-%m-%d")
            who = (operator if operator is not None else _default_operator()).strip()
            fresh = _device_add(key, n, serial, day, days) if field == "ok" else n
            row = days.setdefault(day, {}).setdefault(f"{key}|{who}", dict.fromkeys(_FIELDS, 0))
            row[field] += n
            if field == "ok" and isinstance(seconds, (int, float)) and seconds > 0:
                row["sec"] = round(row["sec"] + float(seconds), 1)
                row["n"] += 1
            for old in sorted(days)[:-DAY_KEEP]:
                del days[old]
            _write_first(DAY_FILE, {"machine": _machine_code(), "days": days})
            if date is None and fresh:
                _hour_add(key, field, fresh)
    except Exception:                       # noqa: BLE001 — учёт дня не должен ронять прошивку
        pass


# За день считаем уникальные номера по разделам и отдельно устройства без номера.
DEVICE_FILE, DEVICE_KEEP = "counters_devices.json", 31


def _device_load():
    devices = {}
    for data in _local_snapshots(DEVICE_FILE):
        for day, sections in (data.get("days") or {}).items():
            if not isinstance(sections, dict):
                continue
            for section, row in sections.items():
                if not isinstance(row, dict):
                    continue
                current = devices.setdefault(day, {}).setdefault(section, {"sn": [], "other": 0})
                serials = current["sn"]
                serials += [sn for sn in row.get("sn") or [] if isinstance(sn, str) and sn not in serials]
                other = row.get("other")
                if isinstance(other, int):
                    current["other"] = max(current["other"], other)
    return devices


def _ops_done(rows, section):
    """Сделано операций раздела за день — для дней (и части дня), когда номера ещё не записывались."""
    total = 0
    for name, row in rows.items():
        key = name.partition("|")[0]
        if SECTION_OF.get(key) == section and key not in TILE_EXCLUDE:
            total += int(row["ok"])
    return total


def _device_add(key, n, serial, day, days):
    """Под _lock, до записи операции в days. Возвращает, сколько устройств добавилось: 0 — этот номер сегодня уже был."""
    if key in TILE_EXCLUDE:
        return 0
    devices, section = _device_load(), SECTION_OF[key]
    cur = devices.setdefault(day, {}).setdefault(section, {"sn": [], "other": _ops_done(days.get(day, {}), section)})
    sn = str(serial or "").strip().upper()
    if sn and sn in cur["sn"]:
        return 0
    if sn:
        cur["sn"].append(sn)
        n = 1
    else:
        cur["other"] += n
    for old in sorted(devices)[:-DEVICE_KEEP]:
        del devices[old]
    _write_first(DEVICE_FILE, {"machine": _machine_code(), "days": devices})
    return n


# График стартового окна: {"hours": {"ГГГГ-ММ-ДД ЧЧ": {"ok", "err"}}}
HOUR_FILE, HOUR_KEEP = "counters_hour.json", 72


def _hour_load():
    hours = {}
    for data in _local_snapshots(HOUR_FILE):
        for hour, row in (data.get("hours") or {}).items():
            current = hours.setdefault(hour, {"ok": 0, "err": 0})
            if not isinstance(row, dict):
                continue
            for field in current:
                value = row.get(field, 0)
                if isinstance(value, int) and value > current[field]:
                    current[field] = value
    return hours


def _hour_add(key, field, n):
    """Под _lock. Тепловизор — часть камеры: в «готово» не входит (как на плитках)."""
    if field not in ("ok", "err") or (field == "ok" and key in TILE_EXCLUDE):
        return
    hours = _hour_load()
    hours.setdefault(time.strftime("%Y-%m-%d %H"), {"ok": 0, "err": 0})[field] += n
    for old in sorted(hours)[:-HOUR_KEEP]:
        del hours[old]
    _write_first(HOUR_FILE, {"machine": _machine_code(), "hours": hours})


def hourly(n=12, now=None):
    """[(час «09», готово, ошибок)] за последние n часов, текущий — последний. Ночная смена не рвётся в полночь."""
    with _lock:
        hours = _hour_load()
    now = time.time() if now is None else now
    out = []
    for i in range(n - 1, -1, -1):
        t = time.localtime(now - i * 3600)
        v = hours.get(time.strftime("%Y-%m-%d %H", t), {})
        out.append((time.strftime("%H", t), int(v.get("ok", 0)), int(v.get("err", 0))))
    return out


def days():
    """Даты с записями, новые первыми ('ГГГГ-ММ-ДД')."""
    with _lock:
        return sorted(_day_load(), reverse=True)


def day_rows(date=None):
    """Строки «Итога смены» за день: [{section, section_title, key, label, operator, ok, err, avg}] в порядке
    ITEMS, внутри — по оператору. avg — среднее время на готовое устройство, с (None — раздел не передаёт)."""
    day = date or time.strftime("%Y-%m-%d")
    with _lock:
        rows = _day_load().get(day, {})
    return _view((*name.partition("|")[::2], v) for name, v in rows.items())


def _view(items):
    """(ключ, оператор, {ok, err, sec, n}) → строки таблицы."""
    order = {k: i for i, (k, _l) in enumerate(ITEMS)}
    out = []
    for key, who, v in items:
        if key not in LABELS:
            continue
        sec = SECTION_OF.get(key, "")
        out.append({"section": sec, "section_title": SECTION_TITLES.get(sec, sec), "key": key,
                    "label": LABELS[key], "operator": who, "ok": int(v["ok"]), "err": int(v["err"]),
                    "avg": (v["sec"] / v["n"]) if v["n"] else None})
    out.sort(key=lambda r: (order[r["key"]], r["operator"]))
    return out


SHIFT_DAYS = 31                        # за сколько последних дней отправлять свой учёт (копия могла быть без связи)


def sync_shift(day=None):
    """Отправить учёт этого ПК на сайт и получить «Итог смены» всех копий за день:
    {"rows": как day_rows(), "copies": компьютеров, "days": [даты]}. Не вышло — {"error": причина}."""
    if local_only:
        return {"error": "Beta ведёт отдельный локальный учёт"}
    day = day or time.strftime("%Y-%m-%d")
    try:
        from utilic import online
        token, me = online.saved_token(), _machine_code()
        if not token or not me:
            return {"error": "нет действующей лицензии"}
        with _lock:
            mine = _day_load()
        rows = []
        for d in sorted(mine)[-SHIFT_DAYS:]:
            for name, v in mine[d].items():
                key, _, who = name.partition("|")
                if key in LABELS:
                    rows.append({"day": d, "key": key, "operator": who[:255], "ok": int(v["ok"]), "err": int(v["err"]),
                                 "sec": round(float(v["sec"]), 1), "n": int(v["n"])})
        status, body = online.call("POST", "/api/station/shift",
                                   {"token": token, "machine_code": me, "day": day, "rows": rows[-3000:]})
        if status == 404:
            return {"error": "сайт ещё не обновлён"}
        if status != 200 or not isinstance(body.get("rows"), list):
            return {"error": str(body.get("error") or f"ответ сайта {status}")}
        return {"rows": _view((r["key"], str(r.get("operator") or ""), r) for r in body["rows"]),
                "copies": int(body.get("copies") or 0), "days": [str(d) for d in body.get("days") or []]}
    except Exception as e:                  # noqa: BLE001 — сеть, сервер: окно покажет учёт этого ПК
        return {"error": str(e) or "нет связи"}


def by_section(date=None):
    """{раздел: (готово, ошибок)} за день — строка «Сегодня» на плитках. Готово — разные устройства (по номеру)."""
    day = date or time.strftime("%Y-%m-%d")
    out = {s: [0, 0] for s, _t in SECTIONS}
    for r in day_rows(day):
        cur = out.setdefault(r["section"], [0, 0])
        if r["key"] not in TILE_EXCLUDE:
            cur[0] += r["ok"]
        cur[1] += r["err"]
    with _lock:
        devices = _device_load().get(day, {})
    for sec, v in devices.items():
        if sec in out:
            out[sec][0] = len(v["sn"]) + v["other"]
    return {k: tuple(v) for k, v in out.items()}


def fmt_hms(sec):
    if sec is None:
        return ""
    sec = int(round(sec))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


CSV_HEAD = ["Дата", "Раздел", "Операция", "Оператор", "Готово", "Ошибок", "Среднее время"]


def csv_text(date=None, rows=None):
    """«Итог смены» таблицей для Excel: разделитель «;», строка итога в конце. rows — что показано (нет — этот ПК)."""
    day = date or time.strftime("%Y-%m-%d")
    shown = f"{day[8:10]}.{day[5:7]}.{day[:4]}"

    rows = day_rows(day) if rows is None else rows
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
    writer.writerow(CSV_HEAD)
    completed = errors = 0
    for row in rows:
        writer.writerow((
            shown, str(row["section_title"]), str(row["label"]), row["operator"] or "—",
            row["ok"], row["err"], fmt_hms(row["avg"]),
        ))
        completed += row["ok"]
        errors += row["err"]
    writer.writerow((shown, "Итого", "", "", completed, errors, ""))
    return output.getvalue()


def save_csv(path, date=None, rows=None):
    """Сохранить «Итог смены» в CSV: UTF-8 с BOM — Excel открывает по-русски."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        f.write(csv_text(date, rows))
    return path


def fmt_num(n):
    return f"{int(n):,}".replace(",", " ")


def all_line(key, local, every):
    """Подпись под числом этого места: «всего: 12 345 · копий: 5». every — all_totals() (None — сайта ещё не было).
    Сайт отстаёт (сумма меньше своего числа) — показывается своё."""
    if not every or not isinstance(every[0], dict) or not every[0]:
        return "всего: нет данных с сайта"
    sums, copies = every[0], every[1]
    try:
        total = max(int(local), int(sums.get(key, 0) or 0))
    except (TypeError, ValueError):
        total = int(local)
    return f"всего: {fmt_num(total)} · копий: {int(copies or 0)}" if copies else f"всего: {fmt_num(total)}"
