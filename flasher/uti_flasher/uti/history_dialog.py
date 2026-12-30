"""Поиск в локальном журнале станции. Запрос выполняется по Enter или кнопке."""
import sqlite3

from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import counters, history

OPERATIONS = {
    "camera_flash": "Прошивка камеры", "thermal_flash": "Прошивка тепловизора",
    "camera_check": "Проверка камеры", "bracket": "Запись кронштейна",
    "manet_flash": "Прошивка модуля связи", "manet_check": "Проверка модуля связи",
    "minipc_flash": "Прошивка мини-ПК", "router_flash": "Настройка роутера",
}


class HistoryDialog(QDialog):
    PAGE = 100

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("История операций · этот компьютер")
        self.resize(990, 550)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.serial = QLineEdit()
        self.serial.setPlaceholderText("Серийный номер или его часть")
        self.serial.setAccessibleName("Серийный номер")
        self.serial.setClearButtonEnabled(True)
        top.addWidget(self.serial, 1)
        self.outcome = QComboBox()
        self.outcome.setAccessibleName("Результат операции")
        for label, key in (("Все результаты", ""), ("Успешные", "ok"), ("Ошибки", "err")):
            self.outcome.addItem(label, key)
        top.addWidget(self.outcome)
        find = QPushButton("Найти")
        find.setDefault(True)
        top.addWidget(find)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Дата и время", "Серийный номер", "Операция",
                                              "Результат", "Кол-во", "Длительность"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.note = QLabel()
        bottom.addWidget(self.note, 1)
        self.back = QPushButton("Новее")
        self.next = QPushButton("Старее")
        close = QPushButton("Закрыть")
        for button in (self.back, self.next, close):
            button.setAutoDefault(False)
            bottom.addWidget(button)
        close.clicked.connect(self.accept)
        find.clicked.connect(self.search)
        self.serial.textChanged.connect(self._edited)
        self.outcome.currentIndexChanged.connect(self.search)
        self.back.clicked.connect(self._back)
        self.next.clicked.connect(self._next)
        self.search()
        self.serial.setFocus()

    def _edited(self, text):
        if not text.strip():
            self.search()
            return
        self.table.setRowCount(0)
        self.note.setText("Нажмите Enter для поиска")
        self.next.setEnabled(False)
        self.back.setEnabled(False)

    def search(self):
        self.pages = [None]
        self._load()

    def _back(self):
        self.pages.pop()
        self._load()

    def _next(self):
        self.pages.append(self.last)
        self._load()

    def _load(self):
        self.table.setRowCount(0)
        self.back.setEnabled(len(self.pages) > 1)
        self.next.setEnabled(False)
        try:
            rows = history.recent(counters.history_path(), self.PAGE + 1, serial=self.serial.text(),
                                  outcome=self.outcome.currentData(), before=self.pages[-1])
        except (sqlite3.Error, OSError):
            self.note.setText("История недоступна. Проверьте диагностику стенда.")
            return
        if not rows:
            self.note.setText("Нет подходящих записей" if self.serial.text().strip() or self.outcome.currentData()
                              else "На этом компьютере пока нет записей")
            return
        self.next.setEnabled(len(rows) > self.PAGE)
        rows = rows[:self.PAGE]
        self.last = rows[-1]["id"]
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            values = (row["recorded"], row["serial"] or "—", OPERATIONS.get(row["operation"], row["operation"]),
                      "Успешно" if row["outcome"] == "ok" else "Ошибка", str(row["quantity"]),
                      counters.fmt_hms(row["seconds"]) or "—")
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                self.table.setItem(i, col, item)
        self.table.resizeColumnsToContents()
        self.table.scrollToTop()
        start = (len(self.pages) - 1) * self.PAGE
        self.note.setText(f"Записи {start + 1}–{start + len(rows)} · сначала новые")
