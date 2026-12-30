"""Окно общего входа сотрудников (стартовое окно «УТИ Флешер»): до 3 человек, ФИО + ПИН, проверка на сайте.

ПИН проверяется один раз на первую вкладку раздела; ответ «нет доступа к участку» значит, что ПИН верный —
тогда проверяются остальные вкладки. Неверный ПИН — сразу ошибка (лишних попыток не тратим: на сайте
после нескольких неверных ПИН вход блокируется).
"""

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QVBoxLayout)

from . import session

MAX_WORKERS = 3
NO_ACCESS = "нет доступа к участку"


def _site():
    from flasher import site
    from flasher.settings import Settings
    return site, Settings.load()


def sheets_for(modules):
    """Вкладки сайта для разделов, разрешённых лицензией."""
    return [sh for sh, mod in session.SHEETS.items() if mod in modules]


class LoginDialog(QDialog):
    def __init__(self, modules, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Вход сотрудников")
        self.setMinimumWidth(480)
        self.sheets = sheets_for(modules)
        self.site, self.s = _site()
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 20)
        info = QLabel(f"Кто работает за этим компьютером (до {MAX_WORKERS} человек, у каждого свой ПИН). "
                      "Вход общий для всех разделов; первый — основной.")
        info.setWordWrap(True)
        info.setObjectName("muted")
        v.addWidget(info)
        names = []
        try:
            names = self.site.Site(self.s, timeout=5).employees(self.sheets)   # только участки лицензии
        except self.site.SiteError as e:
            info.setText(info.text() + f"\nСписок сотрудников не загружен: {e}. Впишите ФИО как на сайте.")
        last = [n.strip() for n in (getattr(self.s, "site_operator", "") or "").split(";") if n.strip()]
        form = QFormLayout()
        self.rows = []
        for i in range(MAX_WORKERS):
            name = QComboBox()
            name.setEditable(True)
            name.addItems(([""] if i else []) + names)
            name.setCurrentText(last[i] if i < len(last) else "")
            pin = QLineEdit()
            pin.setEchoMode(QLineEdit.Password)
            pin.setMaxLength(6)
            pin.setPlaceholderText("ПИН")
            pin.setMaximumWidth(90)
            row = QHBoxLayout()
            row.addWidget(name, 1)
            row.addWidget(pin)
            form.addRow(f"Сотрудник {i + 1}" + ("" if i else " *"), row)
            self.rows.append((name, pin))
        v.addLayout(form)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setObjectName("errText")
        v.addWidget(self.msg)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Войти")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.offline = False
        (self.rows[0][1] if last else self.rows[0][0]).setFocus()

    def _ok(self):
        team = [(n.currentText().strip(), p.text().strip()) for n, p in self.rows]
        team = [(n, p) for n, p in team if n or p]
        if not team or not team[0][0]:
            self.msg.setText("Укажите хотя бы первого сотрудника и его ПИН.")
            return
        if len({n for n, _ in team}) != len(team):
            self.msg.setText("Один и тот же сотрудник указан дважды.")
            return
        for n, p in team:
            if not n or not p.isdigit() or not 4 <= len(p) <= 6:
                self.msg.setText(f"{n or 'Сотрудник'}: выберите сотрудника и введите ПИН (4–6 цифр).")
                return
        if not self.sheets:
            self.msg.setText("Лицензия не разрешает ни одного раздела с записью на сайт.")
            return
        api = self.site.Site(self.s, timeout=6)
        allowed = {sh: set() for sh in self.sheets}
        result, self.offline = [], False
        for n, p in team:
            if self.offline:
                result.append((n, p))
                continue
            name, any_ok, pin_ok = n, False, False
            for sh in self.sheets:
                try:
                    name = api.verify(n, p, sh).get("employee", n)
                    allowed[sh].add(name)
                    any_ok = pin_ok = True
                except self.site.SiteError as e:
                    if e.offline:
                        self.offline = True
                        break
                    if NO_ACCESS in str(e):                 # ПИН верный, к этой вкладке доступа нет
                        pin_ok = True
                        continue
                    if not pin_ok:                          # неверный ПИН / блокировка — не перебираем вкладки
                        self.msg.setText(f"{n}: {e}")
                        return
            if not self.offline and not any_ok:
                self.msg.setText(f"{n}: нет доступа ни к одному разделу этой программы на сайте.")
                return
            result.append((name, p))
        if self.offline:
            session.set_team(result, None)               # без связи — проверится при отправке
        else:
            session.set_team(result, allowed)
        try:
            self.s.site_operator = "; ".join(n for n, _ in result)
            self.s.save()
        except (OSError, ValueError):
            pass
        self.accept()


SHEET_TITLES = {"night_camera_assembly": "«Ночная камера в сборе»", "camera_bracket": "«Кронштейн с камерой»",
                "comm_module": "«Модуль связи»", "router_firmware": "«Прошивка роутеров»",
                "mini_pc": "«Мини ПК»"}


def ask(parent, sheet, force=False):
    """Сотрудники для вкладки sheet из общего входа: [(ФИО, ПИН)] или None (вход отменён / нет доступа).
    force — «сменить» (кнопка оператора в разделе): окно входа открывается, даже если вход уже есть."""
    from PySide6.QtWidgets import QMessageBox
    if force or not session.team():
        try:
            from utilic import LicenseError, current
            try:
                modules = set(current().modules)
            except LicenseError:
                modules = set()
            if sheet in session.SAME_SECTION and not sheets_for(modules):
                modules = {"manet"}                       # «Роутер» открыт без ключа: ПИН проверяется вкладкой участка
            LoginDialog(modules, parent).exec()
        except Exception as e:                              # noqa: BLE001
            QMessageBox.warning(parent, "Вход", f"Окно входа не открылось: {e}")
            return None
    if not session.team():
        return None
    team = session.team_for(sheet)
    if not team:
        QMessageBox.warning(parent, "Вход", f"У вошедших сотрудников нет доступа к вкладке {SHEET_TITLES.get(sheet, sheet)} "
                                            "на сайте. Войдите сотрудником этого участка («Сменить…»).")
        return None
    return team

