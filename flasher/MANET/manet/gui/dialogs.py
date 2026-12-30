"""Диалоги MANET: вход оператора, выбор IP модуля."""

import ipaddress

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QCompleter, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
                               QMessageBox, QRadioButton, QVBoxLayout)

from ..netscan import parse_net
from .common import C  # noqa: F401


class LoginDialog(QDialog):
    """Вход оператора: ФИО из списка сайта + ПИН (как в форме сайта)."""

    def __init__(self, names, last, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Оператор")
        f = QFormLayout(self)
        self.name = QComboBox()
        self.name.setEditable(True)
        self.name.addItems(names)
        if last:
            self.name.setCurrentText(last)
        self.pin = QLineEdit()
        self.pin.setEchoMode(QLineEdit.Password)
        self.pin.setPlaceholderText("ПИН")
        f.addRow("ФИО", self.name)
        f.addRow("ПИН", self.pin)
        self.err = QLabel()
        self.err.setObjectName("errText")
        self.err.setWordWrap(True)
        f.addRow(self.err)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.pin.setFocus()


class DefectDialog(QDialog):
    """Брак модуля на сайт: код из справочника или неисправность словами (сайт подберёт код или заведёт новый)."""

    def __init__(self, sn, error, codes, suggest="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Внести брак на сайт")
        self.setMinimumWidth(540)
        f = QFormLayout(self)
        f.setSpacing(10)
        for text, name in ((f"S/N {sn}", "snLabel"), (error or "ошибка", "errText"),
                           ("Запись появится во вкладке «Модуль связи» и будет помечена как неисправная. "
                            "Если модуль сегодня же починят и прошьют, запись обновится.", "muted")):
            lbl = QLabel(text)
            lbl.setObjectName(name)
            lbl.setTextFormat(Qt.PlainText)
            lbl.setWordWrap(True)
            f.addRow(lbl)
        self.code = QComboBox()
        self.code.setEditable(True)
        self.code.setInsertPolicy(QComboBox.NoInsert)
        for c in codes:
            self.code.addItem(f"{c['code']} — {c.get('description') or ''}", c["code"])
        self.code.lineEdit().setPlaceholderText("выберите код или опишите неисправность словами")
        self.code.completer().setFilterMode(Qt.MatchContains)
        self.code.completer().setCompletionMode(QCompleter.PopupCompletion)
        i = next((i for i in range(self.code.count()) if suggest and suggest.lower() in self.code.itemText(i).lower()), -1)
        self.code.setCurrentIndex(i)
        if i < 0:
            self.code.setEditText(suggest)
        f.addRow("Неисправность", self.code)
        self.err = QLabel()
        self.err.setObjectName("errText")
        f.addRow(self.err)
        bb = QDialogButtonBox()
        ok = bb.addButton("Внести на сайт", QDialogButtonBox.AcceptRole)
        ok.setObjectName("start")
        bb.addButton("Отмена", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self._try)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def fault(self):
        text = self.code.currentText().strip()
        i = self.code.findText(text)
        return str(self.code.itemData(i)) if i >= 0 else text

    def _try(self):
        if self.fault():
            self.accept()
        else:
            self.err.setText("Выберите код или опишите неисправность")


class AskIpDialog(QDialog):
    """Адрес модуля перед проверкой: либо ввести IP, либо «IP неизвестен — найти автоматически»
    (все подсети и сетевые карты стенда — manet/netscan.py)."""

    def __init__(self, guess, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Проверить модуль")
        v = QVBoxLayout(self)
        self.rb_manual = QRadioButton("Указать IP модуля")
        self.rb_auto = QRadioButton("IP неизвестен — найти модуль автоматически")
        grp = QButtonGroup(self)
        grp.addButton(self.rb_manual)
        grp.addButton(self.rb_auto)
        self.edit = QLineEdit(guess or "")
        self.edit.setPlaceholderText("IP модуля")
        self.rb_manual.setChecked(True)
        v.addWidget(self.rb_manual)
        v.addWidget(self.edit)
        v.addWidget(self.rb_auto)
        self.net = QLineEdit()
        self.net.setPlaceholderText("Ещё одна сеть, если нужна: 192.0.2")
        v.addWidget(self.net)
        hint = QLabel("Проверяются все сети стенда через каждую сетевую карту ПК, до 30 секунд. "
                      "Рабочая сеть не перебирается. У ПК должен быть адрес в сети модуля.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        v.addWidget(hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._try_accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.rb_manual.toggled.connect(self._sync)
        self._sync()

    def _sync(self):
        self.edit.setEnabled(self.rb_manual.isChecked())
        self.net.setEnabled(self.rb_auto.isChecked())
        if self.rb_manual.isChecked():
            self.edit.setFocus()

    def _try_accept(self):
        try:
            if self.auto():
                parse_net(self.net.text())
            else:
                ipaddress.IPv4Address(self.ip())
        except ValueError:
            QMessageBox.warning(self, self.windowTitle(), "Укажите сеть так: 192.0.2" if self.auto()
                                else "Укажите IP модуля, например 192.0.2.10")
            return
        self.accept()

    def extra_net(self):
        return parse_net(self.net.text())

    def auto(self):
        return self.rb_auto.isChecked()

    def ip(self):
        return self.edit.text().strip()
