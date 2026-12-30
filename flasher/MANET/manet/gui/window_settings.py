"""Главное окно: параметры линии, сводка, следующий номер, файлы."""

import os

from ..line import (GUI_TARGET_FIELDS, parse_blocked, free_left, load_settings, local_ips, new_batch, number_or_batch,
                    read_registry, save_settings)
from ..steps import STEP_TITLES, license_candidates, load_msconf, resolve
from .common import theme


class SettingsMixin:
    """Главное окно: параметры линии, сводка, следующий номер, файлы."""

    # ---- настройки ----
    def collect(self):
        # поля, которых нет в окне (калибровка, частота, порты…), — свежие из файла: правка файла
        # подхватывается без перезапуска окна
        fresh, _ = load_settings()
        for k, v in vars(fresh).items():
            if k not in GUI_TARGET_FIELDS:
                setattr(self.t, k, v)
        t, gui = self.t, self.gui
        t.license_files = [self.lic_row.value()] if self.lic_row.value() else []
        t.msconf = self.ms_row.value()
        t.license_force = self.lic_force.isChecked()
        t.license_source = self.lic_source.currentData()
        t.lic_host = self.lic_host.text().strip()
        t.lic_user = self.lic_user.text().strip()
        t.lic_password = self.lic_pass.text()
        t.lic_dir = self.lic_dir.text().strip() or "manet_licenses"
        t.site_enabled = self.site_on.isChecked()
        t.site_url = self.site_url.text().strip()
        t.site_key = self.site_key.text().strip()
        t.site_operator = self.operator or t.site_operator
        t.label_print_enabled = self.label_print.isChecked()
        t.label_feed_mm = self.label_feed.value()
        self.btn_print.setEnabled(t.label_print_enabled)
        gui["range_from"], gui["range_to"] = self.r_from.value(), self.r_to.value()
        gui["continuous"] = self.continuous.isChecked()
        gui["steps"] = {s: cb.isChecked() for s, cb in self.step_boxes.items()}
        try:
            save_settings(t, gui, only=GUI_TARGET_FIELDS)
        except OSError as e:
            self._log(f"Настройки не сохранены: {e}", "warn")
        self._show_profile()

    def open_settings(self):
        self.settings_dlg.show()
        self.settings_dlg.raise_()
        self.settings_dlg.activateWindow()

    def close_settings(self):
        if self.settings_dlg.isVisible():
            self.settings_dlg.hide()
        self.collect()
        self.refresh_summary()
        self._refresh_ready()                     # готовность — после закрытия окна настроек

    # ---- готовность перед стартом ----
    def _ready_items(self):
        """Диапазон (обязательно) и файлы лицензий (предупреждение: модуль с полной лицензией пройдёт и без них)."""
        prefix = self.prefix.text().strip().rstrip(".")
        lo, hi = self.r_from.value(), self.r_to.value()
        rng_ok, rng_tip = True, f"{prefix}.{lo}–{hi}" if prefix else "сеть модулей придёт с сайта при запуске"
        try:
            blocked = parse_blocked(self.blocked.text())
        except ValueError as e:
            rng_ok, rng_tip, blocked = False, f"Запрещённые номера: {e}", set()
        if lo > hi:
            rng_ok, rng_tip = False, "Начало диапазона больше конца"
        elif self.next_num.value() and self.next_num.value() in blocked:
            rng_ok, rng_tip = False, f"Следующий номер {self.next_num.value()} в списке запрещённых"
        elif prefix and getattr(self, "_next_number", None) is None:
            rng_ok, rng_tip = False, "В диапазоне нет разрешённых номеров — измените диапазон"
        items = [{"text": "Диапазон", "ok": rng_ok, "fix": self.open_settings, "tip": rng_tip}]
        if self.gui["steps"].get("license", True):
            server = self.lic_source.currentData() == "server"
            try:
                n = len(license_candidates([self.t.lic_cache] if server else self.t.license_files, ""))
            except OSError:
                n = 0
            tip = (f"Лицензий: {n}" + (" (копия с сервера)" if server else "")) if n else (
                "Копия с сервера пуста — скачается при запуске потока" if server else
                "В папке лицензий нет файлов .dat: модуль со стоковой лицензией остановится на этапе «Лицензия»")
            items.append({"text": "Лицензии", "ok": bool(n), "required": False, "fix": self.open_settings,
                          "tip": tip})
        return items

    def _refresh_ready(self):
        ready = getattr(self, "ready", None)
        running = bool(self.worker and self.worker.isRunning())
        ok = True
        if ready is not None:
            ok = ready.set_items(self._ready_items())
            ready.setVisible(not running)
        self.btn_start.setEnabled(ok and not running)
        return ok

    def refresh_summary(self):
        """Короткая сводка настроек в шапке главного окна (сами настройки — в окне «Настройки»)."""
        prefix = self.prefix.text().strip().rstrip(".")
        n = getattr(self, "_next_number", None)
        src = "с сайта" if self.lic_source.currentData() == "server" else "из папки"
        ms = os.path.basename(self.t.msconf) if self.t.msconf else "—"
        steps_off = [STEP_TITLES[s].split(" (")[0] for s, cb in self.step_boxes.items() if not cb.isChecked()]
        txt = (f"Диапазон {prefix}.{self.r_from.value()}–{self.r_to.value()} · следующий: "
               + (f"{prefix}.{n}" if n else "нет свободных") + f" · лицензии {src} · .msconf: {ms}")
        if steps_off:
            txt += " · выключено: " + ", ".join(steps_off)
        self.summary.setText(txt)
        chip = getattr(self, "range_chip", None)
        if chip is not None:                      # активный диапазон — чипом в шапке
            chip.setText(f"Диапазон {prefix}.{self.r_from.value()}–{self.r_to.value()}")
            chip.setToolTip(("Следующий номер: " + (f"{prefix}.{n}" if n else "нет свободных") if prefix else
                             "Сеть модулей ещё не известна: придёт с сайта при запуске потока")
                            + "\nМеняется в «Настройки» или в «Профиле модулей связи» на сайте")
            theme.set_state(chip, "tone", "ok" if (prefix and n) else "warn")

    def refresh_next(self):
        prefix = self.prefix.text().strip().rstrip(".")
        lo, hi = self.r_from.value(), self.r_to.value()
        if not prefix:
            self.range_info.setText("Нет профиля с сайта: сеть модулей и запрещённые номера придут при запуске потока")
            self._next_number = None
            return
        if lo > hi:
            self.range_info.setText("Внимание: начало диапазона больше конца")
            return
        rows = read_registry()
        mine = local_ips()
        try:
            blocked = parse_blocked(self.blocked.text())
        except ValueError as e:
            self.range_info.setText(f"Внимание: {e}")
            return
        n, batch = number_or_batch("-", lo, hi, rows, prefix, mine, blocked)
        left = free_left(lo, hi, rows, prefix, mine, blocked)
        pc = [ip for ip in mine if ip.startswith(prefix + ".")]
        txt = (f"{prefix}.{lo} … {prefix}.{hi} · свободно {left} · следующий: "
               + (f"{prefix}.{n} (node{n})" if n else "НЕТ — диапазон исчерпан"))
        if batch is not None:
            txt += "\nномера кончились — со следующего модуля сама начнётся новая партия"
        if pc:
            txt += f"\nадрес компьютера {', '.join(pc)} пропускается"
        if not pc:
            txt += f"\nВнимание: у компьютера нет адреса в сети {prefix}.x — после смены IP модуль будет недоступен"
        self.range_info.setText(txt)
        self._next_number = n
        if hasattr(self, "summary"):
            self.refresh_summary()

    def refresh_files(self):
        server = self.lic_source.currentData() == "server"
        dirs = [self.t.lic_cache] if server else [self.lic_row.value()]
        info = self.srv_info if server else self.lic_row.info
        try:
            candidates = license_candidates(dirs, "")
            if candidates:
                message = f"лицензий: {len(candidates)}"
                missing = sum(entry[1] is None for entry in candidates)
                if missing:
                    message += f" ({missing} без таблицы серийников)"
            elif server:
                message = "пусто — нажмите «Обновить с сервера»"
            else:
                message = "Внимание: файлов .dat не найдено"
            info.setText("скачанная копия: " + message if server else message)
        except OSError as e:
            info.setText(f"Внимание: {e}")
        ms = resolve(self.ms_row.value())
        if not ms:
            self.ms_row.info.setText("не указан — этап импорта упадёт")
        elif not os.path.isfile(ms):
            self.ms_row.info.setText("Внимание: файл не найден")
        else:
            try:
                js = load_msconf(ms)
                up = js["uniformityParam"]
                self.ms_row.info.setText(f"версия {js.get('version', '').strip()}, сеть {up.get('meshName', '?')}, "
                                         f"{len(up)} параметров")
            except Exception as e:                # noqa: BLE001
                self.ms_row.info.setText(f"Внимание: {e}")

    def new_batch(self):
        """Кнопка «Новая партия»: журнал прошитых — в архив, номера диапазона освобождаются."""
        from PySide6.QtWidgets import QMessageBox
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.warning(self, "Новая партия", "Идёт прошивка — начать новую партию можно после остановки.")
            return
        rows = read_registry()
        if not rows:
            QMessageBox.information(self, "Новая партия", "Журнал прошитых модулей пуст — все номера и так свободны.")
            return
        ok = QMessageBox.question(
            self, "Новая партия",
            f"В журнале {len(rows)} прошитых модулей. Начать новую партию?\n\n"
            "Журнал уйдёт в архив (папка «Партии» рядом с ним), все номера диапазона снова станут свободны "
            "и пойдут с начала.\n\nДелайте это, только если модули прошлой партии уже не работают в этой сети: "
            "иначе у двух модулей может оказаться одинаковый IP.") == QMessageBox.Yes
        if not ok:
            return
        try:
            dest = new_batch()
        except OSError as e:
            QMessageBox.warning(self, "Новая партия", f"Журнал не перенесён: {e}")
            return
        self._log(f"Новая партия: журнал прошитых модулей ({len(rows)} шт.) перенесён в архив {dest}", "event")
        self.refresh_next()

    def _open(self, path):
        if not os.path.exists(path):
            if path.endswith(".txt"):
                self._log("Прошитых модулей пока нет", "info")
                return
            os.makedirs(path, exist_ok=True)
        os.startfile(path)                        # noqa: S606 (Windows)
