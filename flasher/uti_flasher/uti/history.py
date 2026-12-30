"""Локальная история 2.0. Демонстрация и результаты стенда хранятся отдельно."""
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

log = logging.getLogger(__name__)
SCHEMA = """CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    operation TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('ok','err')),
    serial TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    seconds REAL
)"""


def record(path, key, outcome, serial=None, quantity=1, seconds=None):
    """Одна строка на вызов счётчика, в том числе при повторной проверке."""
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=0.15)) as db, db:
            db.execute(SCHEMA)
            db.execute("INSERT INTO operations(operation,outcome,serial,quantity,seconds) VALUES(?,?,?,?,?)",
                       (key, outcome, str(serial or "").strip(), quantity, seconds))
        return True
    except (OSError, sqlite3.Error, OverflowError, UnicodeError) as exc:
        log.warning("История операций не записана: %s", type(exc).__name__)
        return False


def recent(path, limit=100, *, serial="", outcome="", before=None):
    """Пустая история не создаёт БД. Ошибка чтения отличается от пустой истории."""
    path = Path(path)
    if not path.exists():
        return []
    conditions, args = [], []
    if serial.strip():
        conditions.append("instr(fold(serial), ?)>0")
        args.append(serial.strip().casefold())
    if outcome:
        conditions.append("outcome=?")
        args.append(outcome)
    if before is not None:
        conditions.append("id<?")
        args.append(before)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.15)) as db:
        db.row_factory = sqlite3.Row
        db.create_function("fold", 1, str.casefold)
        return db.execute("""SELECT datetime(created,'localtime') AS recorded, operation, outcome,
                             serial, quantity, seconds, id FROM operations""" + where + " ORDER BY id DESC LIMIT ?",
                          (*args, max(0, min(limit, 1000)))).fetchall()


def summary(path):
    """Количество попыток по операциям и часам, среднее время успешных попыток."""
    path = Path(path)
    if not path.exists():
        return [], None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.15)) as db:
        rows = db.execute("""SELECT operation, outcome, strftime('%Y-%m-%d %H',created,'localtime'),
                                    SUM(quantity) FROM operations
                             WHERE created >= datetime('now','-25 hours') GROUP BY 1,2,3""").fetchall()
        avg = db.execute("""SELECT AVG(seconds) FROM operations WHERE outcome='ok'
                            AND created >= datetime('now','localtime','start of day','utc')""").fetchone()[0]
        return rows, avg


def last_success(path, operation, serial):
    """Точное совпадение номера и операции, даже если последняя попытка была неудачной."""
    path = Path(path)
    if not serial or not str(serial).strip() or not path.is_file():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.15)) as db:
        db.create_function("fold", 1, str.casefold)
        row = db.execute("""SELECT datetime(created,'localtime') FROM operations
                            WHERE outcome='ok' AND operation=? AND fold(serial)=?
                            ORDER BY id DESC LIMIT 1""", (operation, str(serial).strip().casefold())).fetchone()
        return row[0] if row else None


def day_report(path, day):
    """Сводка по попыткам; повтор — новая попытка той же операции с тем же известным номером."""
    path = Path(path)
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.15)) as db:
        db.create_function("fold", 1, str.casefold)
        db.row_factory = sqlite3.Row
        return db.execute("""
            WITH daily AS (
                SELECT operation, outcome, quantity, seconds, NULLIF(fold(serial),'') AS sn,
                       strftime('%H',created,'localtime') AS hr
                FROM operations WHERE created >= datetime(?,'utc') AND created < datetime(?,'+1 day','utc')
            ), repeated AS (
                SELECT COUNT(*)-1 AS extra FROM daily WHERE sn IS NOT NULL GROUP BY operation,sn
            )
            SELECT SUM(quantity) AS attempts,
                   SUM(CASE WHEN outcome='err' THEN quantity ELSE 0 END) AS errors,
                   (SELECT SUM(extra) FROM repeated) AS repeats,
                   (SELECT hr FROM daily GROUP BY hr ORDER BY SUM(quantity) DESC, hr LIMIT 1) AS peak,
                   (SELECT operation FROM daily WHERE outcome='err' GROUP BY operation
                    ORDER BY SUM(quantity) DESC, operation LIMIT 1) AS trouble,
                   AVG(CASE WHEN outcome='ok' THEN seconds END) AS average
            FROM daily""", (day, day)).fetchone()


def health(path):
    """Проверка целостности без создания или изменения базы."""
    path = Path(path)
    if not path.exists():
        return "info", "Записей пока нет"
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.2)) as db:
            if db.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok":
                count = db.execute("SELECT COUNT(*) FROM operations").fetchone()[0]
                return "ok", f"Проверка SQLite пройдена. Записей: {count}"
    except (OSError, sqlite3.Error):
        pass
    return "warn", "Не удалось проверить базу истории. Проверьте файл и права доступа."
