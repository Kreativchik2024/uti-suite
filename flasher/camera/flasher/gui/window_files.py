"""Главное окно: файлы прошивки, профиль с сайта, сохранение настроек."""

from PySide6.QtWidgets import QMessageBox

from ..settings import STEP_TITLES
from .common import busy_while, set_tone, theme
from .workers import ProfileThread


class FilesMixin:
    """Главное окно: файлы прошивки, профиль с сайта, сохранение настроек."""

    # ---------- действия ----------
    def _fill_start_from(self):
        """Список «Начать с»: «С начала» + включённые этапы (выбор сохраняется, если этап остался)."""
        cur = self.start_from.currentData() if self.start_from.count() else None
        self.start_from.blockSignals(True)
        self.start_from.clear()
        self.start_from.addItem("С начала", None)
        for st in self.s.enabled_steps():
            self.start_from.addItem(STEP_TITLES[st], st)
        self.start_from.setCurrentIndex(max(0, self.start_from.findData(cur)))
        self.start_from.blockSignals(False)
        self._mark_start_from()

    def _show_profile_files(self):
        """Строки файлов: свой файл (выбор оператора) + файл с сайта, если он задан профилем камер."""
        for field, step in self._profile.FILES.items():
            row = self.rows[step]
            row.set_path(self._profile.local_value(self.s, field))
            row.set_site(getattr(self.s, field) if self._profile.overridden(self.s, field) else "")
        server = bool(getattr(self.s, "profile_from_site", True))
        miss = self.s.missing_params()
        tip = ""
        if not self.s.site_enabled:
            text = "Сайт учёта выключен в настройках — параметров прошивки нет, прошивка невозможна."
        elif miss:
            # коротко и янтарём (прошивать нельзя, но это поправимо); список параметров — в подсказке
            text = ("Нет параметров прошивки с сайта: заполните «Профиль камер» и нажмите «Обновить с сервера»")
            tip = "Не хватает параметров:\n• " + "\n• ".join(miss)
        elif not server:
            text = "Свои файлы этого ПК; " + (self._profile.describe(self.s) or "параметры — с сайта")
        else:
            text = self._profile.describe(self.s) or "Профиль с сайта ещё не скачан."
        self.profile_info.setText(text)
        self.profile_info.setToolTip(tip or self.profile_info.text())
        warn = not self.s.site_enabled or bool(miss)
        set_tone(self.profile_info, "warn" if warn else "")
        self._show_src_chip(server, miss)
        if hasattr(self, "_refresh_ready"):
            self._refresh_ready()

    def _show_src_chip(self, server, miss):
        """Чип в шапке: откуда файлы прошивки (сервер — с датой профиля / свои) и есть ли параметры."""
        chip = getattr(self, "src_chip", None)
        if chip is None:
            return
        prof = self.s.__dict__.get("_profile") or {}
        upd = (prof.get("updated_at") or "")[:16]
        when = f"{upd[8:10]}.{upd[5:7]}" if len(upd) >= 10 else ""          # коротко: шапка узкая на 14"
        if not self.s.site_enabled or miss:
            text, tone = "Нет параметров", "err"
        elif server:
            text, tone = ("Сервер · " + when) if when else "Сервер: не скачан", "ok" if when else "warn"
        else:
            text, tone = "Свои файлы", "warn"
        chip.setText(text)
        chip.setToolTip((self._profile.describe(self.s) or "Профиль камер с сайта не скачан")
                        + "\nИсточник меняется в блоке «Файлы прошивки»")
        theme.set_state(chip, "tone", tone)

    def _mark_start_from(self):
        """«Начать с» не с первого этапа — янтарём: легко забыть, что первая камера пройдёт не все этапы."""
        theme.set_state(self.start_from, "tone", "warn" if self.start_from.currentIndex() > 0 else "")
        if hasattr(self, "ready") and not (self.worker and self.worker.isRunning()):
            self._refresh_ready()                    # файлы проверяются для этапов с выбранного

    def _fw_source_changed(self):
        if self.worker and self.worker.isRunning():       # посреди прошивки не переключаем
            self.fw_source.blockSignals(True)
            self.fw_source.setCurrentIndex(1 if self.s.profile_from_site else 0)
            self.fw_source.blockSignals(False)
            return
        to_server = self.fw_source.currentData() == "server"
        if not to_server and getattr(self.s, "profile_from_site", True):
            # с сервера на свои — только осознанно: прошивки и конфигурация с сайта перестанут применяться
            box = QMessageBox(QMessageBox.Question, "Файлы прошивки",
                              "Перейти на свои файлы этого ПК?\n\nПрошивки и конфигурация из «Профиля камер» "
                              "на сайте применяться не будут (параметры прошивки — по-прежнему с сайта).",
                              QMessageBox.Yes | QMessageBox.No, self)
            box.button(QMessageBox.Yes).setText("Перейти на свои")
            box.button(QMessageBox.No).setText("Оставить с сервера")
            box.setDefaultButton(QMessageBox.No)
            box.exec()
            if box.clickedButton() is not box.button(QMessageBox.Yes):
                self.fw_source.blockSignals(True)
                self.fw_source.setCurrentIndex(1)
                self.fw_source.blockSignals(False)
                return
        self.s.profile_from_site = to_server
        self._apply_profile()
        self._save()
        who = f" (оператор: {', '.join(self.operator)})" if getattr(self, "operator", None) else ""
        self._log("Файлы прошивки: " + ("с сервера" if to_server else "свои файлы этого ПК — переключено вручную")
                  + who, "event" if to_server else "warn")
        self.start_profile()

    def _apply_profile(self, prof=None):
        self._profile.apply(self.s, prof)
        self._show_profile_files()
        self._fill_start_from()

    def start_profile(self, manual=False):
        if not self.s.site_enabled or (self.profiler and self.profiler.isRunning()):   # параметры — всегда с сайта
            if manual and not self.s.site_enabled:
                QMessageBox.information(self, "Профиль камер", "Сайт учёта выключен в настройках.")
            return
        if manual:
            self.profile_failed = False              # ошибку при ручном обновлении — показать снова
            self.profile_info.setText("Загрузка профиля с сайта…")
            self.profile_info.setToolTip(self.profile_info.text())
        self.profiler = ProfileThread(self.s, self.bridge)
        self.profiler.done.connect(self._profile_done)
        if manual:                               # ручное обновление — окно показывает, что ждёт сайт
            busy_while(self, self.profiler)
        self.profiler.start()

    def _profile_done(self, ok, text, prof):
        if not ok:
            if not self.profile_failed:              # об ошибке — один раз, до восстановления
                self._log(f"Профиль камер: сайт недоступен ({text}) — работает последняя копия", "warn")
            self.profile_failed = True
            self._show_profile_files()
            self.profile_info.setText(self.profile_info.text() + f" Сайт недоступен: {text}")
            self.profile_info.setToolTip(self.profile_info.text())
            return
        was = self._profile.describe(self.s)
        self.profile_failed = False
        if self.worker and self.worker.isRunning():  # файлы не меняем посреди прошивки
            self.profile_pending = prof
            if text:
                self._log(f"Профиль камер: {text} — применится после текущей прошивки", "event")
            return
        self._apply_profile(prof)
        now = self._profile.describe(self.s)
        if text or now != was:
            self._log(now or "Профиль камер на сайте пуст — работают свои файлы и настройки", "ok")

    def _files_changed(self):
        self._profile.set_local(self.s, "day_fw", self.rows["upgrade"].path)
        self._profile.set_local(self.s, "day_cfg", self.rows["config"].path)
        self._profile.set_local(self.s, "thermal_fw", self.rows["thermal"].path)
        for key, row in self.rows.items():
            self.s.steps[key] = row.enabled.isChecked()
            row.refresh()
        self._fill_start_from()
        self._save()
        if not (self.worker and self.worker.isRunning()):
            self._refresh_ready()

    def _save(self):
        try:
            self.s.save()
        except OSError as e:
            self._log(f"Не удалось сохранить настройки: {e}", "warn")
