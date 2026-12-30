"""Окно «Итог смены»: за выбранный день — разделы, операции, операторы, готово, ошибки, среднее время.
Данные — сумма всех копий с сайта (uti/counters.sync_shift): один исполнитель может работать на нескольких ПК.
Пока ответа нет или нет связи — учёт этого ПК, и окно об этом говорит. «Сохранить CSV» — для Excel (UTF-8 с BOM, «;»)."""

import os
import sqlite3
import threading
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView,
                               QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import counters, history, theme
from .history_dialog import OPERATIONS

COLUMNS = ["Раздел", "Операция", "Оператор", "Готово", "Ошибок", "Среднее время"]


def _ru(day):
    return f"{day[8:10]}.{day[5:7]}.{day[:4]}"


class ShiftDialog(QDialog):
    _loaded = Signal(str, object)                 # день, ответ counters.sync_shift (из фонового потока)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Итог смены")
        self.setMinimumSize(840, 360)
        self.rows, self._shared = [], {}              # показанные строки; ответы сайта по дням
        self._loaded.connect(self._on_loaded)
        v = QVBoxLayout(self)
        v.setContentsMargins(theme.S["lg"], theme.S["lg"], theme.S["lg"], theme.S["lg"])
        v.setSpacing(theme.S["md"])
        top = QHBoxLayout()
        top.addWidget(QLabel("День:"))
        self.day = QComboBox()
        today = time.strftime("%Y-%m-%d")
        self._add_days([today] + counters.days())
        self.day.currentIndexChanged.connect(self.fill)
        top.addWidget(self.day)
        top.addStretch(1)
        self.total = QLabel()
        self.total.setObjectName("caption")
        top.addWidget(self.total)
        v.addLayout(top)
        self.analytics = QLabel()
        self.analytics.setWordWrap(True)
        self.analytics.setObjectName("caption")
        v.addWidget(self.analytics)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        v.addWidget(self.table, 1)
        self.empty = QLabel("За этот день операций нет.")
        self.empty.setObjectName("muted")
        v.addWidget(self.empty)
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        btns = QHBoxLayout()
        self.btn_refresh = QPushButton("Обновить")
        self.btn_refresh.setToolTip("Перечитать локальную историю" if counters.local_only else
                                    "Получить с сайта свежие числа всех компьютеров")
        self.btn_refresh.clicked.connect(self.load)
        btns.addWidget(self.btn_refresh)
        btns.addStretch(1)
        self.btn_csv = QPushButton("Сохранить CSV…")
        self.btn_csv.setObjectName("start")
        self.btn_csv.clicked.connect(self.save_csv)
        close = QPushButton("Закрыть")
        close.clicked.connect(self.reject)
        btns.addWidget(self.btn_csv)
        btns.addWidget(close)
        v.addLayout(btns)
        self.fill()

    def current_day(self):
        return self.day.currentData() or time.strftime("%Y-%m-%d")

    def _add_days(self, days):
        """Дополнить список дней (новые сверху), не меняя выбранный."""
        today = time.strftime("%Y-%m-%d")
        chosen = self.day.currentData() or today
        existing = {self.day.itemData(i) for i in range(self.day.count())}
        every = sorted(existing.union(days), reverse=True)
        self.day.blockSignals(True)
        self.day.clear()
        for d in every:
            self.day.addItem(_ru(d) + (" (сегодня)" if d == today else ""), d)
        self.day.setCurrentIndex(max(0, self.day.findData(chosen)))
        self.day.blockSignals(False)

    def fill(self, *_):
        """Выбран день: сразу — что известно, затем свежие числа с сайта."""
        self.show_rows()
        self.load()

    def _local_report(self, day):
        try:
            report = history.day_report(counters.history_path(), day)
        except (OSError, sqlite3.Error):
            return "Локальная история недоступна. Ниже — данные счётчиков."
        if not report or not report["attempts"]:
            return "В истории этого ПК за день операций нет."
        parts = [f"Этот ПК · операций: {report['attempts']}", f"Ошибки: {report['errors'] / report['attempts']:.1%}",
                 f"Повторы: {report['repeats'] or 0}", f"Пик: {report['peak']}:00"]
        if report["average"] is not None:
            parts.append("Среднее время успешной операции: " + counters.fmt_hms(report["average"]))
        if report["trouble"]:
            parts.append("Чаще всего ошибки: " + OPERATIONS.get(report["trouble"], "другая операция"))
        return "   ·   ".join(parts)

    def load(self, *_):
        day = self.current_day()
        self.analytics.setText(self._local_report(day))
        if counters.local_only:
            self.show_rows()
            self.note.setText("Повтор — та же операция с тем же серийным номером за день. "
                              "Ошибки операций не означают брак устройства.")
            return
        self.btn_refresh.setEnabled(False)
        self.note.setText("Получаю числа всех компьютеров с сайта…")

        def work():
            res = counters.sync_shift(day)
            try:
                self._loaded.emit(day, res)
            except RuntimeError:                      # окно уже закрыли
                pass
        threading.Thread(target=work, daemon=True).start()

    def _on_loaded(self, day, res):
        if "error" not in res:
            self._shared[day] = res
            self._add_days(res["days"])
        if day != self.current_day():                 # уже выбрали другой день — его ответ ещё придёт
            return
        self.btn_refresh.setEnabled(True)
        self.show_rows()
        who = " Оператор — кто вошёл в программе; нет входа — «—»."
        if "error" not in res:
            self.note.setText(f"Все копии флешера, компьютеров с записями за день: {res['copies']}. Данные с сайта на "
                              f"{time.strftime('%H:%M')}; другие копии присылают свои числа раз в 5 минут." + who)
        elif day in self._shared:
            self.note.setText(f"Обновить не удалось ({res['error']}) — показаны числа, полученные с сайта раньше." + who)
        else:
            self.note.setText(f"Только этот компьютер: данных с сайта нет ({res['error']})." + who)

    def show_rows(self):
        shared = self._shared.get(self.current_day())
        rows = self.rows = shared["rows"] if shared else counters.day_rows(self.current_day())
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = [r["section_title"], r["label"], r["operator"] or "—", str(r["ok"]), str(r["err"]),
                    counters.fmt_hms(r["avg"]) or "—"]
            for j, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if j >= 3:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(i, j, it)
        ok, err = sum(r["ok"] for r in rows), sum(r["err"] for r in rows)
        self.total.setText(f"Итого: {ok} готово / {err} ошибок")
        self.empty.setVisible(not rows)
        self.btn_csv.setEnabled(bool(rows))

    def save_csv(self):
        day = self.current_day()
        start = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить итог смены",
                                              os.path.join(start, f"Итог смены {_ru(day)}.csv"),
                                              "Таблица Excel (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            counters.save_csv(path, day, self.rows)
        except OSError as e:
            QMessageBox.warning(self, "Итог смены", f"Не удалось записать файл:\n{path}\n\n{e}\n\n"
                                "Выберите другую папку (например, «Документы») и сохраните снова.")
            return
        QMessageBox.information(self, "Итог смены", f"Сохранено:\n{path}")
