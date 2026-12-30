"""Главное окно: запуск линии, ход прошивки, журнал, счётчики, связь с камерой."""

import time

from PySide6.QtWidgets import QMessageBox

from ..pipeline import validate_files
from ..settings import STEP_TITLES
from .common import ask_stop, fmt_time, label, notify, set_tone, taskbar, uw
from .workers import FLASHED_IP, Pinger, Worker


class RunMixin:
    """Главное окно: запуск линии, ход прошивки, журнал, счётчики, связь с камерой."""

    def start(self, start_step=False, continuous=None, only=None, expected_serial=None):
        """start_step / continuous не заданы — из окна («Начать с», «На поток»).
        only — отдельная прошивка (["thermal"] — ночник, ["upgrade"] — дневная, ["config"] — параметры): одна камера."""
        if self.worker and self.worker.isRunning():
            if only or start_step is not False:
                QMessageBox.information(self, "Прошивка", "Идёт прошивка — дождитесь окончания или нажмите «Стоп».")
            return False
        if self.viewing:                            # меню «Отдельно»: идёт чтение версии или параметров
            QMessageBox.information(self, "Прошивка", "Считываются данные камеры — повторите через несколько секунд.")
            return False
        if only:
            errs = validate_files(self.s, None, only)
            if errs:
                QMessageBox.warning(self, "Прошивка", "\n".join(errs))
                return False
        if self.s.site_enabled and not self.operator and not self.login_operator():
            if QMessageBox.question(self, "Оператор",
                                    "Оператор не вошёл — прошитые камеры НЕ будут записаны на сайт.\n"
                                    "Прошивать без записи на сайт?") != QMessageBox.Yes:
                return False
        if hasattr(self, "station_guard") and not self.station_guard():
            return False
        self._files_changed()
        self._archive_stop.set()
        self.stop.clear()
        for it in self.stage_items.values():
            it.set("pending")
        if self.session_t0 is None:
            self.session_t0 = time.time()
        self.ring.color_ok = None
        from_window = start_step is False
        if from_window:
            start_step = self.start_from.currentData()
        if continuous is None:
            continuous = self.continuous.isChecked()
        settings = self.s
        if expected_serial:
            from copy import deepcopy
            settings = deepcopy(self.s)
            settings.steps.update(login=True, thermal=True, config=True)
        self.worker = Worker(settings, self.bridge, self.stop, continuous, start_step, only, expected_serial)
        self.worker.finished.connect(self._finished)
        self._set_running(True)
        self._last_ok = None
        self.next_hint.hide()
        taskbar.busy(self)                          # ждём камеру — бегущая полоса на панели задач
        if only:
            self._log("Отдельная прошивка: " + ", ".join(STEP_TITLES[st] for st in only), "event")
        else:
            self._log(f"Запуск с этапа «{STEP_TITLES[start_step]}»" if start_step else "Запуск", "event")
        if from_window:
            self.start_from.setCurrentIndex(0)             # выбор этапа — только для первой камеры
        self.worker.start()
        return True

    # ---------- пауза после ошибки ----------
    def _on_error(self, number, step, error, serial="", operator_defect=False, thermal_serial=""):
        from ..defects import needs_entry
        self.paused_defect = {"serial": serial, "thermal_serial": thermal_serial, "failed_step": step, "error": error}
        self.btn_error_defect.setEnabled(needs_entry(self.paused_defect, self.s.site_enabled))
        if not self.s.site_enabled:
            tooltip = "Сайт учёта выключен в настройках"
        elif not serial:
            tooltip = "Не прочитан серийный номер камеры"
        elif step == "login":
            tooltip = "Ошибка входа не считается браком"
        else:
            tooltip = f"Выбрать код неисправности для камеры {serial} и перейти к следующему устройству"
        self.btn_error_defect.setToolTip(tooltip)
        title = STEP_TITLES.get(step, step)
        dev = label("device_no", "Устройство №{n}").format(n=number)
        idx = self.err_step.findData(step)
        self.err_step.setCurrentIndex(max(idx, 0))
        from uti.workflow import advice
        self.err_card.show_error(f"{dev}, этап «{title}»: {error}", advice(error, self.err_hint))
        self.ring.color_ok = False
        self.ring.set(self.ring.pct, "Пауза — ошибка")
        self._editable(True)                 # пока пауза — можно поменять файлы и настройки
        self._set_enter_keys(True)           # Enter — «Продолжить»
        taskbar.error(self)
        notify(self, False, sound_on=False)  # мигнуть кнопкой на панели задач (звук — от конвейера)
        if not operator_defect or self.stop.is_set():
            return
        if self.btn_error_defect.isEnabled():
            self.defect_on_pause()
        else:
            self._log("Брак не оформлен: " + self.btn_error_defect.toolTip(), "warn")

    def _set_enter_keys(self, on):
        """Пауза после ошибки: Enter — «Продолжить». На низком экране журнал на время паузы уступает место
        карточке ошибки (иначе строки файлов сжимаются); после решения журнал возвращается."""
        for shortcut in getattr(self, "_enter_keys", ()):
            shortcut.setEnabled(on)
        self.log_card.setVisible(not (on and getattr(self, "_low", False)))

    def _retry(self):
        self._files_changed()                # подхватить выбранные во время паузы файлы
        self._decide("retry", self.err_step.currentData())

    def _decide(self, kind, step=None):
        self.err_card.hide()
        self._set_enter_keys(False)
        taskbar.progress(self, self.ring.pct)
        self._editable(False)
        self.ring.color_ok = None
        if kind == "retry":
            self._log(f"Продолжение с этапа «{STEP_TITLES.get(step, step)}»", "event")
        self.bridge.decide(kind, step)

    def _editable(self, on):
        self.btn_settings.setEnabled(on)
        for row in self.rows.values():
            row.pick.setEnabled(on and not row.site_path)
            row.enabled.setEnabled(on)

    def request_stop(self):
        # камера в середине этапа — подтверждение («Нет» по умолчанию); ждём камеру — сразу
        if not self.stop.is_set() and not ask_stop(
                self, self.device_t0 is not None and not self.err_card.isVisible(),
                "Камера в середине прошивки. Остановить?\nТекущая запись прошивки будет доведена до конца."):
            return
        self.err_card.hide()
        self._set_enter_keys(False)
        if self.review_dlg:
            self.review_dlg.force_close()
        self.stop.set()
        self._status("Остановка…")
        self._log("Остановка: текущая запись прошивки будет доведена до конца", "warn")
        self.btn_stop.setEnabled(False)

    def _finished(self):
        self._set_running(False)
        self.device_t0 = None
        self._set_enter_keys(False)
        if getattr(self, "_last_ok", None) is not False:   # последняя ошибка остаётся красной на панели задач
            taskbar.clear(self)
        if self.profile_pending is not None:         # профиль пришёл во время прошивки
            prof, self.profile_pending = self.profile_pending, None
            self._apply_profile(prof)
            self._log(self._profile.describe(self.s) or "Профиль камер: работают свои файлы", "ok")

    def _set_running(self, running):
        self._running = running
        self.btn_start.setEnabled(not running)
        self.btn_extra.setEnabled(not running)
        self.btn_stop.setEnabled(running)
        self.btn_settings.setEnabled(not running)
        self.start_from.setEnabled(not running)
        self.fw_source.setEnabled(not running)
        self.btn_profile.setEnabled(not running)
        for row in self.rows.values():
            row.pick.setEnabled(not running and not row.site_path)    # файл с сайта — не выбирается
            row.enabled.setEnabled(not running)
        if not running:
            self._status("Готов к работе")
        self._refresh_ready(running)              # поток ещё не запущен (start() после) — состояние явно

    # ---------- готовность перед стартом ----------
    def _ready_items(self):
        """Файлы и параметры (обязательно: без них прошивка не начнётся), оператор и связь с сайтом
        (необязательно: без них камеры не попадут на сайт сразу). Источник файлов — чип src_chip в той же строке."""
        from ..pipeline import validate_files
        try:
            errs = validate_files(self.s, self.start_from.currentData())
        except Exception as e:                   # noqa: BLE001
            errs = [str(e)]
        items = [{"text": "Файлы и параметры", "ok": not errs, "fix": self._fix_files,
                  "tip": "\n".join(errs) if errs else "Файлы прошивки, параметры и пароли камеры на месте"}]
        operator, failed = getattr(self, "operator", None), getattr(self, "profile_failed", False)
        if self.s.site_enabled:
            items.append({"text": "Оператор", "ok": bool(operator), "required": False,
                          "fix": self.login_operator,
                          "tip": ("Исполнители: " + ", ".join(operator)) if operator else
                          "Оператор не вошёл — прошитые камеры не запишутся на сайт"})
            items.append({"text": "Сайт", "ok": not failed, "required": False,
                          "fix": lambda: self.start_profile(manual=True),
                          "tip": f"Сайт учёта {self.s.site_url}: " + ("нет связи — работает последняя копия профиля, "
                                                                        "записи ждут в очереди"
                                                                        if failed else "на связи")})
        return items

    def _fix_files(self):
        """«Исправить» у файлов: пароли — окно настроек; параметры — обновить профиль с сайта; иначе — выбор
        первого недостающего файла."""
        if self.s.missing_passwords() or not self.s.site_enabled:
            self.open_settings()
        elif self.s.missing_params():
            self.start_profile(manual=True)
        else:
            from ..pipeline import validate_files
            errs = " ".join(validate_files(self.s, self.start_from.currentData()))
            for key, word in (("upgrade", "прошивки дневной"), ("config", "конфигурации"), ("thermal", "тепловизор")):
                row = self.rows[key]
                if word in errs and row.pick.isEnabled():
                    row.pick.click()
                    break
            else:
                QMessageBox.information(self, "Файлы прошивки", errs or "Файлы в порядке")
        self._refresh_ready()

    def _refresh_ready(self, running=None):
        ready = getattr(self, "ready", None)
        if ready is None:
            return True
        if running is None:
            running = getattr(self, "_running", False) or bool(self.worker and self.worker.isRunning())
        ok = ready.set_items(self._ready_items())
        ready.setVisible(not running)
        self.btn_start.setEnabled(ok and not running)
        return ok

    def _far_state(self):
        """Режим «издалека»: итог и этап — как в кольце прогресса; пауза с карточкой ошибки — asking
        (режим выключается сам: выбор этапа и решение — в обычном окне)."""
        ok = self.ring.color_ok
        if self.err_card.isVisible():
            d = uw.far_state("err", reason=self.err_card.reason.text())
        elif ok is True and self.device_t0 is None:
            d = uw.far_state("ok", hint="Отключите камеру и подключите следующую")
        elif ok is False and self.device_t0 is None:
            d = uw.far_state("err", reason=getattr(self, "_last_err", "") or "см. журнал")
        elif self.device_t0 is not None:
            d = uw.far_state("busy", self.ring.text, self.ring.pct, hint=self.dev_label.text())
        else:
            running = bool(self.worker and self.worker.isRunning())
            d = uw.far_state("wait", hint="" if running else "Нажмите «Старт»")
        d["asking"] = self.err_card.isVisible()
        if not self.ready.ready:
            d["btn_hint"] = "Не готово: " + ", ".join(self.ready.missing())
        return d

    # ---------- события конвейера ----------
    def _log(self, msg, kind="info"):
        """Строка журнала (общий LogView: время, цвет уровня, фильтр «Только события»)."""
        self.log_view.add(msg, kind)

    def _progress(self, pct, text):
        self.ring.set(pct, text or None)
        if self.device_t0 is not None and pct:
            taskbar.progress(self, pct)

    def _status(self, text):
        busy = text not in ("Готов к работе", "Остановлено")
        self.state_pill.setText(f"● {text}")
        set_tone(self.state_pill, "busy" if busy else "ok")

    def _dev_start(self, n):
        self._initial_camera_ip = self.cur_ip
        self.device_t0 = time.time()
        self.dev_label.setText(label("device_no", "Устройство №{n}").format(n=n))
        self.ring.color_ok = None
        self.ring.set(0, "Прошивка")
        self.next_hint.hide()
        taskbar.progress(self, 0)

    def _dev_done(self, n, ok, seconds, info):
        self.device_t0 = None
        # Не предупреждать о той же камере сразу после смены её IP в этом цикле.
        if info.get("serial") and self.cur_ip == FLASHED_IP:
            self._flashed_sn = info["serial"]
            self._flashed_misses = 0
        self.strip.set("device", fmt_time(seconds))
        who = ", ".join(self.operator) if self.operator else ""
        if ok:
            self.ok_count += 1
            self.durations.append(seconds)
        else:
            self.err_count += 1
            self._last_err = info.get("error", "")
            if info.get("error") != "остановлено":       # «Стоп» — не ошибка устройства
                _count("camera_flash", seconds, who, ok=False, serial=info.get("serial"))
        self.ring.color_ok = ok
        self.ring.set(100 if ok else self.ring.pct, "Готово ✔" if ok else "Ошибка ✖")
        self._last_ok = ok
        self.next_hint.show()                         # «Отключите камеру и подключите следующую»
        if ok:
            taskbar.progress(self, 100)
        else:
            taskbar.error(self)
        notify(self, ok, sound_on=False)              # мигание на панели задач; звук — от конвейера
        sn = info.get("serial", "")
        dev = label("device_no", "Устройство №{n}").format(n=n)
        self._log(f"{dev} {sn}: {'УСПЕШНО' if ok else 'ОШИБКА — ' + info.get('error', '')} "
                  f"за {fmt_time(seconds)}", "ok" if ok else "error")
        self._update_counts()
        if ok:
            _count("camera_flash", seconds, who, serial=sn)
            if info.get("thermal_fw_date"):
                _count("thermal_flash", None, who)
            try:
                self._send_to_site(info)
            except Exception as e:                       # noqa: BLE001 — сайт не должен мешать прошивке
                self._log(f"Сайт: камера {sn} не поставлена в очередь: {e}", "warn")
        else:
            self._ask_defect(info)
        if self.s.sync_via_site and self.s.sync_enabled:
            self.start_sync()

    def _update_counts(self):
        self.strip.set_counts(self.ok_count, self.err_count)
        if self.durations:
            self.strip.set("avg", fmt_time(sum(self.durations) / len(self.durations)))

    def _tick(self):
        if self.session_t0:
            self.strip.set("session", fmt_time(time.time() - self.session_t0))
        if self.device_t0:
            self.strip.set("device", fmt_time(time.time() - self.device_t0))

    # ---------- индикатор IP: актуальный адрес камеры ----------
    def _ping(self):
        if (not self.isVisible() or self.isMinimized() or self.device_t0 is not None
                or getattr(self, "viewing", False) or (self.pinger and self.pinger.isRunning())):
            return
        # первым — адрес, с которым сейчас работает программа; потом по выбранному каналу (радио/кабель)
        probe = time.monotonic() >= self._next_serial_probe
        self.pinger = Pinger([self.cur_ip, *self.s.ip_order(), FLASHED_IP],
                             self.s.admin_user if probe else None, user=self.s.admin_user)
        self.pinger.result.connect(self._ping_result)
        self.pinger.detected.connect(self._flashed_detected)
        self.pinger.start()

    def _flashed_detected(self, sn):
        if self.device_t0 is not None or not self.isVisible():
            return
        self._next_serial_probe = time.monotonic() + 6
        if sn == self._flashed_sn:
            return
        self._flashed_sn = sn
        sign = f"камера обнаружена на адресе прошитых камер {FLASHED_IP}"
        self._log(f"Камера {sn} на {FLASHED_IP}: возможно, уже прошита. "
                  + ("Проверяю историю на сайте…" if self.s.site_enabled else "Сайт учёта выключен."), "warn")
        self._check_on_site(None, sn, [sign], True)

    def _ping_result(self, alive):
        if self.device_t0 is not None or getattr(self, "viewing", False):
            return
        if FLASHED_IP in alive:
            self._flashed_misses = 0
        elif self.device_t0 is None:
            self._next_serial_probe = 0.0
            self._flashed_misses += 1
            if self._flashed_misses >= 2 and self._flashed_sn:
                self._flashed_sn = ""
        for ip in [self.cur_ip, *self.s.ip_order(), FLASHED_IP]:
            if ip in alive:
                self._show_ip(ip, True)
                return
        self._show_ip(self.cur_ip or self.s.cam_ip(), False)

    def _online(self, ip, online):
        """От конвейера: с этим адресом программа сейчас работает (сменился — сразу показать)."""
        if ip:
            self.cur_ip = ip
        self._show_ip(ip, online)

    def _show_ip(self, ip, online):
        if online:
            self.cur_ip = ip
            self.ip_pill.setText(f"● {ip}")
            set_tone(self.ip_pill, "ok")
            self.ip_pill.setToolTip(f"Камера на связи: {ip}")
        else:
            self.ip_pill.setText(f"○ нет связи · {ip}" if ip else "○ нет связи")
            set_tone(self.ip_pill, "")
            self.ip_pill.setToolTip("Камера не отвечает: " + ", ".join(dict.fromkeys([*self.s.ip_order(), FLASHED_IP])))
        self.ip_pill.setMinimumWidth(self.ip_pill.sizeHint().width())   # в узкой шапке не сжимается до «…вязи»


def _count(key, seconds=None, operator="", ok=True, serial=None):
    """Общий счётчик операций УТИ Флешера и учёт дня (ok=False — ошибка, только в учёт дня).
    operator — исполнители Камеры (пусто — вошедшие в стартовом окне), serial — номер: повтор не прибавляет «готово»."""
    try:
        from uti import counters
        if ok:
            counters.add(key, seconds=seconds, operator=operator or None, serial=serial)
        else:
            counters.fail(key, seconds=seconds, operator=operator or None, serial=serial)
    except TypeError:                                    # старая оболочка: add(key) без учёта дня
        if ok:
            try:
                counters.add(key)
            except Exception:                            # noqa: BLE001
                pass
    except Exception:                                    # noqa: BLE001 — нет пакета uti / ошибка записи
        pass
