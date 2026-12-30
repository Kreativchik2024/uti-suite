"""Главное окно: S/N и печать наклейки."""

from PySide6.QtGui import QGuiApplication

from .common import busy_while
from .workers import LabelWorker


class LabelMixin:
    """Главное окно: S/N и печать наклейки."""

    def copy_sn(self):
        if self.last_sn:
            QGuiApplication.clipboard().setText(self.last_sn)
            self._log(f"S/N {self.last_sn} скопирован", "info")
        else:
            self._log("S/N ещё не прочитан — нажмите «Проверить модуль»", "warn")

    def print_label(self):
        """Ручная печать наклейки текущего/последнего модуля (кнопка «Печать наклейки»)."""
        if not self.last_sn:
            self._log("S/N ещё не прочитан — печатать нечего", "warn")
            return
        self._print_label(self.last_sn, self.cur_ip or self.factory.text().strip(), auto=False)

    def _print_label(self, sn, ip, auto):
        if not self.t.label_print_enabled:
            if not auto:
                self._log("Печать наклеек выключена в настройках", "warn")
            return
        if self._label_worker and self._label_worker.isRunning():
            self._log("Печать наклейки уже идёт — подождите", "warn")
            return
        self._log(f"Печать наклейки: S/N {sn}, IP {ip}", "info")
        self._label_worker = LabelWorker(sn, ip, self.t.label_feed_mm, self.t.label_freq)
        self._label_worker.done.connect(self._label_done)
        busy_while(self, self._label_worker)
        self._label_worker.start()

    def _label_done(self, sn, ip, ok, err):
        if ok:
            self._log(f"Наклейка напечатана: S/N {sn}, IP {ip}", "ok")
        else:
            self._log(f"⚠ Наклейка не напечатана ({err}) — модуль прошит, напечатайте кнопкой «Печать наклейки»", "warn")
