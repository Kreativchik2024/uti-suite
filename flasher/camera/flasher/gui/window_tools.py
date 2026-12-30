"""Главное окно: настройки, обучение, оценка снимков, реестр, журналы, ридер."""

import os
from datetime import datetime

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from .. import learn
from ..pipeline import PASSPORT_REGISTRY
from .common import dark_titlebar, fit_on_screen
from .dialogs import SettingsDialog
from .registry import save_registry_file
from .review import ReviewDialog
from .training import TrainingDialog


class ToolsMixin:
    """Главное окно: настройки, обучение, оценка снимков, реестр, журналы, ридер."""

    def open_settings(self):
        d = SettingsDialog(self.s, self)
        dark_titlebar(d)
        if d.exec():
            previous_days = self.s.archive_days
            d.apply()
            if previous_days != self.s.archive_days:
                self._archive_stop.set()
                self._archive_after = 0.0
                if self.s.archive_days:
                    self._archive_timer.start()
                else:
                    self._archive_timer.stop()
            if not (self.worker and self.worker.isRunning()):
                self._apply_profile()                # включили / выключили «с сайта»
                self.start_profile()
            self._fill_start_from()
            self._save()
            self._log("Настройки сохранены", "event")
            self._show_operator()
            self._ping()
        self._refresh_ready()                        # готовность — после закрытия окна настроек

    def open_learning(self):
        d = TrainingDialog(self.s, self, busy=bool(self.worker and self.worker.isRunning()))
        dark_titlebar(d)
        d.exec()

    # ---------- оценка снимков оператором ----------
    def _on_review(self, req):
        d = ReviewDialog(req, self)
        dark_titlebar(d)
        self.review_dlg = d
        d.finished.connect(lambda _: self._review_done(d))
        d.show()
        d.raise_()
        d.activateWindow()
        QApplication.alert(self)

    def _review_done(self, d):
        if self.review_dlg is d:
            self.review_dlg = None
        self.bridge.review_decide(d.answer or "stop")

    def save_registry(self):
        """Скачать «Прошитые камеры.txt»: как есть (.txt) или таблицей для Excel (.csv)."""
        src = os.path.join(self.s.logs_dir(), PASSPORT_REGISTRY)
        if not os.path.exists(src):
            QMessageBox.information(self, "Прошитые камеры", "Список пока пуст — ещё ни одна камера не прошита.")
            return
        start = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        name = f"Прошитые камеры {datetime.now():%d.%m.%Y}"
        path, flt = QFileDialog.getSaveFileName(self, "Сохранить список прошитых камер",
                                                os.path.join(start, name + ".txt"),
                                                "Текст (*.txt);;Таблица Excel (*.csv)")
        if not path:
            return
        try:
            with open(src, encoding="utf-8-sig", errors="replace") as f:
                text = f.read()
        except OSError as e:
            QMessageBox.warning(self, "Прошитые камеры", f"Не удалось прочитать список: {e}")
            return
        csv_mode = path.lower().endswith(".csv") or "csv" in flt
        if csv_mode and not path.lower().endswith(".csv"):
            path = os.path.splitext(path)[0] + ".csv"
        saved, why = save_registry_file(text, path, csv_mode)
        if not saved:
            QMessageBox.warning(self, "Прошитые камеры", f"Не удалось сохранить никуда: {why}")
            return
        note = ""
        if os.path.normcase(saved) != os.path.normcase(path):
            note = (f"\n\nВ выбранное место записать нельзя ({why}),\n"
                    f"поэтому список сохранён сюда.")
            path = saved
        n = max(0, len([ln for ln in text.splitlines() if ln.strip()]) - 1)
        self._log(f"Список прошитых камер ({n} шт.) сохранён: {path}", "ok")
        box = QMessageBox(QMessageBox.Information, "Прошитые камеры",
                          f"Сохранено камер: {n}\n{path}{note}\n\nОткрыть папку?", QMessageBox.Yes | QMessageBox.No, self)
        dark_titlebar(box)
        if box.exec() == QMessageBox.Yes:
            os.startfile(os.path.dirname(path))

    def clean_logs(self):
        from PySide6.QtWidgets import QInputDialog
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "Очистка журналов", "Дождитесь окончания прошивки.")
            return
        days, ok = QInputDialog.getInt(self, "Очистка журналов",
                                       "Удалить снимки сессий старше (дней):", 7, 1, 3650)
        if not ok:
            return
        lr = learn.get(self.s.dataset_dir())
        files, size, skipped = lr.cleanable_logs(self.s.logs_dir(), days)
        extra = (f"\n\nСессий с НЕразмеченными снимками пропущено: {skipped} — "
                 f"сначала разметьте их в «Обучении»." if skipped else "")
        if not files:
            QMessageBox.information(self, "Очистка журналов", f"Удалять нечего.{extra}")
            return
        box = QMessageBox(QMessageBox.Question, "Очистка журналов",
                          f"Удалить {len(files)} снимков ({size / 2 ** 20:.0f} МБ) из сессий старше {days} дн.?\n"
                          f"Журналы событий и паспорта камер останутся, копии размеченных снимков —\n"
                          f"в папке обучения и на сервере.{extra}", QMessageBox.Yes | QMessageBox.No, self)
        dark_titlebar(box)
        if box.exec() != QMessageBox.Yes:
            return
        done = 0
        for f in files:
            try:
                os.remove(f)
                done += 1
            except OSError:
                pass
        self._log(f"Очистка журналов: удалено снимков {done} ({size / 2 ** 20:.0f} МБ)", "ok")
        QMessageBox.information(self, "Очистка журналов", f"Удалено снимков: {done}.")

    def open_logs(self):
        path = self.s.logs_dir()
        os.makedirs(path, exist_ok=True)
        os.startfile(path)

    def open_reader(self):
        """Считыватель — окно этой же программы с общими настройками."""
        from ..reader import ReaderWindow
        if self.reader is None:
            self.reader = ReaderWindow(self.s, flasher=self)
            dark_titlebar(self.reader)
        if self.reader.isMinimized():
            self.reader.showNormal()
        # положение и размер — как при прошлом закрытии (uti/geometry), если окно помещается на свой монитор;
        # иначе каждый раз — целиком на экране флешера (ноутбук 14": иначе низ окна за краем экрана)
        geo = _geometry()
        if geo is not None and not getattr(self.reader, "_geometry_keeper", None):
            geo.remember(self.reader, "camera_reader")
        if self.reader.isVisible() or geo is None or not geo.restore(self.reader, "camera_reader"):
            fit_on_screen(self.reader, self, 1060, 780)
            self.reader.show()
            fit_on_screen(self.reader, self, 1060, 780)      # после show() известна рамка Windows — уточнить
        else:
            self.reader.show()
        self.reader.raise_()
        self.reader.activateWindow()


def _geometry():
    """uti/geometry (запоминание окон) — None, если оболочка старая."""
    try:
        from uti import geometry
        return geometry
    except ImportError:
        return None
