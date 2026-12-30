"""Диалоги Камеры: настройки, сайт учёта, брак, оператор."""

import html

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox)

from ..settings import STEP_TITLES, Settings
from .common import C, FitDialog, caption, scrollable
from .workers import play_sound


# ------------------------------------------------------------------ настройки
class SettingsDialog(FitDialog):
    def __init__(self, s: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки")
        self.s = s
        form = QFormLayout(scrollable(self))
        form.setSpacing(8)

        def line(v, pwd=False):
            e = QLineEdit("" if v is None else str(v))
            if pwd:
                e.setEchoMode(QLineEdit.Password)
            return e
        self.old_ip, self.new_ip, self.new_gw = line(s.old_ip), line(s.new_ip), line(s.new_gw)
        self.connection = QComboBox()
        self.connection.addItem("Радио (заводской IP)", "radio")
        self.connection.addItem("Кабель (новый IP)", "cable")
        self.connection.setCurrentIndex(1 if s.connection == "cable" else 0)
        self.connection.setToolTip("По какому каналу подключаться к камере и в каком порядке её искать.\n"
                                   "Радио — сначала заводской адрес, кабель — сначала новый.")
        self.admin_user = line(s.admin_user)
        self.factory_pwd, self.pwd = line(s.factory_password, True), line(s.password, True)
        self.root_user, self.root_pwd = line(s.root_user), line(s.root_password, True)
        self.fw_ver = line(s.expected_fw_version)
        self.zoom_hold = QDoubleSpinBox()
        self.zoom_hold.setRange(0.5, 15)
        self.zoom_hold.setValue(float(s.zoom_hold or 0))
        self.zoom_speed = QSpinBox()
        self.zoom_speed.setRange(1, 8)
        self.zoom_speed.setValue(int(s.zoom_speed or 0))
        self.focus_settle = QDoubleSpinBox()
        self.focus_settle.setRange(0, 15)
        self.focus_settle.setValue(float(s.focus_settle or 0))
        self.focus_settle.setToolTip("Пауза после остановки зума до первого снимка")
        self.focus_timeout = QDoubleSpinBox()
        self.focus_timeout.setRange(1, 60)
        self.focus_timeout.setValue(float(s.focus_timeout or 0))
        self.focus_timeout.setToolTip("Максимум ожидания фокуса: снимки делаются, пока резкость растёт")
        self.require_arrow = QCheckBox("Требовать стрелку в кадре")
        self.require_arrow.setChecked(bool(s.require_arrow))
        self.verify_reboot = QCheckBox("Перезагружать камеру перед итоговой проверкой")
        self.verify_reboot.setChecked(bool(s.verify_reboot))
        self.thermal_repeat_enabled = QCheckBox("Повторно проверять ночную камеру")
        self.thermal_repeat_enabled.setChecked(s.thermal_repeat_enabled)
        self.thermal_repeat_every = QSpinBox()
        self.thermal_repeat_every.setRange(1, 999)
        self.thermal_repeat_every.setValue(s.thermal_repeat_every)
        self.thermal_repeat_minutes = QSpinBox()
        self.thermal_repeat_minutes.setRange(1, 15)
        self.thermal_repeat_minutes.setValue(s.thermal_repeat_minutes)
        self.thermal_repeat_minutes.setToolTip("От первого итогового снимка до повторного — от 1 до 15 минут.")
        self.sounds = QCheckBox("Звуковые сигналы (подключена / готово / ошибка / оцените снимки)")
        self.sounds.setChecked(bool(s.sounds))
        self.b_test = QPushButton("Проверить звук")
        self.b_test.setObjectName("pick")
        self.b_test.clicked.connect(self._test_sound)
        self.step_boxes = {}
        for title, w in (("Подключение к камере", self.connection),
                         ("Заводской IP", self.old_ip), ("Новый IP", self.new_ip), ("Новый шлюз", self.new_gw),
                         ("Администратор", self.admin_user), ("Заводской пароль", self.factory_pwd),
                         ("Новый пароль", self.pwd), ("Доп. пользователь", self.root_user),
                         ("Его пароль", self.root_pwd), ("Ожидаемая версия ПО", self.fw_ver),
                         ("Удержание зума, c", self.zoom_hold), ("Скорость зума", self.zoom_speed),
                         ("Пауза до фокуса, c", self.focus_settle), ("Ждать фокус до, c", self.focus_timeout)):
            form.addRow(title, w)
        form.addRow("", self.require_arrow)
        form.addRow("", self.verify_reboot)
        form.addRow("", self.sounds)
        form.addRow("", self.b_test)
        self.archive_days = QSpinBox()
        self.archive_days.setRange(0, 3650)
        self.archive_days.setSpecialValueText("Выключено")
        self.archive_days.setValue(s.archive_days)
        self.archive_days.setToolTip("Старые journal.log заменяются проверенными ZIP в тех же папках.\n"
                                     "Снимки и паспорта остаются без изменений. 0 — выключить.")
        form.addRow("Журналы в ZIP через, дней", self.archive_days)
        form.addRow(caption("Повторный снимок ночной камеры · итоговая проверка"))
        form.addRow("", self.thermal_repeat_enabled)
        form.addRow(QLabel("Первый снимок обязателен. Включите повтор для второго снимка.\n"
                           "При N = 5 он делается на 5-й, 10-й, 15-й проверке и далее."))
        form.addRow("Каждую N-ю проверку", self.thermal_repeat_every)
        form.addRow("Ожидание, мин", self.thermal_repeat_minutes)
        self.thermal_repeat_every.setToolTip("1 — каждую проверку, 2 — каждую вторую, в том числе после прошивки.")
        form.addRow(caption("Этапы"))
        for st in ("login", "user", "ip", "zoom", "verify"):
            cb = QCheckBox(STEP_TITLES[st])
            cb.setChecked(s.steps.get(st, True))
            self.step_boxes[st] = cb
            form.addRow("", cb)
        self.site_box = SiteSettingsBox(s, form)
        # параметры прошивки — только с сайта: здесь только просмотр, в settings.json не пишутся
        tip = ("Задаётся на сайте: «Профиль камер»" if not s.missing_params() else
               "Нет профиля с сайта — параметры придут при обновлении профиля (нужна связь с сайтом)")
        for w in (self.old_ip, self.new_ip, self.new_gw, self.fw_ver, self.zoom_hold, self.zoom_speed,
                  self.focus_settle, self.focus_timeout, self.require_arrow, self.verify_reboot):
            w.setEnabled(False)
            w.setToolTip(tip)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def accept(self):
        if not self.site_box.valid():             # не закрывать окно, пока адрес сайта не https
            return
        super().accept()

    def _test_sound(self):
        delay = 0
        for ev in ("connected", "attention", "ok", "error"):
            QTimer.singleShot(delay, lambda e=ev: play_sound(e))
            delay += 1400

    def apply(self):
        s = self.s
        s.connection = self.connection.currentData()
        s.admin_user = self.admin_user.text().strip()
        s.factory_password, s.password = self.factory_pwd.text(), self.pwd.text()
        s.root_user, s.root_password = self.root_user.text().strip(), self.root_pwd.text()
        s.sounds = self.sounds.isChecked()
        s.archive_days = self.archive_days.value()
        s.thermal_repeat_enabled = self.thermal_repeat_enabled.isChecked()
        s.thermal_repeat_every = self.thermal_repeat_every.value()
        s.thermal_repeat_minutes = self.thermal_repeat_minutes.value()
        for st, cb in self.step_boxes.items():
            s.steps[st] = cb.isChecked()
        self.site_box.apply()


class SiteSettingsBox:
    """Строки «Сайт учёта» в форме настроек (флешер и считыватель): вкл., адрес, ключ, проверка связи."""

    def __init__(self, s: Settings, form: QFormLayout):
        self.s = s
        form.addRow(caption("Сайт учёта"))
        self.enabled = QCheckBox("Записывать камеры на сайт")
        self.enabled.setChecked(bool(s.site_enabled))
        self.url = QLineEdit(s.site_url)
        self.url.setPlaceholderText("https://station.example.invalid — адрес боевого сервера")
        self.key = QLineEdit(s.site_key)
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("ключ станции с сайта («Станции»); можно ввести в окне «Лицензия»")
        self.b_check = QPushButton("Проверить связь с сайтом")
        self.b_check.setObjectName("pick")
        self.b_check.clicked.connect(self.check)
        form.addRow("", self.enabled)
        form.addRow("Адрес сайта", self.url)
        form.addRow("Ключ станции", self.key)
        form.addRow("", self.b_check)

    def valid(self):
        url = self.url.text().strip()
        if url and not url.lower().startswith("https://"):
            QMessageBox.warning(self.b_check, "Сайт учёта",
                                "Адрес сайта — только https:// (http:// не принимается, данные пойдут открыто).")
            return False
        return True

    def apply(self):
        self.s.site_enabled = self.enabled.isChecked()
        self.s.site_url = self.url.text().strip().rstrip("/")
        self.s.site_key = self.key.text().strip()

    def check(self):
        import dataclasses
        from .. import site
        # копия только по полям: в __dict__ есть служебные (_profile — профиль с сайта), Settings(**…) на них падал
        tmp = dataclasses.replace(self.s, site_url=self.url.text().strip().rstrip("/"), site_key=self.key.text().strip())
        try:
            r = site.Site(tmp).ping()
            QMessageBox.information(self.b_check, "Сайт учёта", f"Связь есть: {r.get('server', '')}, {tmp.site_url}")
        except site.SiteError as e:
            QMessageBox.warning(self.b_check, "Сайт учёта", f"{tmp.site_url}: {e}")
        except Exception as e:                           # noqa: BLE001 — сертификат, сборка: не молчать
            QMessageBox.warning(self.b_check, "Сайт учёта", f"{tmp.site_url}: {type(e).__name__}: {e}")


class FaultCodeCombo(QComboBox):
    """Код неисправности как на сайте: выбрать из справочника (поиск по коду и описанию) или
    вписать неисправность словами — сайт подставит код похожей или заведёт новый."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QCompleter
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.addItem("", "")
        self.lineEdit().setPlaceholderText("выберите код или впишите неисправность словами")
        self.completer().setFilterMode(Qt.MatchContains)
        self.completer().setCompletionMode(QCompleter.PopupCompletion)

    def set_codes(self, codes):
        cur = self.currentText()
        self.clear()
        self.addItem("", "")
        for c in codes:
            self.addItem(f"{c['code']} — {c.get('description') or ''}" + (f"({c['group']})" if c.get("group") else ""),
                         c["code"])
        self.setCurrentText(cur)

    def value(self):
        text = self.currentText().strip()
        i = self.findText(text)
        return (self.itemData(i) or "") if i >= 0 else text


class DefectDialog(FitDialog):
    """Устройство бракованное — заносить ли его на сайт («Ночная камера в сборе», с кодом неисправности)."""

    def __init__(self, s: Settings, serial, error, codes, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Брак — занести на сайт?")
        self.setMinimumWidth(520)                 # обычное окно (не «поверх всех»): открывается кнопкой «Оформить»
        form = QFormLayout(scrollable(self))
        form.setSpacing(8)
        head = QLabel(f"Камера <b>{html.escape(serial)}</b> не прошла:<br>"
                      f"<span style='color:{C['red']}'>{html.escape(error or 'ошибка')}</span>")
        head.setTextFormat(Qt.RichText)
        head.setWordWrap(True)
        form.addRow(head)
        q = QLabel("Занести её на сайт как брак? Запись появится во вкладке «Ночная камера в сборе с дневной» "
                   "с кодом неисправности. После ремонта эта проверка останется в истории камеры.")
        q.setWordWrap(True)
        q.setObjectName("subtitle")
        form.addRow(q)
        self.code = FaultCodeCombo()
        self.code.set_codes(codes)
        form.addRow("Код неисправности", self.code)
        if not codes:
            form.addRow("", QLabel("Справочник кодов не загружен — впишите неисправность словами."))
        bb = QDialogButtonBox()
        bb.addButton("Записать брак на сайт", QDialogButtonBox.AcceptRole)
        bb.addButton("Отмена", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def fault_value(self):
        return self.code.value()


class OperatorDialog(FitDialog):
    """Вход на смену: до 3 сотрудников (ФИО из списка сайта + ПИН каждого, проверяет сайт).
    Первый — основной (запись на сайте от его имени), все — исполнители 1–3.
    Нет связи — вход принимается, ПИН проверится при отправке. ПИН хранится только в памяти."""

    def __init__(self, s: Settings, sheet, parent=None, title="Оператор"):
        super().__init__(parent)
        from .. import site
        self.s, self.sheet, self.site = s, sheet, site
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        form = QFormLayout(scrollable(self))
        form.setSpacing(8)
        info = QLabel(f"Кто работает за этим местом (до {site.MAX_WORKERS} человек, у каждого свой ПИН). "
                      "Все попадут в запись на сайте исполнителями; первый — основной.")
        info.setWordWrap(True)
        info.setObjectName("subtitle")
        form.addRow(info)
        names = []
        try:
            names = site.Site(s, timeout=5).employees()
        except site.SiteError as e:
            info.setText(info.text() + f"\nСписок сотрудников не загружен: {e}. Впишите ФИО как на сайте.")
        last = [n.strip() for n in (getattr(s, "site_operator", "") or "").split(";") if n.strip()]
        self.rows = []
        for i in range(site.MAX_WORKERS):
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
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setStyleSheet(f"color: {C['red']};")
        form.addRow(self.msg)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Войти")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.result = []                                 # [(ФИО, ПИН), …]
        self.offline = False
        (self.rows[0][1] if last else self.rows[0][0]).setFocus()

    def _ok(self):
        team = [(n.currentText().strip(), p.text().strip()) for n, p in self.rows]
        team = [(n, p) for n, p in team if n or p]
        if not team or not team[0][0] or not self.rows[0][0].currentText().strip():
            self.msg.setText("Укажите хотя бы первого сотрудника и его ПИН.")
            return
        names = [n for n, _ in team]
        if len(set(names)) != len(names):
            self.msg.setText("Один и тот же сотрудник указан дважды.")
            return
        for n, p in team:
            if not n or not p.isdigit() or not 4 <= len(p) <= 6:
                self.msg.setText(f"{n or 'Сотрудник'}: выберите сотрудника и введите ПИН (4–6 цифр).")
                return
        api = self.site.Site(self.s, timeout=6)
        result, self.offline = [], False
        for n, p in team:
            if self.offline:
                result.append((n, p))
                continue
            try:
                n = api.verify(n, p, self.sheet).get("employee", n)
            except self.site.SiteError as e:
                if not e.offline:
                    self.msg.setText(f"{n}: {e}")
                    return
                self.offline = True                      # без связи — проверится при отправке
            result.append((n, p))
        self.result = result
        self.accept()
