"""Главное окно: сайт учёта — оператор, очередь отправки, поиск камеры, брак, синхронизация."""

import threading

from .. import __version__
from ..settings import STEP_TITLES
from .common import dark_titlebar
from ..defects import DefectQueue, needs_entry
from .dialogs import DefectDialog, OperatorDialog
from .site_threads import SiteFlushThread, SiteLookupThread, queue_reason, shared_login, team_label
from .workers import FLASHED_IP, SyncThread


class SiteMixin:
    """Главное окно: сайт учёта — оператор, очередь отправки, поиск камеры, брак, синхронизация."""

    def _refresh_codes(self):
        thread = getattr(self, "_codes_thread", None)
        if not self.s.site_enabled or (thread and thread.is_alive()):
            return
        self._codes_thread = threading.Thread(target=self._load_codes, daemon=True)
        self._codes_thread.start()

    def _load_codes(self):
        from .. import site
        if self.s.site_enabled:
            self.flash_codes = site.fault_codes_cached(self.s, site.FLASH_SHEET)[0]

    # ---------- сайт учёта ----------
    def _show_operator(self):
        from .. import site
        left = len(site.pending())
        text = team_label(self.operator) if self.operator else "Оператор: войти"
        if left:
            text += f"· в очереди {left}"
        self.btn_operator.setText(text)
        if hasattr(self, "ready") and not (self.worker and self.worker.isRunning()):
            self._refresh_ready()
        self.btn_operator.setToolTip("Сайт учёта выключен в настройках" if not self.s.site_enabled else
                                     f"Прошитые камеры записываются на сайт {self.s.site_url}.\n"
                                     + (f"Исполнители: {', '.join(self.operator)}\n" if self.operator else "")
                                     + "Нажмите, чтобы сменить (до 3 сотрудников).")

    def _shared_changed(self):
        """Вход/выход в стартовом окне: исполнители — вошедшие с доступом к вкладке прошивки."""
        from ..site import FLASH_SHEET
        team = shared_login()[1].team_for(FLASH_SHEET)
        self.operator = [n for n, _ in team] or None
        if not team:
            self.site_pins.clear()               # выход — ПИН забывается
        self.site_pins.update(dict(team))
        if hasattr(self, "btn_operator"):
            self._show_operator()

    def login_operator(self, *_):
        from ..site import FLASH_SHEET
        sh = shared_login()
        if sh:                                   # общий вход: кнопка в разделе — «сменить» для всех разделов
            team = sh[0].ask(self, FLASH_SHEET, force=self.sender() is getattr(self, "btn_operator", None))
            if not team:
                return False
            result, offline = team, False
        else:
            d = OperatorDialog(self.s, FLASH_SHEET, self, "Оператор прошивки")
            dark_titlebar(d)
            if not d.exec():
                return False
            result, offline = d.result, d.offline
        self.operator = [n for n, _ in result]
        self.site_pins.update(dict(result))
        self.s.site_operator = "; ".join(self.operator)
        self._save()
        self._log(f"Оператор: {', '.join(self.operator)}" + (" (сайт недоступен — ПИН проверится при отправке)"
                                                  if offline else ""), "event")
        self._show_operator()
        self.flush_site()
        self._refresh_codes()
        return True

    def flush_site(self):
        from .. import site
        if not self.s.site_enabled or not self.site_pins or (self.site_thread and self.site_thread.isRunning()):
            return
        if not site.pending():
            return
        self.site_thread = SiteFlushThread(self.s, self.site_pins)
        self.site_thread.sig_log.connect(self._log)
        self.site_thread.done.connect(self._site_done)
        self.site_thread.start()

    def _site_done(self, sent, left):
        msg = queue_reason(self.site_thread.report if self.site_thread else {}, left)
        if msg and msg != getattr(self, "_queue_msg", None):  # раз в минуту не повторяем одно и то же
            self._log(msg, "warn")
        self._queue_msg = msg
        self._show_operator()

    def _check_on_site(self, number, sn, signs=(), likely=False):
        """Камера подключена и номер прочитан: признаки с камеры + есть ли она на сайте среди прошитых
        (сайт — в фоне). Похоже, что уже прошита, — предупреждение."""
        if not sn:
            return
        if number is not None and getattr(self, "_initial_camera_ip", "") == FLASHED_IP:
            if self._flashed_sn == sn:
                return
            self._flashed_sn = sn
            signs = [f"камера на адресе прошитых камер {FLASHED_IP}", *signs]
            likely = True
        if sn in self.cam_signs:
            return
        self.cam_signs[sn] = (list(signs), bool(likely), number is None)
        lookup = getattr(getattr(self, "bridge", None), "lookup_result", None)
        if number is not None and lookup and lookup[0] == sn:
            self.bridge.lookup_result = None
            self._site_lookup_done(sn, lookup[1])
            return
        if not self.s.site_enabled:
            self._site_lookup_done(sn, None)
            return
        t = SiteLookupThread(self.s, sn)
        t.done.connect(self._site_lookup_done)
        t.finished.connect(lambda t=t: self.lookups.remove(t) if t in self.lookups else None)
        self.lookups.append(t)
        t.start()

    def _site_lookup_done(self, sn, chain):
        """chain — записи сайта по камере, текст ошибки связи или None (сайт выключен)."""
        from ..site import FLASH_SHEET
        signs, likely, passive = self.cam_signs.pop(sn, ([], False, False))
        if passive and self._flashed_sn != sn:
            return
        reasons = []
        confirmed = False
        if isinstance(chain, str):
            reasons.append(f"не удалось проверить дату на сайте ({chain})")
        elif chain is not None:
            done = [c for c in chain if c.get("sheet") == FLASH_SHEET and not c.get("fault_code")]
            if done:
                last = max(done, key=lambda row: (row.get("date") or "", row.get("id") or 0))
                when = ".".join(reversed((last.get("date") or "").split("-"))) or "не указана"
                who = ", ".join(last.get("workers") or []) or "—"
                more = f", записей о прошивке: {len(done)}" if len(done) > 1 else ""
                reasons.append(f"Последняя прошивка по данным сайта: {when}, исполнитель: {who}{more}")
                confirmed = likely = True
            else:
                reasons.append("на сайте нет записи об успешной прошивке")
        else:
            reasons.append("сайт учёта выключен — дата неизвестна")
        if not likely:
            if chain is not None:
                self._log(f"Камера {sn}: {reasons[-1]}", "warn" if isinstance(chain, str) else "info")
            return
        reasons += signs
        title = "Камера уже прошита" if confirmed else "Камера, вероятно, уже прошита"
        self._log(f"{title}. S/N: {sn}. " + "; ".join(reasons), "warn")

    def _send_to_site(self, info):
        """Камера прошита — в очередь сайта и отправка в фоне."""
        from .. import site
        sn = info.get("serial", "")
        if not self.s.site_enabled or not sn or not (
                info.get("day_fw_date") or info.get("thermal_fw_date") or info.get("repair_checked")):
            return
        if not self.operator:
            self._log(f"Камера {sn} не записана на сайт: оператор не вошёл (кнопка «Оператор»)", "warn")
            return
        notes = []
        if info.get("repair_checked"):
            changes = [STEP_TITLES[st] for st in info["repair_steps"]]
            if info.get("channel_fixed"):
                changes.append("канал тепловизора")
            notes.append("Повторная проверка: " + ("исправлено — " + ", ".join(changes)
                                                  if changes else "соответствует профилю без изменений"))
        if info.get("day_fw"):
            notes.append(f"Дневная: прошивка {info['day_fw']}")
        if info.get("thermal_fw_date"):
            notes.append(f"Тепловизор: прошивка {info.get('thermal_fw') or '—'}")
        site.enqueue(site.make_item("flash", self.operator, camera_serial=sn,
                                    thermal_serial=info.get("thermal_serial"),
                                    notes=f"Camera Flasher {__version__}. " + "; ".join(notes)))
        self._show_operator()
        self.flush_site()

    def start_sync(self, manual=False):
        if not (self.s.sync_enabled or manual) or (self.syncer and self.syncer.isRunning()):
            return False
        self.syncer = SyncThread(self.s)
        self.syncer.done.connect(self._sync_done)
        self.syncer.start()
        return True

    def _sync_done(self, ok, text):
        if ok:
            if self.s.sync_via_site or self.sync_failed or any(w in text for w in ("получена новая", "опубликована", "роль тренера снята",
                                                             "отправлено проверок", "принято проверок")):
                self._log(f"Общее обучение: {text}", "ok")
            self.sync_failed = False
        elif not self.sync_failed or text != getattr(self, "_last_sync_error", None):
            self._log(f"Общее обучение: {text} — работает последняя модель", "warn")
            self._last_sync_error = text
            self.sync_failed = True

    # ---------- брак: заносить ли на сайт ----------
    def _ask_defect(self, info):
        """Не добавлять повторно камеру, оформленную во время паузы."""
        if info.get("defect_queued") or not needs_entry(info, self.s.site_enabled):
            return
        if not hasattr(self, "defects"):
            self.defects = DefectQueue()
        added = self.defects.push(info)
        self._show_defects()
        if added:
            self._log(f"Камера {info['serial']}: «Оформить» в карточке «Брак» под этапами", "warn")

    def _show_defects(self):
        q = getattr(self, "defects", None)
        n = len(q) if q is not None else 0
        bar = getattr(self, "defect_bar", None)
        if bar is None:
            return
        bar.setVisible(bool(n))
        if n:
            self.defect_label.setText(q.label())
            first = q.first()
            self.btn_defect.setToolTip(f"Открыть окно брака: камера {first.get('serial', '')}")

    def defect_enter(self):
        q = getattr(self, "defects", None)
        if q:
            self._edit_defect(q.first())

    def defect_on_pause(self):
        """Сохраняем исходную ошибку, даже если оператор выбрал другой этап повтора."""
        if not self.err_card.isHidden() and self._edit_defect(self.paused_defect):
            self._decide("defect")

    def _edit_defect(self, info) -> bool:
        if not needs_entry(info, self.s.site_enabled):
            return False
        q = getattr(self, "defects", None)
        pending = q.find(info["serial"]) if q else None
        d = DefectDialog(self.s, info.get("serial", ""), info.get("error", "") or "", self.flash_codes, self)
        dark_titlebar(d)
        if not d.exec() or not self._send_defect(info, d.fault_value()):
            return False
        if pending is not None:
            q.discard(pending)
            self._show_defects()
        return True

    def defect_skip(self):
        q = getattr(self, "defects", None)
        info = q.pop() if q is not None else None
        if info is not None:
            self._log(f"Камера {info.get('serial', '')}: брак не оформлен (пропущено)", "info")
        self._show_defects()

    def _send_defect(self, info, fault):
        from .. import site
        sn = info.get("serial", "")
        if not self.operator and not self.login_operator():
            self._log(f"Камера {sn} (брак) не занесена на сайт: оператор не вошёл", "warn")
            return False
        step = STEP_TITLES.get(info.get("failed_step"), info.get("failed_step") or "")
        notes = f"БРАК ({step}): {info.get('error', '')}. Camera Flasher {__version__}"
        try:
            site.enqueue(site.make_item("flash", self.operator, camera_serial=sn, notes=notes[:2000],
                                        thermal_serial=info.get("thermal_serial"),
                                        fault_code=fault or "брак"))
        except OSError as exc:
            self._log(f"Камера {sn}: не удалось сохранить брак в очереди отправки: {exc}", "error")
            return False
        self._log(f"Камера {sn}: брак будет занесён на сайт" + (f" с кодом «{fault}»" if fault else ""), "event")
        self._show_operator()
        self.flush_site()
        return True
