"""Главное окно: сайт учёта — проверка, оператор, очередь отправки."""

from PySide6.QtWidgets import QDialog, QMessageBox

from .. import __version__
from .. import site as site_api
from .. import verdict as vd
from .common import set_tone, theme
from .dialogs import DefectDialog, LoginDialog
from .workers import SiteThread, _shared_login


class SiteMixin:
    """Главное окно: сайт учёта — проверка, оператор, очередь отправки."""

    # ---- сайт учёта ----
    def _site_run(self, fn, done):
        th = SiteThread(fn)
        th.done.connect(done)
        th.finished.connect(lambda th=th: self._site_threads.remove(th) if th in self._site_threads else None)
        self._site_threads.append(th)
        th.start()

    def refresh_site_info(self, why=""):
        n = len(site_api.pending())
        txt = "очередь пуста" if not n else f"в очереди на сайт: {n}" + (f" — {why}" if why else "")
        self.site_info.setText(txt)
        set_tone(self.site_info, "warn" if n else "")

    def check_site(self):
        self.collect()
        t = self.t
        self._log(f"Сайт: проверка связи с {t.site_url or '(адрес не указан)'}…", "event")
        self._site_run(lambda: site_api.Site(t, timeout=5).ping(), self._site_checked)

    def _site_checked(self, res):
        if isinstance(res, Exception):
            self._log(f"Сайт: {res}", "error")
        else:
            self._log(f"Сайт: связь есть ({res.get('server', '')})", "ok")

    def _shared_changed(self):
        """Вход/выход в стартовом окне: оператор — первый вошедший с доступом к вкладке «Модуль связи»."""
        team = _shared_login()[1].team_for(site_api.SHEET)
        self.operator, self.pins = (team[0][0], {team[0][0]: team[0][1]}) if team else ("", {})
        if hasattr(self, "lbl_operator"):
            self.lbl_operator.setText(f"Оператор: {self.operator}" if self.operator else "Оператор: не вошёл")

    def login_operator(self, *_):
        sh = _shared_login()
        if sh:                                    # общий вход: кнопка здесь — «сменить» для всех разделов
            team = sh[0].ask(self, site_api.SHEET, force=self.sender() is getattr(self, "btn_login", None))
            if not team:
                return
            self._shared_changed()
            self.t.site_operator = self.operator
            self._log(f"Оператор: {self.operator}", "ok")
            self.collect()
            self.flush_site(quiet=True)
            return
        self.collect()
        try:
            names = site_api.Site(self.t, timeout=5).employees()
        except Exception as e:                    # noqa: BLE001
            names = []
            self._log(f"Сайт: список сотрудников не получен — {e}", "warn")
        d = LoginDialog(names, self.operator or self.t.site_operator, self)
        while d.exec() == QDialog.Accepted:
            name, pin = d.name.currentText().strip(), d.pin.text().strip()
            if not name or not pin:
                d.err.setText("Укажите ФИО и ПИН")
                continue
            try:
                res = site_api.Site(self.t, timeout=8).verify(name, pin)
            except site_api.SiteError as e:
                if e.offline and QMessageBox.question(
                        self, "Нет связи с сайтом", f"{e}.\nВойти без проверки ПИН? Записи уйдут в очередь и будут "
                        "отправлены, когда сайт станет доступен (неверный ПИН — запись не примется).") == QMessageBox.Yes:
                    res = {"employee": name}
                else:
                    d.err.setText(str(e))
                    continue
            self.operator = res.get("employee") or name
            self.pins = {self.operator: pin}
            self.t.site_operator = self.operator
            self.lbl_operator.setText(f"Оператор: {self.operator}")
            self._log(f"Оператор: {self.operator}", "ok")
            if res.get("old_site"):
                self._log("Сайт ещё не обновлён (нет вкладки «Модуль связи» в API) — ПИН проверен, записи "
                          "модулей будут ждать в очереди до выкладки новой версии сайта", "warn")
            self.collect()
            self.flush_site(quiet=True)
            return

    # ---- «уже был на проверке» и брак ----
    def ask_seen(self, sn, show):
        """Прошлые записи модуля на сайте — в фоне. show(текст, тон) — только если записи есть."""
        if not (sn and self.t.site_enabled):
            return
        t = self.t

        def done(res):
            text, tone = vd.seen_text(res)
            if text:
                self._log(text, "warn" if tone == "warn" else "event")
                show(text, tone)
        self._site_run(lambda: site_api.Site(t, timeout=5).seen(sn), done)

    def send_defect(self, sn, ip, reasons, node=None, parent=None):
        """Брак на сайт — только по решению оператора: окно с кодом неисправности. True — записан (или в очереди)."""
        parent = parent or self
        with theme.wait_cursor():
            codes = site_api.fault_codes_cached(self.t)
        text = vd.reason_text(reasons)
        d = DefectDialog(sn, text, codes, vd.suggest_fault(reasons), parent)
        if d.exec() != QDialog.Accepted:
            return False
        if not self.operator:
            self.login_operator()
        if not self.operator:
            QMessageBox.warning(parent, "Брак не внесён", "Брак записывается от имени сотрудника. "
                                "Войдите (ФИО и ПИН) и нажмите «Внести брак на сайт» ещё раз.")
            return False
        own = ip if ip and ip != self.t.factory_ip and str(ip).startswith(f"{self.t.net_prefix}.") else None
        site_api.enqueue(site_api.make_item([self.operator], sn, own, node=node, fault_code=d.fault(),
                                            notes=f"БРАК: {text}. Модуль связи {__version__}"[:2000]))
        self._log(f"Модуль {sn[:8]}…: брак вносится на сайт, код «{d.fault()}»", "event")
        self.flush_site(quiet=False)
        return True

    def flush_site(self, quiet=False):
        if not site_api.pending():
            self.refresh_site_info()
            if not quiet:
                self._log("Сайт: очередь пуста", "info")
            return
        t, pins = self.t, dict(self.pins)
        msgs = []
        self._site_run(lambda: site_api.flush(t, pins, lambda m, k="info": msgs.append((m, k))),
                       lambda res, msgs=msgs, quiet=quiet: self._site_flushed(res, msgs, quiet))

    def _site_flushed(self, res, msgs, quiet):
        for m, k in msgs:
            self._log(m, k)
        if isinstance(res, Exception):
            self._log(f"Сайт: {res}", "error")
            self.refresh_site_info()
            return
        sent, left, why = res
        if left and not quiet:
            self._log(f"Сайт: в очереди осталось {left} — {why}", "warn")
        self.refresh_site_info(why)
