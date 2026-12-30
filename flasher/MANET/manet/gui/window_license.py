"""Главное окно: профиль модулей и лицензии."""

from PySide6.QtWidgets import QFileDialog, QMessageBox

from ..steps import license_candidates, resolve
from .common import set_tone


class LicenseMixin:
    """Главное окно: профиль модулей и лицензии."""

    def _show_profile(self):
        """Параметры прошивки — только из профиля сайта (последняя копия): в t/gui и в поля окна.
        Поля только для просмотра; нет профиля — поля пустые, прошивка не запускается."""
        from .. import profile
        server = self.lic_source.currentData() == "server"
        prof = profile.apply(self.t, self.gui)
        for name, val in (("prefix", self.t.net_prefix), ("factory", self.t.factory_ip),
                          ("blocked", self.gui.get("blocked"))):
            w = getattr(self, name)
            val = "" if val is None else str(val)
            if w.text() != val:
                w.blockSignals(True)
                w.setText(val)
                w.blockSignals(False)
        for name, val in (("topo_wait", self.t.topology_wait), ("topo_reboots", self.t.topology_reboots),
                          ("topo_first", self.t.topology_first_wait), ("power_hold", self.t.test_power_hold)):
            getattr(self, name).setValue(int(val or 0))
        if prof and self.t.msconf:
            self.ms_row.edit.setText(self.t.msconf.replace("\\", "/"))
        tip = ("задаётся на сайте: «Профиль модулей связи»" if prof else
               "нет профиля с сайта — параметры придут при запуске потока (нужна связь с сайтом)")
        for name in self.PROFILE_WIDGETS:
            w = getattr(self, name)
            if name == "ms_row":
                w.setEnabled(not prof and not (self.worker and self.worker.isRunning()))
            else:
                w.setEnabled(False)
            w.setToolTip(tip)
        if server:
            self.srv_info.setText(profile.describe(profile.cached(self.t)) + " · " + self._lic_copy_text())

    def _lic_copy_text(self):
        try:
            c = license_candidates([self.t.lic_cache], "")
        except OSError:
            c = []
        return f"лицензий в копии: {len(c)}" if c else "лицензий в копии нет — «Обновить с сервера»"

    # ---- хранилище лицензий модулей ----
    def _lic_source_changed(self):
        server = self.lic_source.currentData() == "server"
        self.lic_row.setVisible(not server)
        self.srv_box.setVisible(server)
        self.refresh_files()
        if hasattr(self, "power_hold"):
            self._show_profile()

    def lic_download(self):
        self.collect()
        t = self.t
        self._log(f"Лицензии: скачиваю с {t.lic_host + '/' + t.lic_dir if t.lic_host else t.site_url}…", "event")
        self.btn_lic_down.setEnabled(False)
        from ..licstore import download
        from .. import profile

        def both():
            res = download(t, t.lic_cache)
            try:
                profile.download(t)
            except Exception as e:                # noqa: BLE001 — профиль не обязателен для лицензий
                return res + (f"профиль не скачан: {e}",)
            return res + ("",)
        self._site_run(both, self._lic_downloaded)

    def _lic_downloaded(self, res):
        self.btn_lic_down.setEnabled(True)
        if isinstance(res, Exception):
            self._log(f"Лицензии: сервер недоступен — {res}", "error")
        else:
            got, gone, total, perr = res
            self._log(f"Лицензии с сервера: {total} файлов, обновлено {got}, удалено {gone}", "ok")
            if perr:
                self._log(f"Профиль: {perr}", "warn")
            else:
                from .. import profile
                self._log(profile.describe(profile.cached(self.t)).capitalize(), "ok")
        self.refresh_files()
        self.collect()

    def lic_upload(self):
        self.collect()
        src = QFileDialog.getExistingDirectory(self, "Папка с лицензиями для сервера",
                                               resolve(self.lic_row.value()) or "")
        if not src:
            return
        from ..licstore import _local_list, upload
        n = len(_local_list(src))
        if not n:
            QMessageBox.warning(self, "Выложить", "В папке нет файлов .dat / .xlsx")
            return
        if QMessageBox.question(self, "Выложить на сервер",
                                f"Загрузить {n} файлов (.dat, .xlsx) из\n{src}\nна {self.t.lic_host}/{self.t.lic_dir}?\n\n"
                                "Совпадающие файлы не перезаписываются, на сервере ничего не удаляется.") \
                != QMessageBox.Yes:
            return
        t = self.t
        self._log(f"Лицензии: выкладываю {src} на сервер…", "event")
        self._site_run(lambda: upload(t, src), self._lic_uploaded)

    def _lic_uploaded(self, res):
        if isinstance(res, Exception):
            self._log(f"Лицензии: не выложено — {res}", "error")
            return
        put, _, total = res
        self._log(f"Лицензии: на сервер загружено {put} из {total} (остальные уже были)", "ok")
        self.lic_download()

    # ---- лицензия ----
    def _license_ok(self):
        """Перед каждым стартом: ключ мог истечь, пока программа открыта."""
        from ..lic import MODULE, LicenseError, check_manet
        try:
            lic = check_manet()
        except LicenseError:
            from utilic.qt import ensure_license
            lic = ensure_license(self, MODULE)
            if not lic:
                self._log("Лицензия: нет разрешения на этом компьютере — прошивка не запущена", "error")
                return False
        self._show_license(lic)
        return True

    def _show_license(self, lic=None):
        from ..lic import LicenseError, check_manet
        try:
            lic = lic or check_manet()
            left = lic.days_left()
            self.lbl_license.setText(f"Лицензия до {lic.until:%d.%m.%Y}")
            set_tone(self.lbl_license, "warn" if left <= 7 else "muted")
            self.lbl_license.setToolTip(lic.describe())
        except LicenseError as e:
            self.lbl_license.setText("Лицензия: нет")
            set_tone(self.lbl_license, "err")
            self.lbl_license.setToolTip(str(e))
