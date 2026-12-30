"""Локальные отметки этапов и подтверждение повторной обработки в рабочем пространстве."""
import logging
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QMessageBox

from . import counters, history

LOG = logging.getLogger(__name__)
SCHEMA = """CREATE TABLE IF NOT EXISTS pending(
    section TEXT PRIMARY KEY, serial TEXT NOT NULL, stage TEXT NOT NULL, updated TEXT NOT NULL)"""


def path():
    return Path(counters.history_path()).with_name("pending.sqlite3")


def pending():
    dbfile = path()
    if not dbfile.is_file():
        return {}
    with closing(sqlite3.connect(dbfile.resolve().as_uri() + "?mode=ro", uri=True, timeout=.15)) as db:
        return {key: (serial, stage, stamp) for key, serial, stage, stamp in db.execute(
            "SELECT section,serial,stage,datetime(updated,'localtime') FROM pending ORDER BY updated DESC")
                if key in counters.SECTION_TITLES}


def checkpoint(key, serial="", stage=""):
    dbfile = path()
    try:
        dbfile.parent.mkdir(exist_ok=True, parents=True)
        with closing(sqlite3.connect(dbfile, timeout=.15)) as db, db:
            db.execute(SCHEMA)
            if stage:
                db.execute("INSERT OR REPLACE INTO pending VALUES (?,?,?,CURRENT_TIMESTAMP)",
                           (key, serial or "", stage))
            else:
                db.execute("DELETE FROM pending WHERE section=?", (key,))
        return True
    except (OSError, sqlite3.Error):
        LOG.warning("Не удалось сохранить состояние раздела %s", key)
        return False


def advice(error, fallback):
    text = str(error).casefold()
    for fragments, hint in (
        (("другая камера", "другой роутер", "серийный номер не совпад"),
         "Сверьте номер на корпусе. Верните исходное устройство до повтора этапа."),
        (("парол", "заблокирован", "авторизац"),
         "Сверьте профиль и данные входа. Не повторяйте вход при блокировке."),
        (("контрольн", "хеш", "checksum", "sha256", "размер файла"),
         "Сверьте версию и целостность исходного файла. Не повторяйте запись с повреждённым файлом."),
        (("тайм-аут", "timeout", "нет связи", "не отвечает", "обрыв"),
         "Проверьте кабель и адрес сетевой карты. Дождитесь окончания перезагрузки. Не отключайте питание при записи."),
        (("места на диске", "no space"),
         "Проверьте свободное место в рабочем каталоге и на целевом устройстве."),
    ):
        if any(fragment in text for fragment in fragments):
            return hint
    return fallback


class Flow(QObject):
    ask = Signal(str, str, object)
    router_id = Signal(object, str)

    def __init__(self, key, widget):
        super().__init__(widget)
        self.key = key
        self.serial = self.stage = ""
        self.waiting = False
        self.ask.connect(self.confirm, Qt.QueuedConnection)
        bridge = getattr(widget, "bridge", None)
        if bridge is None or key == "minipc":
            return
        bridge.confirm_repeat = self.confirm_repeat
        bridge.sig_stage.connect(self.on_stage)
        if key == "manet":
            bridge.sig_started.connect(self.begin_manet)
            bridge.sig_finished.connect(self.finish)
        else:
            bridge.sig_dev_start.connect(self.begin)
            bridge.sig_dev_done.connect(self.finish)
            if key == "camera":
                bridge.sig_identified.connect(self.identified)
            elif key == "router":
                self.router_id.connect(self.identified)

    def confirm_repeat(self, serial, stopped):
        """Вызывается рабочим потоком до записи. Решение принимает оператор в UI."""
        if not serial:
            return True
        if self.key == "router":
            self.router_id.emit(None, serial)
        try:
            stamp = history.last_success(counters.history_path(), self.key + "_flash", serial)
        except (sqlite3.Error, OSError):
            stamp = "unknown"
        if not stamp:
            return True
        done = threading.Event()
        answer = {"event": done, "ok": False}
        self.ask.emit(serial, stamp, answer)
        while not done.wait(.2):
            if stopped():
                done.set()
                return False
        return answer["ok"] and not stopped()

    @Slot(str, str, object)
    def confirm(self, serial, stamp, answer):
        if answer["event"].is_set():
            return
        try:
            text = ("Локальная история недоступна." if stamp == "unknown"
                    else f"Последняя успешная операция на этом ПК: {stamp}.")
            box = QMessageBox(QMessageBox.Warning, "Повторная обработка",
                              f"{counters.SECTION_TITLES[self.key]} · {serial}\n{text}\nПродолжить обработку?",
                              QMessageBox.Yes | QMessageBox.No, self.parent().window())
            box.setTextFormat(Qt.PlainText)
            box.setDefaultButton(QMessageBox.No)
            answer["ok"] = box.exec() == QMessageBox.Yes
        finally:
            answer["event"].set()

    @Slot()
    def begin(self):
        self.serial = ""
        self.stage = "Начало операции"
        self.waiting = False
        checkpoint(self.key, self.serial, self.stage)

    @Slot(int, str, str)
    def begin_manet(self, number, serial, ip):
        self.begin()
        self.identified(number, serial)

    @Slot(object, str)
    def identified(self, number, serial):
        if self.stage and serial:
            self.serial = serial
            checkpoint(self.key, serial, self.stage)

    @Slot(str, str)
    def on_stage(self, stage, state):
        if state not in ("active", "error"):
            return
        self.waiting = state == "error"
        self.stage = stage or "Проверка"
        checkpoint(self.key, self.serial, self.stage)

    @Slot()
    def finish(self):
        self.serial = self.stage = ""
        self.waiting = False
        checkpoint(self.key)
