"""Главная 2.0 для стенда. Все действия разделов выполняет StartWindow."""
import sqlite3

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget,
                               QPushButton, QVBoxLayout, QWidget)

from . import counters, history, theme, workflow
from .icons import Logo


class Dashboard(QWidget):
    requested = Signal(str)
    review = Signal()

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.allowed = set()
        self.detect = QCheckBox("Автоопределение устройств")
        self.detect.setToolTip("Проверять адреса профилей каждые 5 секунд. При одном ответе открыть раздел "
                               "и остановить поиск. Прошивка не запускается.")
        self.detect.setAccessibleName("Автоопределение по адресам станций")
        controls = QHBoxLayout()
        controls.addWidget(self.detect)
        self.activity = theme.caption("Выберите раздел для работы")
        self.activity.setWordWrap(True)
        controls.addWidget(self.activity, 1)
        self.pending = QPushButton("Незавершённые…")
        self.pending.setObjectName("small")
        self.pending.clicked.connect(self.review.emit)
        self.pending.hide()
        controls.addWidget(self.pending)
        layout.addLayout(controls)
        self.stats = []
        top = QHBoxLayout()
        for title in ("Готово сегодня", "Ошибки", "За текущий час", "Среднее за операцию"):
            card, col = theme.card(margins=(12, 3, 12, 3), spacing=0)
            col.addWidget(theme.caption(title))
            number = QLabel("—")
            number.setObjectName("stripValue")
            col.addWidget(number)
            self.stats.append(number)
            top.addWidget(card, 1)
        layout.addLayout(top)
        summary, line = theme.card(margins=(12, 4, 12, 4), spacing=0)
        row = QHBoxLayout()
        row.addWidget(theme.caption("Общий счётчик · операций за всё время"))
        row.addStretch(1)
        self.total = QLabel()
        self.total.setObjectName("counterValue")
        row.addWidget(self.total)
        self.fleet = theme.caption("")
        row.addWidget(self.fleet)
        line.addLayout(row)
        grid = QGridLayout()
        grid.setVerticalSpacing(0)
        grid.setHorizontalSpacing(10)
        self.operations = {}
        for i, (key, title) in enumerate(counters.ITEMS):
            column, r = divmod(i, 4)
            c = column * 4
            grid.addWidget(theme.caption(title), r, c)
            grid.setColumnStretch(c, 1)
            local = QLabel()
            local.setObjectName("counterValue")
            shared = theme.caption("")
            grid.addWidget(local, r, c + 1, Qt.AlignRight)
            grid.addWidget(shared, r, c + 2, Qt.AlignRight)
            self.operations[key] = (local, shared)
        grid.setColumnMinimumWidth(3, 16)
        line.addLayout(grid)
        layout.addWidget(summary)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        self.grid = QGridLayout()
        body.addLayout(self.grid, 3)
        self.cards = {}
        self.buttons = {}
        self.counts = {}
        self.lifetime = {}
        self.states = {}
        for key, title in counters.SECTIONS:
            card, col = theme.card(margins=(14, 8, 14, 8), spacing=1)
            card.setObjectName("tile")
            row = QHBoxLayout()
            row.addWidget(Logo(theme.MONOGRAMS[key], key, 34))
            name = QLabel(title)
            name.setObjectName("tileTitle")
            row.addWidget(name, 1)
            self.lifetime[key] = theme.caption("")
            row.addWidget(self.lifetime[key])
            self.counts[key] = theme.caption("—")
            col.addLayout(row)
            col.addWidget(self.counts[key])
            col.addStretch(1)
            bottom = QHBoxLayout()
            self.states[key] = theme.caption("")
            bottom.addWidget(self.states[key], 1)
            launch = QPushButton("Открыть →")
            launch.setObjectName("start")
            launch.setAccessibleName("Открыть: " + title)
            launch.clicked.connect(lambda _=False, section=key: self.requested.emit(section))
            bottom.addWidget(launch)
            col.addLayout(bottom)
            self.cards[key], self.buttons[key] = card, launch
            r, c = divmod(len(self.cards) - 1, 2)
            self.grid.addWidget(card, r, c)
            self.grid.setColumnStretch(c, 1)
        self.history_card, details = theme.card(margins=(12, 8, 12, 8), spacing=4)
        details.addWidget(theme.caption("Последние операции · этот ПК"))
        self.recent = QListWidget()
        self.recent.setFrameShape(QFrame.NoFrame)
        self.recent.setMinimumWidth(230)
        self.recent.setWordWrap(True)
        self.recent.setSpacing(3)
        self.recent.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        details.addWidget(self.recent, 1)
        body.addWidget(self.history_card, 2)
        self.set_compact(False)

    def set_compact(self, compact, low=False):
        self.history_card.setVisible(not compact)
        margin = 2 if low or compact else 10
        for card in self.cards.values():
            card.layout().setContentsMargins(10, margin, 10, margin)

    def set_access(self, key, allowed):
        if allowed:
            self.allowed.add(key)
        else:
            self.allowed.discard(key)
            self.states[key].setToolTip("")
        theme.set_state(self.cards[key], "locked", "false" if allowed else "true")
        self.states[key].setText("Доступен" if allowed else "Нужна лицензия")
        self.buttons[key].setText("Открыть →" if allowed else "Ключ…")

    def show_detection(self, results):
        for key in self.allowed:
            hits = (results or {}).get(key, [])
            label = self.states[key]
            label.setToolTip("\n".join(f"{name}: {ip}" for name, ip in hits))
            if results is None or key not in results:
                label.setText("Доступен")
            elif hits:
                label.setText(hits[0][0] if len(hits) == 1 else "Несколько ответов")
            else:
                label.setText("Нет ответа")
        if results is None:
            self.activity.setText("Выберите раздел для работы")
        elif not results:
            self.activity.setText("Проверка недоступна. Откройте диагностику стенда.")
        else:
            answers = [f"{name}: {ip}" for hits in results.values() for name, ip in hits]
            if len(answers) > 1:
                self.activity.setText("Выберите раздел: " + "  ·  ".join(answers))
            else:
                self.activity.setText(answers[0] if answers else "Нет ответов по адресам профиля. Проверьте кабель и сетевую карту.")

    def show_totals(self, items, every):
        fmt = counters.fmt_num
        self.total.setText("Этот ПК: " + fmt(sum(n for _, _, n in items)))
        sums = every[0] if every and isinstance(every[0], dict) else {}
        fleet = {k: max(n, sums[k]) if isinstance(sums.get(k), int) else n
                 for k, _, n in items}
        if sums:
            self.fleet.setText("Все копии: " + fmt(sum(fleet.values())))
            self.fleet.setToolTip(f"Копий: {every[1]} · Последние данные: {every[3] or '—'}")
        else:
            self.fleet.setText("" if counters.local_only else "Все копии: нет данных")
            self.fleet.setToolTip("")
        for key, title, n in items:
            local, shared = self.operations[key]
            local.setText("ПК: " + fmt(n))
            shared.setVisible(bool(sums) or not counters.local_only)
            value = fmt(fleet[key]) if isinstance(sums.get(key), int) else "—"
            shared.setText("Все: " + value)
        for section, label in self.lifetime.items():
            rows = [(k, title, n) for k, title, n in items if counters.SECTION_OF[k] == section]
            text = "ПК: " + fmt(sum(n for _, _, n in rows))
            if sums and all(isinstance(sums.get(k), int) for k, _, _ in rows):
                text += " · Все: " + fmt(sum(fleet[k] for k, _, _ in rows))
            label.setText(text)
            details = ["Этот ПК / все копии" if sums else "Этот ПК · за всё время"]
            for key, title, n in rows:
                details.append(f"{title}: {fmt(n)}" + (f" / {fmt(fleet[key])}" if sums else ""))
            label.setToolTip("\n".join(details))

    def refresh(self, today, hours):
        try:
            self.pending.setVisible(bool(workflow.pending()))
        except (sqlite3.Error, OSError):
            self.pending.show()
        for key, count in self.counts.items():
            good, errors = today.get(key, (0, 0))
            count.setText(f"Готово: {good}  ·  Ошибок: {errors}")
        values = [str(sum(row[i] for row in today.values())) for i in (0, 1)]
        values.append(str(hours[-1][1]) if hours else "0")
        self.recent.clear()
        avg = None
        try:
            path = counters.history_path()
            rows = history.recent(path)
            _, avg = history.summary(path)
            for row in rows:
                section = counters.SECTION_OF.get(row["operation"])
                name = counters.SECTION_TITLES.get(section, "—")
                result = "Готово" if row["outcome"] == "ok" else "Ошибка"
                serial = row["serial"] or "без номера"
                self.recent.addItem(f"{row['recorded'][5:16]}   {name}\n{serial}  ·  {result}")
            if not rows:
                self.recent.addItem("Здесь появятся операции этой сборки.")
        except (sqlite3.Error, OSError):
            self.recent.addItem("История недоступна. Откройте диагностику стенда.")
        values.append(counters.fmt_hms(avg) if avg is not None else "—")
        for label, value in zip(self.stats, values):
            label.setText(value)
