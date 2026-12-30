"""Локальные параметры станции. Образ здесь не открывается."""

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QWidget,
)

from . import core, secrets


@dataclass(frozen=True)
class Options:
    lan: bool = False
    image: str = ""
    kit: str = ""
    keys: str = ""
    work: str = ""
    password: str = field(default="", repr=False)
    oem: str = field(default="", repr=False)

    @classmethod
    def load(cls) -> "Options":
        try:
            data = json.loads(Path(core._secret_path()).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError
        except (OSError, ValueError):
            data = {}
        paths = {
            key: data[key]
            for key in ("image", "kit", "keys", "work")
            if isinstance(data.get(key), str)
        }
        portable = Path(sys.executable).parent / "O1"
        golden = portable / "Golden.o1"
        if getattr(sys, "frozen", False) and golden.is_file():
            data.setdefault("lan", True)
            if not paths.get("image") or Path(paths["image"]).suffix.lower() == ".o1":
                paths = {
                    "image": str(golden),
                    "kit": str(portable / "kit"),
                    "keys": str(portable / "hosts"),
                    "work": str(portable),
                }
        password = secrets.unprotect(data["password"])[0] if "password" in data else core.load_password()
        return cls(lan=data.get("lan") is True, password=password,
                   oem=secrets.unprotect(data.get("oem"))[0], **paths)

    def save(self) -> None:
        if (self.password or self.oem) and not secrets.available():
            raise OSError("Для сохранения паролей требуется Windows DPAPI.")
        data = asdict(self)
        for key in ("password", "oem"):
            data[key] = secrets.protect(data[key])
        path = Path(core._secret_path())
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    def missing(self) -> list[str]:
        needs = [] if self.password else ["Пароль мини-ПК"]
        if self.lan:
            if not self.oem:
                needs.append("Пароль OEM")
            for name, value in (("IMG", self.image), ("Комплект O1", self.kit),
                                ("Ключи SSH", self.keys), ("Рабочая папка", self.work)):
                if not value or not Path(value).is_absolute() or value.startswith(("\\\\", "//")):
                    needs.append(name)
        return needs


class SettingsDialog(QDialog):
    def __init__(self, parent: QWidget, current: Options) -> None:
        super().__init__(parent)
        self.setWindowTitle("Мини-ПК · Настройки станции")
        self.setMinimumWidth(580)
        self.form = QFormLayout(self)
        self.mode = QComboBox()
        self.mode.addItems(["SD → eMMC", "LAN → eMMC · Orange Pi O1 (опытный)"])
        self.mode.setCurrentIndex(int(current.lan))
        self.form.addRow("Способ установки", self.mode)
        self.password = QLineEdit(current.password)
        self.oem = QLineEdit(current.oem)
        for box in (self.password, self.oem):
            box.setEchoMode(QLineEdit.Password)
            box.setPlaceholderText("Введите пароль")
        self.form.addRow(f"Пароль мини-ПК ({core.USER})", self.password)
        self.form.addRow("Пароль OEM (root)", self.oem)
        self.paths: dict[str, QLineEdit] = {}
        for key, title in (("image", "Прошивка (.img / .o1)"), ("kit", "Комплект O1"),
                           ("keys", "Папка ключей SSH"), ("work", "Временные файлы")):
            edit = QLineEdit(getattr(current, key))
            edit.setPlaceholderText("Укажите локальный путь")
            self.paths[key] = edit
            row = QHBoxLayout()
            row.addWidget(edit)
            button = QPushButton("Обзор…")
            button.clicked.connect(lambda _, k=key: self.pick(k))
            row.addWidget(button)
            self.form.addRow(title, row)
        self.form.addRow(QLabel("Golden готов. Введите оба пароля, сохраните и нажмите «Старт»."
                                 if current.image.lower().endswith(".o1") else
                                 "LAN: прямой кабель, без SD. Нужны o1-test, o1-ram, o1-ext,\n"
                                 "o1-boot-test.sh и ключи orangepi-{emmc,sd}.known_hosts,\n"
                                 "o1-media.key и .pub. Части IMG создаются после «Старт»."))
        self.mode.currentIndexChanged.connect(self.toggle)
        self.toggle(self.mode.currentIndex())
        self.form.addRow(QLabel("Пароли сохраняются локально для текущего пользователя Windows."))
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.form.addRow(buttons)

    def toggle(self, index: int) -> None:
        for i in range(2, 8):
            self.form.setRowVisible(i, bool(index))
        self.adjustSize()

    def pick(self, key: str) -> None:
        field = self.paths[key]
        if key == "image":
            path, _ = QFileDialog.getOpenFileName(self, "Прошивка O1", field.text(), "Образ (*.img *.o1)")
        else:
            path = QFileDialog.getExistingDirectory(self, "Выберите папку", field.text())
        if path:
            field.setText(path)

    def accept(self) -> None:
        self.result_options = Options(
            lan=bool(self.mode.currentIndex()), password=self.password.text(), oem=self.oem.text(),
            **{k: edit.text().strip() for k, edit in self.paths.items()},
        )
        try:
            self.result_options.save()
        except OSError as exc:
            QMessageBox.warning(self, "Настройки не сохранены", str(exc))
            return
        super().accept()
