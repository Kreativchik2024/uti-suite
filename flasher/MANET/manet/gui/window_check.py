"""Главное окно: поиск модуля, проверка и исправление настроек."""

import os
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox

from .. import netscan
from .. import verdict as vd
from ..api import Node
from ..line import data_dir, read_registry
from .common import busy_while, notify
from .dialogs import AskIpDialog
from .workers import CheckWorker, FixWorker, SiteThread


class CheckMixin:
    """Главное окно: поиск модуля, проверка и исправление настроек."""

    # ---- кнопки ----
    def _known_ips(self):
        """Где модуль был раньше: текущий, заводской, последние из журнала."""
        ips = [self.cur_ip, self.t.factory_ip] + [r.get("IP") for r in reversed(read_registry()[-5:])]
        return list(dict.fromkeys(filter(None, ips)))

    def _guess_ip(self):
        """Адрес для подстановки: первый отвечающий из известных (опрос разом — окно не ждёт каждый по секунде)."""
        ips = self._known_ips()
        if not ips:
            return ""
        with ThreadPoolExecutor(len(ips)) as ex:
            alive = list(ex.map(lambda ip: Node(ip).alive(0.8), ips))
        return next((ip for ip, ok in zip(ips, alive) if ok), self.t.factory_ip or "")

    def _pick_ip(self, cb):
        """Спросить адрес модуля. cb(ip) — с адресом (строка) или None (отмена/не найден).
        Выбор: ввести IP вручную или «IP неизвестен» → поиск по сети (manet/netscan.py)."""
        dlg = AskIpDialog(self._guess_ip(), self)
        if dlg.exec() != QDialog.Accepted:
            cb(None)
            return
        self._check_buttons(False)
        if dlg.auto():
            self._log("Поиск модуля: все подсети и все сетевые карты стенда — до 30 c…", "event")
            nets = [netscan.net24(self.t.factory_ip) if self.t.factory_ip else None, self.t.net_prefix]
            known, extra = self._known_ips(), dlg.extra_net()
            self._disc = SiteThread(lambda: netscan.find_modules(nets, known, extra))
            self._disc.done.connect(lambda res: self._scan_done(res, cb))
        else:                                     # адрес известен — найти карту ПК, через которую он отвечает
            ip = dlg.ip()
            self._disc = SiteThread(lambda: netscan.route(ip))
            self._disc.done.connect(lambda res: self._route_done(res, ip, cb))
        busy_while(self, self._disc)
        self._disc.start()

    def _route_done(self, res, ip, cb):
        self._check_buttons(True)
        if res is not True:
            self._log(f"{ip or 'адрес не указан'}: модуль связи не отвечает. Если адрес другой — нажмите кнопку ещё раз "
                      "и выберите «IP неизвестен»", "error")
            self.show_verdict(ip, vd.make("err", [("связь", "модуль не отвечает — проверьте питание и кабель")]))
            return
        cb(ip)

    def _scan_done(self, res, cb):
        self._check_buttons(True)
        if isinstance(res, Exception):
            self._log(f"поиск не удался: {res}", "error")
            cb(None)
            return
        for pre in res.unreachable:
            self._log(f"сеть {pre}.x не проверена: у этого ПК нет в ней адреса — добавьте его сетевой карте, "
                      f"например {pre}.250", "warn")
        nets = ", ".join(f"{n}.x" for n in res.nets) or "нет подходящих сетей"
        self._log(f"проверены сети: {nets}", "info")
        res = res.found
        if not res:
            self._log("модуль связи не найден — проверьте питание и кабель; в другой сети — укажите её в окне поиска", "warn")
            QMessageBox.information(self, "Поиск модуля", f"Модуль связи не найден.\n\nПроверены сети: {nets}\n\n"
                                    "Проверьте питание и кабель. Если модуль в другой сети, укажите её в окне поиска: "
                                    "у ПК должен быть адрес в этой сети.")
            cb(None)
            return
        if len(res) == 1:
            self._log(f"найден модуль: {res[0][1]}", "ok")
            cb(res[0][0])
            return
        labels = [lbl for _, lbl in res]
        self._log(f"найдено модулей: {len(res)}", "ok")
        label, ok = QInputDialog.getItem(self, "Выбор модуля", "Найдено несколько — выберите:", labels, 0, False)
        cb(res[labels.index(label)][0] if ok else None)

    # ---- проверка одной кнопкой: проверить → итог на всё окно → исправить / повторить / внести брак ----
    # 2026-12-07: отдельной ветки «только проверить» (check_module) больше нет — кнопка одна, «Проверить модуль»
    def fix_module(self):
        if hasattr(self, "station_guard") and not self.station_guard(exclusive=True):
            return
        self.collect()
        self._pick_ip(self._do_fix)

    def recheck(self, ip):
        """«Повторить проверку»: заново найти карту ПК, через которую модуль отвечает, и проверить."""
        if hasattr(self, "station_guard") and not self.station_guard(exclusive=True):
            return
        self._check_buttons(False)
        self._disc = SiteThread(lambda: netscan.route(ip))
        self._disc.done.connect(lambda res: self._route_done(res, ip, self._do_fix))
        busy_while(self, self._disc)
        self._disc.start()

    def _check_buttons(self, on):
        on = on and (self.worker is None or not self.worker.isRunning())
        for b in (self.btn_fix, getattr(self, "btn_batch_check", None)):
            if b is not None:
                b.setEnabled(on)

    def _do_fix(self, ip):
        if not ip:
            return
        if hasattr(self, "station_guard") and not self.station_guard(exclusive=True):
            self._check_buttons(True)
            return
        self.result.hide()
        self._log(f"Проверка {ip}: настройки не меняются; не видно других узлов — модуль перезагрузится…", "event")
        self._check_buttons(False)
        self._fw_check = CheckWorker(self.t, ip)
        self._fw_check.line.connect(self._log)
        self._fw_check.done.connect(lambda rows, ip=ip: self._checked(ip, rows))
        busy_while(self, self._fw_check)
        self._fw_check.start()

    def _checked(self, ip, rows):
        self._check_buttons(True)
        v = vd.verdict(rows)
        if v.kind == "err":
            self._log(f"не удалось: {rows}", "error")
        else:
            self.last_sn, name = vd.info(rows)
            self.cur_ip = ip
            self.cur_sn.setText(f"S/N {self.last_sn}")
            self.cur_title.setText(f"{name}  ·  {ip}")
            for row, ok, detail in rows:
                mark, kind = ("✔", "ok") if ok else (("✘", "error") if ok is False else ("·", "info"))
                self._log(f"{mark} {row}: {detail}", kind)
        self.show_verdict(ip, v)

    def show_verdict(self, ip, v):
        """Итог на всё окно. Брак на сайт сам не уходит: сначала «Повторить» — при повторе чаще всего всё проходит."""
        ok = v.kind == "ok"
        if ok:
            self.count_check(True, self.last_sn)
        retry = ("Повторить проверку", lambda: self.recheck(ip))
        site = [("Внести брак на сайт…", lambda: self._defect(ip, v))] \
            if self.t.site_enabled and self.last_sn and v.kind != "err" else []
        buttons = {"ok": [("Проверить следующий", self.fix_module)],
                   "fix": [("Исправить настройки", lambda: self._start_fix(ip)), retry] + site,
                   "err": [retry]}.get(v.kind, [retry] + site)
        hint = {"bad": ["Проверьте, что второй модуль стенда включён, и повторите: при повторе чаще всего всё проходит."]
                }.get(v.kind, [])
        reasons = [vd.plain(n, d) for n, d in v.reasons]
        who = ip if v.kind == "err" else f"{self.cur_title.text()}\nS/N {self.last_sn}"
        self._log(f"Итог: {v.title}" + (f" — {vd.reason_text(v.reasons)}" if v.reasons else ""),
                  "ok" if ok else ("error" if v.kind == "bad" else "warn"))
        self.result.show_result(v.tone, v.title, who, reasons + hint, buttons)
        notify(self, ok)
        if v.kind != "err":
            self.ask_seen(self.last_sn, lambda text, tone: self.result.isVisible() and self.result.set_note(text, tone))

    def _defect(self, ip, v):
        if self.send_defect(self.last_sn, ip, v.reasons):
            self.count_check(False)
        else:                                     # передумали — вернуть итог с выбором
            self.result.show()
            self.result.raise_()

    def _start_fix(self, ip):
        if hasattr(self, "station_guard") and not self.station_guard(exclusive=True):
            return
        self._check_buttons(False)
        self._fw = FixWorker(self.t, ip, os.path.join(data_dir(), "logs"))
        self._fw.line.connect(self._log)
        self._fw.done.connect(lambda res, ip=ip: self._fix_done(res, ip))
        busy_while(self, self._fw)
        self._fw.start()

    def _fix_done(self, res, ip):
        self._check_buttons(True)
        if isinstance(res, str):
            self._log(f"Исправление прервано: {res}", "error")
            self.show_verdict(ip, vd.make("err", [("исправление прервано", res)]))
            return
        changes, left, rep, ip = res
        self.cur_ip = ip
        self.cur_title.setText(ip)                # имя и адрес могли смениться при исправлении
        self._log(f"Отчёт об исправлении: {rep}", "info")
        why = {c[1]: c[4] for c in changes if c[4]}
        self.show_verdict(ip, vd.verdict([(n, False, why.get(n) or LEFT.get(n, "всё ещё не совпадает")) for n in left]))

    # ---- несколько модулей ----
    def batch_check(self):
        if hasattr(self, "station_guard") and not self.station_guard(exclusive=True):
            return
        from .batch import BatchDialog
        self.collect()
        BatchDialog(self).exec()

    @staticmethod
    def count_check(ok, sn=None):
        """Счётчик смены: годен — «проверено», внесён брак — ошибка. Повторы не считаются."""
        _count("manet_check", ok, sn)


LEFT = {vd.LINK: "БРАК: других узлов не видно"}


def _count(key, ok=True, serial=None):
    """Общий счётчик операций УТИ Флешера (главное окно); раздел, запущенный отдельно, не считает."""
    try:
        from uti import counters
        if ok:
            counters.add(key, serial=serial)
        else:
            counters.fail(key, serial=serial)
    except Exception:                                    # noqa: BLE001 — нет пакета uti / ошибка записи
        pass
