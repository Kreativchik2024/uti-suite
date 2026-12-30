"""«Несколько модулей»: найти все модули в сети, проверить по очереди, показать сводную таблицу.

Галочка «Ждать следующие» — поток: подключили другой модуль, он проверился сам (уже проверенные S/N не повторяются).
Настройки не меняются; модуль перезагружается, только если не видит другие узлы (как при обычной проверке).
Брак на сайт сам не уходит: строка → «Повторить» или «Внести брак на сайт…».
"""

import csv
import os
import threading
import time

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .. import busy_hook, netscan
from .. import site as site_api
from .. import verdict as vd
from ..api import Node, NodeError
from ..steps import Context, check
from .common import C, sound, theme, uw

COLUMNS = ["Модуль", "IP", "S/N", "Итог", "Что не так", "Раньше на сайте"]
PAUSE = 3.0                                          # секунд между поисками в потоке
COLORS = {"ok": "green", "fix": "amber", "bad": "red", "warn": "amber", "err": "amber"}


class BatchWorker(QThread):
    status = Signal(str)
    row = Signal(object)                             # {"ip", "sn", "name", "kind", "reasons", "seen"}; kind None — идёт

    def __init__(self, t, nets=(), known=(), ips=None, keep=False, find=None, checker=None):
        """ips — проверить только эти адреса (повтор); keep — ждать следующие модули, пока не нажат «Стоп»."""
        super().__init__()
        self.t, self.nets, self.known, self.ips, self.keep = t, list(nets), list(known), ips, keep
        self.stop = threading.Event()
        self.find = find or (lambda: netscan.find_modules(self.nets, self.known))
        self.checker = checker or (lambda ip: check(Context(self.t, None, ip, lambda m, k="info": self.status.emit(
            f"{ip}: {m}"), self.stop.is_set), relink=True))
        self.site_ok = bool(t.site_enabled)

    def run(self):
        busy_hook.enter()
        try:
            self._loop()
        except Exception as e:                       # noqa: BLE001 — сеть: показать и закончить
            self.status.emit(f"Поиск не удался: {e}")
        finally:
            busy_hook.leave()

    def _loop(self):
        done, total = set(), 0
        while not self.stop.is_set():
            if self.ips is not None:
                for ip in self.ips:
                    netscan.route(ip)
                ips = self.ips
            else:
                self.status.emit("Ищу модули: все сети и карты стенда, до 30 секунд…")
                ips = [ip for ip, _lbl in self.find().found]
            for n, ip in enumerate(ips, 1):
                if self.stop.is_set():
                    return
                sn = self._sn(ip)
                if sn and sn in done:
                    continue
                self.status.emit(f"Проверяю {ip} ({n} из {len(ips)})…")
                if self._one(ip, sn):
                    done.add(sn)
                    total += 1
            if not self.keep or self.ips is not None:
                self.status.emit(f"Готово. Проверено модулей: {total}" if ips else
                                 "Модули не найдены — проверьте питание и кабель")
                return
            self.status.emit(f"Проверено модулей: {total}. Подключите следующий — он проверится сам")
            self.stop.wait(PAUSE)

    @staticmethod
    def _sn(ip):
        try:
            return str(Node(ip).device_info().get("deviceSn") or "")
        except NodeError:
            return ""

    def _one(self, ip, sn):
        """Проверить модуль; False — проверка остановлена (результата нет)."""
        item = {"ip": ip, "sn": sn, "name": "", "kind": None, "reasons": [], "seen": ("", "")}
        self.row.emit(dict(item))
        try:
            rows = self.checker(ip)
        except Exception as e:                       # noqa: BLE001 — модуль отключили посреди проверки
            rows = str(e)
        if self.stop.is_set():
            self.row.emit(dict(item, kind="err", reasons=[("проверка", "остановлена")]))
            return False
        v = vd.verdict(rows)
        got, name = vd.info(rows)
        item.update(sn=got or sn, name=name, kind=v.kind, reasons=v.reasons)
        if self.site_ok and item["sn"]:
            try:
                item["seen"] = vd.seen_text(site_api.Site(self.t, timeout=4).seen(item["sn"]))
            except site_api.SiteError as e:
                self.site_ok = not e.offline         # сайта нет — не ждать его на каждом модуле
        self.row.emit(item)
        return bool(item["sn"])


class BatchDialog(QDialog):
    def __init__(self, win):
        """win — окно раздела: настройки, известные адреса, отправка брака (SiteMixin.send_defect)."""
        super().__init__(win)
        self.win, self.t = win, win.t
        self.items = []                              # строки таблицы по порядку
        self.worker = None
        self.setWindowTitle("Проверка нескольких модулей")
        self.setWindowModality(Qt.WindowModal)       # прошивка и проверка одновременно не нужны
        v = QVBoxLayout(self)
        v.setContentsMargins(*[theme.S["lg"]] * 4)
        v.setSpacing(theme.S["md"])
        top = QHBoxLayout()
        top.setSpacing(theme.S["sm"])
        self.chips = {k: uw.chip("", None, large=True) for k in ("ok", "bad", "other")}
        for c in self.chips.values():
            top.addWidget(c)
        top.addStretch(1)
        self.keep = QCheckBox("Ждать следующие")
        self.keep.setToolTip("Поток: подключили другой модуль — он проверится сам. Закончить — «Стоп»")
        top.addWidget(self.keep)
        self.btn_go = QPushButton("Найти и проверить")
        self.btn_go.setObjectName("start")
        self.btn_go.setMinimumHeight(40)
        self.btn_go.clicked.connect(self.toggle)
        top.addWidget(self.btn_go)
        v.addLayout(top)
        self.status = QLabel("Подключите модули и нажмите «Найти и проверить». Настройки не меняются.")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setWordWrap(True)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeToContents)
        for c in (4, 5):
            h.setSectionResizeMode(c, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.Interactive)
        self.table.setColumnWidth(2, 190)
        self.table.itemSelectionChanged.connect(self._sync)
        v.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.setSpacing(theme.S["sm"])
        self.btn_retry = QPushButton("Повторить")
        self.btn_retry.setToolTip("Ещё раз проверить выбранные строки; ничего не выбрано — все, кроме годных")
        self.btn_retry.clicked.connect(self.retry)
        self.btn_site = QPushButton("Внести брак на сайт…")
        self.btn_site.setToolTip("Записать выбранный модуль во вкладку «Модуль связи» с кодом неисправности")
        self.btn_site.clicked.connect(self.to_site)
        self.btn_csv = QPushButton("Сохранить CSV…")
        self.btn_csv.clicked.connect(self.save_csv)
        close = QPushButton("Закрыть")
        close.clicked.connect(self.close)
        for b in (self.btn_retry, self.btn_site):
            row.addWidget(b)
        row.addStretch(1)
        for b in (self.btn_csv, close):
            row.addWidget(b)
        v.addLayout(row)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        g = win.window().geometry()
        self.resize(min(1180, g.width() - 40), min(680, g.height() - 40))
        self._sync()

    # ---- ход проверки ----
    def running(self):
        return bool(self.worker and self.worker.isRunning())

    def toggle(self):
        if self.running():
            self.worker.stop.set()
            self.status.setText("Останавливаю после текущего запроса…")
            self.btn_go.setEnabled(False)
            return
        nets = [netscan.net24(self.t.factory_ip) if self.t.factory_ip else None, self.t.net_prefix]
        self._run(BatchWorker(self.t, nets, self.win._known_ips(), keep=self.keep.isChecked()))

    def _run(self, worker):
        self.worker = worker
        worker.status.connect(self.status.setText)
        worker.row.connect(self.put)
        worker.finished.connect(self._sync)
        worker.start()
        self._sync()

    def put(self, item):
        """Новая строка или обновление: тот же S/N, а у ещё не прочитанного — тот же IP."""
        i = next((n for n, it in enumerate(self.items)
                  if (item["sn"] and it["sn"] == item["sn"]) or (it["ip"] == item["ip"] and not (it["sn"] and item["sn"]))), None)
        if i is None:
            i = len(self.items)
            self.items.append(item)
            self.table.insertRow(i)
        else:
            self.items[i] = dict(item, name=item["name"] or self.items[i]["name"], sent=self.items[i].get("sent"))
        self._fill(i)
        if item["kind"]:
            (sound.ok if item["kind"] == "ok" else sound.error)()
            if item["kind"] == "ok":
                self.win.count_check(True, item["sn"])
        self.table.scrollToItem(self.table.item(i, 0))
        self._sync()

    def _fill(self, i):
        it = self.items[i]
        kind = it["kind"]
        result = vd.TITLES[kind] if kind else "проверяется…"
        vals = [it["name"] or "—", it["ip"], it["sn"] or "—", result, vd.reason_text(it["reasons"]),
                "внесён как брак" if it.get("sent") else it["seen"][0]]
        for c, text in enumerate(vals):
            cell = QTableWidgetItem(text)
            cell.setToolTip(text)
            if c == 3:
                f = cell.font()
                f.setBold(True)
                cell.setFont(f)
                cell.setForeground(QColor(C[COLORS[kind]] if kind else C["cyan"]))
            elif c == 5 and it["seen"][1] == "warn":
                cell.setForeground(QColor(C["amber"]))
            self.table.setItem(i, c, cell)

    def counts(self):
        kinds = [it["kind"] for it in self.items if it["kind"]]
        return kinds.count("ok"), kinds.count("bad"), len(kinds) - kinds.count("ok") - kinds.count("bad")

    def _sync(self):
        run = self.running()
        ok, bad, other = self.counts()
        for key, text, n, tone in (("ok", "Годен", ok, "ok"), ("bad", "Брак", bad, "err"), ("other", "Доработать", other, "warn")):
            self.chips[key].setText(f"{text}: {n}")
            theme.set_state(self.chips[key], "tone", tone if n else "")
        self.btn_go.setText("■  Стоп" if run else "Найти и проверить")
        self.btn_go.setEnabled(True)
        self.keep.setEnabled(not run)
        self.btn_retry.setEnabled(not run and bool(self._to_retry()))
        one = self._selected()
        self.btn_site.setEnabled(not run and len(one) == 1 and bool(self.items[one[0]]["sn"])
                                 and self.items[one[0]]["kind"] not in (None, "ok") and self.t.site_enabled)
        self.btn_csv.setEnabled(bool(self.items))

    # ---- действия со строками ----
    def _selected(self):
        return sorted({x.row() for x in self.table.selectedIndexes()})

    def _to_retry(self):
        sel = self._selected()
        return [self.items[i]["ip"] for i in sel] if sel else [it["ip"] for it in self.items if it["kind"] != "ok"]

    def retry(self):
        ips = list(dict.fromkeys(self._to_retry()))
        if ips and not self.running():
            self._run(BatchWorker(self.t, ips=ips))

    def to_site(self):
        i = self._selected()[0]
        it = self.items[i]
        if self.win.send_defect(it["sn"], it["ip"], it["reasons"], parent=self):
            it["sent"] = True
            self._fill(i)

    def save_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить таблицу", os.path.join(
            os.path.expanduser("~"), "Desktop", f"Проверка модулей {time.strftime('%d.%m.%Y %H-%M')}.csv"),
            "Таблица Excel (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(COLUMNS)
                for r in range(self.table.rowCount()):
                    w.writerow([self.table.item(r, c).text() for c in range(len(COLUMNS))])
        except OSError as e:
            QMessageBox.warning(self, self.windowTitle(), f"Файл не записан:\n{e}")

    def closeEvent(self, ev):
        if self.running():
            if QMessageBox.question(self, self.windowTitle(), "Проверка ещё идёт. Остановить и закрыть?") != QMessageBox.Yes:
                ev.ignore()
                return
            self.worker.stop.set()
            with theme.wait_cursor():
                if not self.worker.wait(20000):
                    ev.ignore()                      # модуль перезагружается — поток закончит сам, окно пока живёт
                    self.status.setText("Останавливаю — модуль ещё отвечает, закройте окно через несколько секунд")
                    return
        ev.accept()

    def reject(self):                                # Esc — как «Закрыть»: с вопросом, если идёт проверка
        self.close()
