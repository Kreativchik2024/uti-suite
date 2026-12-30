"""Главное окно, меню «Отдельно»: версия ПО ночника / дневной камеры и просмотр параметров."""

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from .common import C, FitDialog, available_geometry, dark_titlebar
from .workers import play_sound

FW_TITLES = {"thermal": "Прошивка тепловизора", "day": "Прошивка дневной камеры"}


def fw_summary(what, res):
    """Итог pipeline.check_firmware (или текст ошибки) → (вид ok / warn / error, заголовок, текст)."""
    name = FW_TITLES[what]
    if isinstance(res, str):
        return "error", f"{name}: проверить не удалось", res
    source = "Ночник (прямой опрос по LAN)" if what == "thermal" else "На камере"
    text = f"Камера {res['serial']}\n{source}: {res['version'] or 'версию не сообщает'}"
    if res["expected"]:
        text += f"\nНужна: {res['expected']}"
    if res["same"]:
        return "ok", f"{name}: соответствует", text
    if res["same"] is False:
        return "error", f"{name}: НЕ СООТВЕТСТВУЕТ", text
    if res["version"]:
        text += "\nСверить не с чем: нужная версия не задана" + (
            " (нет файла прошивки или версии в его имени)" if what == "thermal" else " в профиле камер")
    return "warn", f"{name}: не сверена", text


def _head(lay, kind, title, text):
    head = QLabel(f"{ {'ok': '✔', 'warn': '!', 'error': '✖'}[kind]}  {title}")
    head.setWordWrap(True)
    head.setObjectName("resultHead")
    head.setProperty("tone", {"ok": "ok", "warn": "warn", "error": "err"}[kind])
    lay.addWidget(head)
    sub = QLabel(text)
    sub.setTextFormat(Qt.PlainText)
    sub.setWordWrap(True)
    sub.setObjectName("rowTitle")
    sub.setTextInteractionFlags(Qt.TextSelectableByMouse)
    lay.addWidget(sub)


class ViewDialog(FitDialog):
    """Окно результата: крупный итог и текст."""

    def __init__(self, parent, window_title, kind, title, text):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(window_title)
        self.setMinimumWidth(480)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(20, 18, 20, 16)
        self.lay.setSpacing(10)
        _head(self.lay, kind, title, text)
        self.body()
        bb = QDialogButtonBox(QDialogButtonBox.Ok)
        bb.accepted.connect(self.accept)
        self.lay.addWidget(bb)
        dark_titlebar(self)

    def body(self):
        pass


class ParamsDialog(ViewDialog):
    """Параметры камеры по разделам рядом со значениями нашего файла конфигурации."""

    def __init__(self, parent, res):
        self.res = res
        bad = sum(r[4] is False for r in res["rows"])
        good = sum(r[4] is True for r in res["rows"])
        if res["note"] or not good + bad:
            kind, title = "warn", "Параметры камеры: не сверены"
        elif bad:
            kind, title = "error", f"Параметры НЕ СООТВЕТСТВУЮТ: расхождений {bad}"
        else:
            kind, title = "ok", f"Параметры соответствуют ({good})"
        self.verdict = kind, title
        text = "\n".join([f"Камера {res['serial']} на {res['ip']}"] + [f"{n}: {v}" for n, v in res["summary"]]
                         + ([res["note"]] if res["note"] else []))
        super().__init__(parent, "Параметры камеры", kind, title, text)

    def body(self):
        scr = available_geometry(self)
        self.setMinimumSize(min(900, int(scr.width() * 0.9)), min(620, int(scr.height() * 0.85)))
        bar = QHBoxLayout()
        self.find = QLineEdit()
        self.find.setPlaceholderText("Найти параметр…")
        self.find.setClearButtonEnabled(True)
        self.only_bad = QCheckBox("Только расхождения")
        self.only_bad.setEnabled(any(r[4] is False for r in self.res["rows"]))
        bar.addWidget(self.find, 1)
        bar.addWidget(self.only_bad)
        self.lay.addLayout(bar)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Параметр", "На камере", "В файле"])
        self.tree.setUniformRowHeights(True)
        self.tree.header().setSectionResizeMode(QHeaderView.Interactive)
        self.tree.setColumnWidth(0, 380)
        self.tree.setColumnWidth(1, 220)
        sections = {}
        for section, path, actual, expected, same in self.res["rows"]:
            sections.setdefault(section, []).append((path, actual, expected, same))
        for section, rows in sorted(sections.items(), key=lambda x: (all(r[3] is not False for r in x[1]), x[0])):
            bad = sum(r[3] is False for r in rows)
            same = False if bad else True if any(r[3] for r in rows) else None
            top = self._item([section, f"расхождений: {bad}" if bad else "соответствует" if same else "", ""], same)
            for path, actual, expected, ok in rows:
                top.addChild(self._item([path, actual, expected], ok))
            self.tree.addTopLevelItem(top)
            top.setExpanded(bool(bad))
        self.lay.addWidget(self.tree, 1)
        self.find.textChanged.connect(self._filter)
        self.only_bad.toggled.connect(self._filter)

    @staticmethod
    def _item(cols, same):
        it = QTreeWidgetItem([{True: "✔ ", False: "✖ "}.get(same, "") + cols[0], *cols[1:]])
        it.setData(0, Qt.UserRole, same)
        for i, t in enumerate(cols):
            it.setToolTip(i, t)
        if same is not None:
            it.setForeground(0, QColor(C["green"] if same else C["red"]))
        return it

    def _filter(self, *_):
        q, only = self.find.text().strip().lower(), self.only_bad.isChecked()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            whole = q in top.text(0).lower()             # нашли раздел — показываем его целиком
            shown = 0
            for j in range(top.childCount()):
                c = top.child(j)
                hit = ((whole or any(q in c.text(k).lower() for k in range(3)))
                       and (not only or c.data(0, Qt.UserRole) is False))
                c.setHidden(not hit)
                shown += hit
            top.setHidden(not shown)
            top.setExpanded(bool(shown and (q or top.data(0, Qt.UserRole) is False)))


class _ViewBus(QObject):
    done = Signal(str, object)           # "thermal" / "day" / "params", результат (dict) или текст ошибки


class ViewMixin:
    """Просмотр версий и параметров без прошивки."""
    viewing = False

    def view_camera(self, what):
        if self.viewing:
            return
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Просмотр", "Идёт прошивка — дождитесь окончания или нажмите «Стоп».")
            return
        if not hasattr(self, "view_bus"):
            self.view_bus = _ViewBus()
            self.view_bus.done.connect(self._view_done)
        self.viewing = True
        self.btn_extra.setEnabled(False)
        self.btn_start.setEnabled(False)
        title = "Параметры камеры: считываю" if what == "params" else f"{FW_TITLES[what]}: считываю версию"
        self._status(title)
        self._log(title, "event")
        s, bus = self.s, self.view_bus

        def work():
            from .. import pipeline
            try:
                res = pipeline.read_params(s) if what == "params" else pipeline.check_firmware(s, what)
            except Exception as e:                       # noqa: BLE001 — сеть, камера
                res = str(e) or type(e).__name__
            try:
                bus.done.emit(what, res)
            except RuntimeError:                         # окно уже закрыто
                pass
        threading.Thread(target=work, daemon=True).start()

    def _view_done(self, what, res):
        self.viewing = False
        self.btn_extra.setEnabled(True)
        self.btn_start.setEnabled(True)
        self._status("Готов к работе")
        if what != "params":
            kind, title, text = fw_summary(what, res)
            dlg = ViewDialog(self, "Версия прошивки", kind, title, text)
        elif isinstance(res, str):
            kind, title, text = "error", "Параметры камеры: считать не удалось", res
            dlg = ViewDialog(self, "Параметры камеры", kind, title, text)
        else:
            dlg = ParamsDialog(self, res)
            (kind, title), text = dlg.verdict, f"Камера {res['serial']}"
        self._log(("✔ " if kind == "ok" else "✖ " if kind == "error" else "") + f"{title}. " + text.replace("\n", " · "),
                  kind)
        if self.s.sounds:
            play_sound({"ok": "ok", "warn": "attention", "error": "error"}[kind])
        dlg.open()
