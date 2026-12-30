"""Главное окно: запуск линии, ход прошивки, журнал, индикатор связи."""

import time

from PySide6.QtWidgets import QMessageBox

from .. import site as site_api
from ..api import SOURCES
from ..line import parse_blocked, read_registry, Stopper
from ..steps import STEP_TITLES, license_candidates, node_ip
from .common import ask_stop, fmt_time, label, notify, set_tone, sound, taskbar, uw
from .workers import Pinger, Worker


class RunMixin:
    """Главное окно: запуск линии, ход прошивки, журнал, индикатор связи."""

    # ---- поток ----
    def start(self):
        self.collect()
        if not self._license_ok():
            return
        if self.gui["range_from"] > self.gui["range_to"]:
            QMessageBox.warning(self, "Диапазон", "Начало диапазона больше конца")
            return
        try:
            bad = parse_blocked(self.gui.get("blocked") or "") & {self.next_num.value()}
        except ValueError as e:
            QMessageBox.warning(self, "Запрещённые номера", str(e))
            return
        if bad:
            QMessageBox.warning(self, "Следующий номер", f"Номер {self.next_num.value()} в списке запрещённых")
            return
        if self.gui["steps"].get("license", True) and self.t.license_source != "server":
            if not license_candidates(self.t.license_files, ""):
                if QMessageBox.question(self, "Лицензии", "Файлов лицензии не найдено. Продолжить без них?\n"
                                        "(модуль со стоковой лицензией остановится на этапе «Лицензия»)") \
                        != QMessageBox.Yes:
                    return
        if self.t.site_enabled and not self.operator:
            self.login_operator()
            if not self.operator:
                if QMessageBox.question(self, "Оператор", "Оператор не вошёл — прошитые модули НЕ будут записаны "
                                        "на сайт. Продолжить без записи?") != QMessageBox.Yes:
                    return
        if hasattr(self, "station_guard") and not self.station_guard():
            return
        self.stop = Stopper()
        SOURCES.clear()                           # путь к модулю от прошлой проверки линии не мешает
        self._show_err_card(False)
        self.result.hide()
        n = self.next_num.value() or None
        self.worker = Worker(self.t, self.gui, self.bridge, self.stop, n)
        self.worker.finished.connect(self._line_done)
        self._set_running(True)
        self.t_start = time.time()
        self._log(f"Старт: диапазон {self.t.net_prefix}.{self.gui['range_from']}…{self.gui['range_to']}"
                  + (f", первый номер {n}" if n else ""), "event")
        set_tone(self.status, "busy")
        set_tone(self.cur_title, "idle")
        self._last_ok = None
        taskbar.busy(self)                        # ждём модуль — бегущая полоса на панели задач
        self.worker.start()

    def request_stop(self):
        # модуль в середине этапа — спросить («Нет» по умолчанию); ждём модуль — останавливаем сразу
        if self.stop and not self.stop() and not ask_stop(
                self, self.t_module is not None,
                "Модуль в середине прошивки. Остановить после текущего действия?\n"
                "Модуль останется недопрошитым — его нужно будет прошить заново."):
            return
        if self.stop:
            self.stop.set()
            self._show_err_card(False)                  # карточка ошибки: ответ «stop» уходит потоку здесь
            self.bridge.answer("stop")
            self.status.setText("Останавливаю после текущего действия…")
            self.btn_stop.setEnabled(False)

    def _line_done(self):
        self._set_running(False)
        self._show_err_card(False)                      # поток закончился — ответ на ошибку уже не нужен
        if self._last_ok is not False:            # последняя ошибка остаётся красной на панели задач
            taskbar.clear(self)
        if self.status.property("tone") == "busy":
            set_tone(self.status, "idle")
        self.t_module = None
        self.refresh_next()
        self.next_num.setValue(0)

    def _set_running(self, on):
        self.btn_start.setEnabled(not on)
        if not on:
            self._refresh_ready()
        elif getattr(self, "ready", None) is not None:
            self.ready.hide()
        self.btn_stop.setEnabled(on)
        self.btn_fix.setEnabled(not on)
        self.btn_batch_check.setEnabled(not on)
        for w in [self.prefix, self.blocked, self.r_from, self.r_to, self.next_num, self.factory, self.lic_row, self.ms_row,
                  self.lic_force, self.lic_source, self.srv_box, self.continuous, self.topo_wait, self.topo_reboots, self.topo_first,
                  self.site_on, self.site_url, self.site_key, self.btn_login,
                  self.power_hold] + list(self.step_boxes.values()):
            w.setEnabled(not on)
        if not on:
            self._show_profile()                  # поля профиля с сайта остаются заблокированными

    def _started(self, number, sn, ip):
        self._run_number = number
        self.cur_title.setText(f"node{number}  ·  {ip}")
        self.cur_sn.setText(f"S/N {sn}")
        set_tone(self.cur_sn, "")                              # как обычно, пока идёт прошивка
        self.dev_caption.setText(label("device_no", "Устройство №{n}").format(n=self.ok_count + self.err_count + 1))
        self._show_err_card(False)
        self.last_sn = sn
        self.cur_ip = self.t.factory_ip
        self.ask_seen(sn, lambda *_: None)                     # «уже был на проверке» — строкой в журнал
        self.t_module = time.time()
        self.next_num.setValue(0)
        set_tone(self.cur_title, "busy")
        set_tone(self.status, "busy")
        taskbar.progress(self, 0)

    def _stage_progress(self, _step, _state):
        """Прогресс модуля на панели задач: доля пройденных этапов."""
        if self.t_module is None:
            return
        rows = list(self.stage_rows.values())
        done = sum(1 for r in rows if getattr(r, "state", "") in ("done", "skip"))
        if any(getattr(r, "state", "") == "error" for r in rows):
            taskbar.error(self)
        else:
            taskbar.progress(self, 100 * done // max(1, len(rows)))

    def _finished(self, number, sn, ok, sec, err):
        self.cur_sn.setText(f"S/N {sn}")
        set_tone(self.cur_sn, "ok" if ok else "err")          # S/N итога — цветом (шрифт — общий моно, QSS)
        self._last_ok = ok
        set_tone(self.cur_title, "ok" if ok else "err")
        set_tone(self.status, "ok" if ok else "err")
        if ok:
            taskbar.progress(self, 100)
        else:
            taskbar.error(self)
        if ok:
            self.ok_count += 1
            self.durations.append(sec)
            _count("manet_flash", sec, serial=sn)
            self._log(f"[OK] node{number} прошит и настроен за {fmt_time(sec)} · S/N {sn}", "ok")
            self.status.setText(f"[OK] node{number} готов. Отключите его и подключите следующий модуль")
            self.cur_ip = node_ip(self.t, number)
            self._print_label(sn, self.cur_ip, auto=True)
        else:
            self.err_count += 1
            _count("manet_flash", sec, ok=False, serial=sn)
            self._log(f"[ошибка] node{number}: {err}", "error")
            self.status.setText(f"[ошибка] node{number}: {err}\nОтключите модуль и подключите следующий")
        self.strip.set_counts(self.ok_count, self.err_count)
        self.strip.set_time("device", sec)
        if self.durations:
            self.strip.set_time("avg", sum(self.durations) / len(self.durations))
        self.t_module = None
        self.refresh_next()
        if ok and self.t.site_enabled and self.operator:
            site_api.enqueue(site_api.make_item([self.operator], sn, node_ip(self.t, number), node=number))
            self.flush_site(quiet=True)
        elif ok and self.t.site_enabled:
            self._log("Сайт: оператор не вошёл — модуль на сайт не записан", "warn")
        notify(self, ok)                          # звук итога и мигание кнопки на панели задач

    def _ask(self, number, step, error):
        """Ошибка этапа: карточка в окне (не модальное окно). Поток ждёт ответа, как раньше (Bridge.answer):
        «Повторить этап» (Enter) / «Следующее устройство» (пропустить модуль). Остановить линию — только
        кнопкой «Стоп» (с подтверждением); Esc ничего не решает."""
        notify(self, False)
        taskbar.error(self)
        set_tone(self.status, "err")
        self._show_err_card(True)
        self._asked = (number, step, str(error))
        btn = getattr(self, "btn_defect", None)
        if btn is not None:
            btn.setVisible(bool(self.t.site_enabled and self.last_sn))
        from uti.workflow import advice
        self.err_card.show_error(f"node{number}, этап «{STEP_TITLES.get(step, step)}»: {error}",
                                 advice(error, "Проверьте кабель и питание модуля, затем нажмите «Повторить этап»."))

    def _show_err_card(self, on):
        """Карточка ошибки; на низком экране она встаёт на место журнала (окно не растёт по высоте)."""
        self._asking = on                         # поток ждёт ответа с карточки
        self.err_card.setVisible(on)
        self._log_card.setVisible(not (on and getattr(self, "_low", False)))

    def _defect_from_card(self):
        """«Внести брак на сайт…» с карточки ошибки: запись с кодом неисправности, затем следующий модуль.
        Отменили окно — карточка ждёт решения дальше."""
        if not getattr(self, "_asking", False):
            return
        number, step, error = self._asked
        if self.send_defect(self.last_sn, None, [(f"этап «{STEP_TITLES.get(step, step)}»", error)], node=number):
            self._answer_card("skip")

    def _answer_card(self, answer):
        """Ответ потоку с карточки ошибки (retry | skip)."""
        if not getattr(self, "_asking", False):  # ответ уже дан (повторное нажатие / Enter)
            return
        self._show_err_card(False)
        self.bridge.answer(answer)
        if answer == "retry":
            set_tone(self.status, "busy")
            self._stage_progress("", "")

    def _far_state(self):
        """Режим «издалека»: то же, что строка состояния и этапы в окне. Карточка ошибки ждёт решения —
        asking (режим выключается сам, решение — в обычном окне)."""
        tone = self.cur_title.property("tone")
        running = bool(self.worker and self.worker.isRunning())
        if tone == "ok":
            d = uw.far_state("ok", hint="Отключите модуль и подключите следующий")
        elif tone == "err":
            d = uw.far_state("err", reason=self.status.text().split("\n")[0].replace("[ошибка] ", ""))
        elif self.t_module is not None:
            rows = list(self.stage_rows.items())
            active = next((STEP_TITLES.get(k, k) for k, r in rows if getattr(r, "state", "") == "active"), "")
            done = sum(1 for _k, r in rows if getattr(r, "state", "") in ("done", "skip"))
            d = uw.far_state("busy", active, 100 * done // max(1, len(rows)), hint=self.cur_title.text())
        else:
            d = uw.far_state("wait", hint="" if running else "Нажмите «Старт»")
        d["asking"] = bool(getattr(self, "_asking", False))
        ready = getattr(self, "ready", None)
        if ready is not None and not ready.ready:
            d["btn_hint"] = "Не готово: " + ", ".join(ready.missing())
        return d

    def _log(self, msg, kind="info"):
        """Строка журнала (общий LogView); этапы и итоги модуля — заголовками."""
        head = next((h for h in self.LOG_HEADINGS if msg.startswith(h[0])), None)
        if head:
            self.log_view.add(msg, head[1], heading=True)
        else:
            self.log_view.add(msg, kind)

    def _tick(self):
        if self.t_module:
            self.strip.set_time("device", time.time() - self.t_module)
        if self.t_start and self.worker and self.worker.isRunning():
            self.strip.set_time("session", time.time() - self.t_start)

    def _ip_candidates(self):
        """Где может быть модуль, по приоритету: текущий адрес, адрес прошиваемого узла (после этапа «Сеть»
        модуль уже там), заводской, последние из журнала."""
        cands = [self.cur_ip]
        num = getattr(self, "_run_number", None)
        if num and self.worker and self.worker.isRunning():
            cands.append(node_ip(self.t, num))
        cands.append(self.factory.text().strip() or self.t.factory_ip)
        try:
            cands += [r.get("IP") for r in reversed(read_registry()[-3:])]
        except Exception:                            # noqa: BLE001 — журнал недоступен: без него
            pass
        return cands

    def _ip_name(self, ip):
        """Подпись адреса: заводской / nodeN."""
        if ip == (self.factory.text().strip() or self.t.factory_ip):
            return "заводской"
        pre = f"{self.t.net_prefix}."
        if ip.startswith(pre) and ip[len(pre):].isdigit():
            return f"node{ip[len(pre):]}"
        return ""

    def _ping(self):
        if self._pinger and self._pinger.isRunning():
            return
        self._pinger = Pinger(self._ip_candidates())
        self._pinger.result.connect(self._online)
        self._pinger.start()

    def _online(self, ip):
        ok = bool(ip)
        if ok:
            name = self._ip_name(ip)
            self.lbl_online.setText(f"● {ip}" + (f" · {name}" if name else ""))
            self.lbl_online.setToolTip(f"Модуль отвечает по адресу {ip}")
        else:
            self.lbl_online.setText("○ нет связи")
            self.lbl_online.setToolTip("Модуль не отвечает ни по одному адресу: " + ", ".join(
                dict.fromkeys(filter(None, self._ip_candidates()))))
        set_tone(self.lbl_online, "ok" if ok else "")
        if not (self.worker and self.worker.isRunning()):
            # что делать («Нажмите «Старт»…») — в строке статуса ниже, здесь только состояние
            self.set_indicator("present" if ok else "idle", "Модуль подключён" if ok else "Модуль не подключён")

    def set_indicator(self, state, text):
        tone, icon = self.STATE_LOOK.get(state, self.STATE_LOOK["idle"])
        self.indicator.setText(icon + text)
        set_tone(self.indicator, tone)
        self._ind_state = state

    def _on_state(self, state, text):
        prev = getattr(self, "_ind_state", None)
        self.set_indicator(state, text)
        if state == "detected" and prev != "detected":
            sound.connected()


def ask_answer(clicked, retry, skip, stop):
    """Ответ потоку по нажатой кнопке окна ошибки. Стоп — только явная кнопка «Стоп»; всё остальное
    (Esc, крестик, неизвестная кнопка) — «Повторить этап»."""
    if clicked is not None and clicked is stop:
        return "stop"
    if clicked is not None and clicked is skip:
        return "skip"
    return "retry"


def _count(key, seconds=None, ok=True, serial=None):
    """Общий счётчик операций УТИ Флешера и учёт дня (ok=False — ошибка, только в учёт дня)."""
    try:
        from uti import counters
        if ok:
            counters.add(key, seconds=seconds, operator=None, serial=serial)
        else:
            counters.fail(key, seconds=seconds, serial=serial)
    except Exception:                                    # noqa: BLE001 — нет пакета uti / ошибка записи
        pass
