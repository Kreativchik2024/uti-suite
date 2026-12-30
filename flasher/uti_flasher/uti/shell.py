"""Стартовое окно «УТИ Флешер»: плитки разделов (только разрешённые ключом), лицензия, переход в раздел.

В 2.0 разделы собраны во вкладки. Классика открывает раздел отдельным окном.
Оформление общее для всех окон — uti/theme.py (theme.apply(app) вызывается один раз в run()).
"""

import os
import sys

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QMessageBox,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from . import RELEASE, __version__
from . import busy, counters, errorreport, geometry, prefs, session, sound, theme, updater
from .icons import Logo, icon
from .dashboard import Dashboard
from .workspace import Workspace
from .detection import Monitor
from .paths import PROJECTS, app_dir, asset, setup

setup()

from utilic import LicenseError, current, machine_code, module_title, online   # noqa: E402
from utilic.qt import LicenseDialog, ensure_license                    # noqa: E402


def _ca_file():
    """Корень сертификата сервера (UTI Root CA): в сборке — assets/certs, из исходников — сертификат камеры."""
    for p in (asset("certs", "uti_root_ca.pem"), os.path.join(PROJECTS["camera"], "assets", "certs", "uti_root_ca.pem")):
        if os.path.isfile(p):
            return p
    return asset("certs", "uti_root_ca.pem")


online.configure(ca_file=_ca_file(), client_version=__version__)


# названия — общие с шапками разделов (theme.LABELS), монограммы — theme.MONOGRAMS
SECTIONS = [
    ("camera", theme.LABELS["camera"], "Прошивка дневной камеры и тепловизора, считыватель кронштейна"),
    ("manet", theme.LABELS["manet"], "Прошивка и настройка воздушных модулей MANET"),
    ("minipc", theme.LABELS["minipc"], "Прошивка мини-ПК (Orange Pi): SD → eMMC, проверка загрузки"),
    ("router", theme.LABELS["router"], "Настройка роутеров OpenWrt: заливка настроек из архива и проверка"),
]
NO_LICENSE_SECTIONS = {"router"}          # раздел без проверки ключа: в выданных ключах бита «Роутер» нет


def load_shell():
    return prefs.load()


def save_shell(d):
    prefs.save(d)


class Tile(QFrame):
    """Плитка раздела: название, подсказка, состояние (доступен / нет в ключе). Клик или Enter/Space — открыть."""
    clicked = Signal()

    def __init__(self, title, hint, mono="", key=None):
        super().__init__()
        self.setObjectName("tile")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(220, 132)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setToolTip(hint)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(theme.S["xl"] - 4, theme.S["lg"], theme.S["xl"] - 4, theme.S["lg"])
        lay.setSpacing(theme.S["sm"])
        self.title = QLabel(title)
        self.title.setObjectName("tileTitle")
        self.logo = Logo(mono, key, 48)           # иконка — та же, что в шапке раздела
        self.hint = QLabel(hint)
        self.hint.setObjectName("tileHint")
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.setMaximumHeight(300)                # на большом экране плитка не растягивается пустотой
        self.state = QLabel()
        self.state.setObjectName("tileState")
        self.count = QLabel("0")                  # крупно — сколько готово сегодня (uti/counters.by_section)
        self.count.setObjectName("tileCount")
        self.today = QLabel("готово сегодня")
        self.today.setObjectName("muted")
        self.errors = QLabel()
        self.errors.setObjectName("tileErr")
        top = QHBoxLayout()
        top.setSpacing(theme.S["md"])
        top.addWidget(self.logo)
        top.addWidget(self.title, 1)
        lay.addLayout(top)
        lay.addWidget(self.hint)
        lay.addStretch(1)
        num = QHBoxLayout()
        num.setSpacing(theme.S["md"])
        num.addWidget(self.count)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addStretch(1)
        words.addWidget(self.today)
        words.addWidget(self.errors)
        words.addStretch(1)
        num.addLayout(words, 1)
        lay.addLayout(num)
        lay.addWidget(self.state)
        self.set_licensed(True)

    def set_licensed(self, ok):
        theme.set_state(self, "locked", "false" if ok else "true")
        theme.set_state(self.title, "dim", "false" if ok else "true")
        if ok:
            self.state.setText("Доступен")
            theme.set_state(self.state, "tone", "ok")
        else:
            self.state.setText("Нет в ключе")                # коротко: плитка узкая, пояснение — в подсказке
            theme.set_state(self.state, "tone", "warn")
        self.setToolTip(self.hint.text() if ok else f"{self.hint.text()}\n\nРаздела нет в лицензионном ключе — "
                        "нажмите на плитку, чтобы ввести ключ")

    def set_today(self, done, errors):
        self.count.setText(counters.fmt_num(done))
        theme.set_state(self.count, "zero", "false" if done else "true")
        self.errors.setText(f"ошибок: {errors}")
        self.errors.setVisible(bool(errors))

    def set_wip(self):
        """Раздел в разработке: не «доступен» и не «нет в ключе», а прямой статус (как в окне раздела)."""
        theme.set_state(self, "locked", "false")
        theme.set_state(self.title, "dim", "false")
        self.state.setText("В разработке")
        theme.set_state(self.state, "tone", "muted")

    def _activate(self):
        """Нажатие видно сразу (тёмный фон, рамка акцента), пока раздел открывается или идёт ввод ключа."""
        theme.set_state(self, "pressed", "true")
        self.repaint()
        try:
            self.clicked.emit()
        finally:
            try:
                theme.set_state(self, "pressed", "false")
            except RuntimeError:                  # плитку удалили, пока открывался раздел
                pass

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._activate()
        super().mousePressEvent(ev)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self._activate()
        else:
            super().keyPressEvent(ev)


class StartWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("start")
        self.setWindowTitle(f"УТИ Флешер {__version__}" if RELEASE else "УТИ Флешер 2.0 Beta · СТЕНД")
        self.modules = {}                         # раздел → окно
        self.sh = load_shell()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.home = QWidget()
        self.workspace = Workspace(self, self.home)
        root.addWidget(self.workspace)
        v = QVBoxLayout(self.home)
        self._v = v
        self._compact = None
        v.setContentsMargins(theme.S["xl"] + 4, theme.S["xl"], theme.S["xl"] + 4, theme.S["xl"])
        v.setSpacing(theme.S["lg"])
        head = theme.brand("У", "УТИ Флешер", __version__ if RELEASE else f"СТЕНД · 2.0 Beta · ядро {__version__}")
        head.title_label.setObjectName("hero")
        top = QHBoxLayout()
        top.setSpacing(theme.S["sm"])
        top.addWidget(head, 1)
        self.interface = QComboBox()
        self.interface.setAccessibleName("Главный экран")
        self.interface.addItems(["2.0" if RELEASE else "2.0 Beta", "Классика 1.3.45"])
        self.interface.setCurrentIndex(int(self.sh.get("classic_dashboard") is True))
        top.addWidget(self.interface)
        self._build_tools(top)
        v.addLayout(top)
        self.classic = QWidget()
        original = QVBoxLayout(self.classic)
        original.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.classic, 1)
        self.dashboard = Dashboard()
        self.dashboard.requested.connect(self.open_section)
        self.dashboard.review.connect(self.review_pending)
        v.addWidget(self.dashboard, 1)
        self._show_dashboard()
        self.interface.currentIndexChanged.connect(self._switch_dashboard)
        g = QGridLayout()
        g.setSpacing(theme.S["md"] + 2)
        self.tiles = {}
        for i, (key, title, hint) in enumerate(SECTIONS):
            t = Tile(title, hint, theme.MONOGRAMS.get(key, ""), key)
            t.clicked.connect(lambda k=key: self.open_section(k))
            g.addWidget(t, 0, i)
            g.setColumnStretch(i, 1)              # плитки одной ширины, какой бы ни была подсказка
            self.tiles[key] = t
        original.addLayout(g, 1)
        mid = QHBoxLayout()                       # график по часам и счётчики — рядом, высота остаётся плиткам
        mid.setSpacing(theme.S["md"] + 2)
        mid.addWidget(self._build_chart(), 2)
        mid.addWidget(self._build_counters(), 3)
        original.addLayout(mid)
        who_card = QFrame()                      # общий вход сотрудников — для всех разделов сразу
        who_card.setObjectName("card")
        who = QHBoxLayout(who_card)
        who.setContentsMargins(theme.S["lg"], theme.S["md"], theme.S["md"], theme.S["md"])
        who.setSpacing(theme.S["md"])
        self.who_chip = QLabel()
        self.who_chip.setObjectName("chip")
        who.addWidget(self.who_chip)
        self.who = QLabel()
        self.who.setObjectName("muted")
        self.who.setWordWrap(True)
        who.addWidget(self.who, 1)
        self.btn_login = QPushButton()
        self.btn_login.setObjectName("small")
        self.btn_login.clicked.connect(self.login)
        who.addWidget(self.btn_login)
        self.btn_logout = QPushButton("Выйти")
        self.btn_logout.setObjectName("small")
        self.btn_logout.setToolTip("Снять вход во всех разделах (ПИН забывается)")
        self.btn_logout.clicked.connect(self.logout)
        who.addWidget(self.btn_logout)
        v.addWidget(who_card)
        session.subscribe(self._show_login)
        self._show_login()
        lic_card = QFrame()                       # блок лицензии — карточка внизу главного экрана
        lic_card.setObjectName("card")
        bottom = QHBoxLayout(lic_card)
        bottom.setContentsMargins(theme.S["lg"], theme.S["md"], theme.S["md"], theme.S["md"])
        bottom.setSpacing(theme.S["md"])
        self.lic_chip = QLabel()
        self.lic_chip.setObjectName("chip")
        bottom.addWidget(self.lic_chip)
        self.lic = QLabel()
        self.lic.setObjectName("muted")
        self.lic.setWordWrap(True)
        self.lic.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bottom.addWidget(self.lic, 1)
        self.chk_sound = QCheckBox("Звук")           # один флажок на все разделы (uti/sound.py)
        self.chk_sound.setToolTip("Звуковые сигналы во всех разделах: устройство подключено, готово, ошибка")
        self.chk_sound.setChecked(bool(self.sh.get("sound", True)))
        sound.set_enabled(self.chk_sound.isChecked())
        self.chk_sound.toggled.connect(self.toggle_sound)
        bottom.addWidget(self.chk_sound)
        self.btn_theme = QPushButton()
        self.btn_theme.setObjectName("small")
        self.btn_theme.setToolTip("Выбрать тему оформления — как на сайте УТИ (запоминается)")
        self.btn_theme.clicked.connect(self.choose_theme)
        bottom.addWidget(self.btn_theme)
        b = QPushButton("Ключ…")
        self.btn_key = b
        b.setObjectName("small")
        b.setToolTip("Ввести или обновить лицензионный ключ")
        b.clicked.connect(self.enter_key)
        bottom.addWidget(b)
        v.addWidget(lic_card)
        self.upd_status = QLabel("Обновления: проверка…")      # строка статуса обновления программы
        self.upd_status.setObjectName("muted")
        self.upd_status.setWordWrap(True)
        self.upd_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.upd_status)
        self._sync_theme_button()
        (self.tiles if self.interface.currentIndex() else self.dashboard.buttons)["camera"].setFocus()
        scr = QGuiApplication.primaryScreen()
        if scr is not None:                       # низкий экран — компактно сразу, иначе окно не влезет по высоте
            self._apply_compact(scr.availableGeometry().height() < self.COMPACT_H)
        self.refresh()
        self.watch = QTimer(self)
        self.watch.setSingleShot(True)
        self.watch.timeout.connect(self._check_return)
        self._return_pending = False
        self.updates = updater.UpdateController(self, self._busy_now, self._close_sections)   # лицензия и обновления — в фоне
        self.updates.licenseChanged.connect(self.refresh)
        self.updates.statusChanged.connect(self.upd_status.setText)
        self.monitor = Monitor(self)

    # При масштабе 150 % на ноутбуке под окно может остаться всего 672 пикселя по высоте.
    COMPACT_H = 780

    def _show_dashboard(self):
        classic = bool(self.interface.currentIndex())
        self.classic.setVisible(classic)
        self.dashboard.setVisible(not classic)

    def _switch_dashboard(self, index):
        if self._busy_now() or self._return_pending:
            self.interface.blockSignals(True)
            self.interface.setCurrentIndex(int(not self.classic.isHidden()))
            self.interface.blockSignals(False)
            return
        self.dashboard.detect.setChecked(False)
        self._show_dashboard()
        settings = load_shell()
        settings["classic_dashboard"] = bool(index)
        try:
            save_shell(settings)
        except OSError:
            QMessageBox.warning(self, "Интерфейс", "Не удалось запомнить выбор главного экрана.")
        self.refresh()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._apply_compact(self.height() < self.COMPACT_H)

    def _apply_compact(self, low):
        self.dashboard.set_compact(self.height() < 570, low)
        if low == self._compact:
            return
        self._compact = low
        S = theme.S
        self._v.setContentsMargins(S["lg"] if low else S["xl"] + 4, S["md"] if low else S["xl"],
                                   S["lg"] if low else S["xl"] + 4, S["md"] if low else S["xl"])
        self._v.setSpacing(max(2, S["sm"] - 2) if low else S["lg"])
        self._cnt_lay.setContentsMargins(S["lg"], S["sm"] if low else S["md"], S["lg"], S["sm"] if low else S["md"])
        for t in self.tiles.values():
            t.setMinimumHeight(108 if low else 132)
        self._cnt_grid.setVerticalSpacing(0 if low else 2)

    def _build_tools(self, row):
        for attr, text, tip, fn in (
                ("btn_diag", "Диагностика стенда", "Сетевые карты, адреса, VPN, сайт, принтер, устройства — что в порядке\n"
                 "и что исправить. Ничего не меняет", self.open_diag),
                ("btn_ping", "Масс-пингер", "Маленькое окно MassPing: кто на связи, отклик, уведомления о пропаже.\n"
                 "Его можно перетащить в любое место рабочего стола; закроется вместе с флешером", self.open_massping),
                ("btn_history", "История…", "Поиск операций по серийному номеру на этом ПК", self.open_history),
                ("btn_shift", "Итог смены…", "Таблица за выбранный день: разделы, операторы, готово, ошибки, среднее время;\n"
                 "сохранение в CSV для Excel", self.open_shift)):
            b = QPushButton(text)
            b.setObjectName("small")
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b, 0, Qt.AlignVCenter)
            setattr(self, attr, b)

    def _build_chart(self):
        from .hourchart import HourChart
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(theme.S["lg"], theme.S["md"], theme.S["lg"], theme.S["sm"])
        lay.setSpacing(theme.S["xs"])
        lay.addWidget(theme.caption("Смена по часам"))
        self.chart = HourChart()
        lay.addWidget(self.chart, 1)
        return card

    def review_pending(self):
        import sqlite3
        from . import workflow
        try:
            pending = workflow.pending()
        except (OSError, sqlite3.Error):
            QMessageBox.warning(self, "Восстановление", "Не удалось прочитать журнал незавершённых операций.")
            return
        menu = QMenu(self)
        for key, (serial, stage, stamp) in pending.items():
            action = menu.addAction(f"{counters.SECTION_TITLES[key]} · {serial or 'без номера'} · {stage} · {stamp}")
            action.setData(key)
        action = menu.exec(self.dashboard.pending.mapToGlobal(self.dashboard.pending.rect().bottomLeft()))
        if not action:
            return
        key = action.data()
        if key in self.workspace.pages:
            self.workspace.setCurrentWidget(self.workspace.pages[key])
            return
        serial, stage, stamp = pending[key]
        box = QMessageBox(self)
        box.setWindowTitle("Незавершённая операция")
        box.setTextFormat(Qt.PlainText)
        box.setText(f"{counters.SECTION_TITLES[key]} · {serial or 'номер неизвестен'} · {stamp}\n"
                    f"Последний этап: {stage}. Сверьте номер и состояние устройства до продолжения.")
        box.setInformativeText("Открытие раздела не запускает запись. Если устройство уже проверено, снимите отметку.")
        review = box.addButton("Открыть раздел", QMessageBox.AcceptRole)
        dismiss = box.addButton("Снять отметку", QMessageBox.ActionRole)
        box.addButton("Отмена", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is dismiss:
            if not workflow.checkpoint(key):
                QMessageBox.warning(self, "Восстановление", "Не удалось снять отметку.")
            self.refresh_counters()
        elif box.clickedButton() is review:
            self.open_section(key)
            if key == "camera" and serial and key in self.workspace.pages:
                camera = self.modules[key]
                if QMessageBox.question(self, "Сверка камеры", f"Сверить камеру {serial} с профилем и исправить "
                                       "расхождения? Возможна запись прошивки. Подключите только эту камеру.",
                                       QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
                    camera.start(start_step="login", continuous=False, expected_serial=serial)

    def open_history(self):
        from .history_dialog import HistoryDialog
        dialog = HistoryDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def open_diag(self):
        from .diag import DiagDialog
        DiagDialog(self).exec()

    def _build_counters(self):
        """Счётчики по разделам: крупно — сделано на этом месте, строкой ниже приглушённо — на всех копиях
        программы (сумма с сайта). Две строки групп: Камера (4 счётчика); Модуль связи, Мини-ПК, Роутер.
        «Сегодня» — на плитках разделов (здесь не повторяется)."""
        from .widgets import tabular_font
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        self._cnt_lay = lay
        lay.setContentsMargins(theme.S["lg"], theme.S["md"], theme.S["lg"], theme.S["md"])
        lay.setSpacing(theme.S["xs"])
        self.cnt_title = QLabel()
        self.cnt_title.setObjectName("caption")
        self.cnt_title.setWordWrap(True)
        lay.addWidget(self.cnt_title)
        grid = QGridLayout()
        grid.setHorizontalSpacing(theme.S["md"])
        grid.setVerticalSpacing(0)
        self._cnt_grid = grid
        self.cnt_values, self.cnt_all, self.cnt_pairs = {}, {}, {}
        # раскладка: (раздел, строка заголовка, первая колонка); счётчики раздела — подряд вправо
        place = {"camera": (0, 0), "manet": (2, 0), "minipc": (2, 2), "router": (2, 3)}
        for sec, title in counters.SECTIONS:
            row, col = place[sec]
            keys = [k for k, _l in counters.ITEMS if counters.SECTION_OF.get(k) == sec]
            cap = QLabel(title)
            cap.setObjectName("caption")
            grid.addWidget(cap, row, col, 1, len(keys))
            for i, key in enumerate(keys):
                cell = QWidget()
                cell.setObjectName("cntPair")
                v = QVBoxLayout(cell)
                v.setContentsMargins(0, 0, 0, theme.S["xs"])
                v.setSpacing(0)
                top = QHBoxLayout()
                top.setSpacing(6)
                num = QLabel("0")
                num.setObjectName("counterValue")
                num.setFont(tabular_font(12))
                lbl = QLabel(counters.SHORT.get(key, counters.LABELS[key]))
                lbl.setObjectName("muted")
                top.addWidget(num)
                top.addWidget(lbl)
                top.addStretch(1)
                v.addLayout(top)
                every = QLabel()
                every.setObjectName("cntAll")         # другим цветом и мельче, чем число этого места
                v.addWidget(every)
                cell.setToolTip(counters.LABELS[key])
                grid.addWidget(cell, row + 1, col + i)
                self.cnt_values[key], self.cnt_all[key], self.cnt_pairs[key] = num, every, cell
        for c in range(4):
            grid.setColumnStretch(c, 1)
        lay.addLayout(grid)
        return card

    def refresh_counters(self):
        items, since = counters.totals()
        every = counters.all_totals()
        fmt = counters.fmt_num
        for key, label, n in items:
            self.cnt_values[key].setText(fmt(n))
            self.cnt_all[key].setText("локально" if counters.local_only else counters.all_line(key, n, every))
            self.cnt_pairs[key].setToolTip(f"{label}: на этом месте {fmt(n)}; "
                                           + counters.all_line(key, n, every).replace("всего:", "на всех копиях:"))
        total = sum(n for _k, _l, n in items)
        start = f" с {since[8:10]}.{since[5:7]}.{since[:4]}" if since else ""
        text = f"Сделано на этом месте{start}: {fmt(total)}"
        if counters.local_only:
            text += " · локальный учёт Beta"
        elif every is not None:
            sums, copies, all_since, at = every
            text += f" · все копии ({copies} шт.) на {at[8:10]}.{at[5:7]} {at[11:16]}"
        else:
            text += " · все копии: данных с сайта пока нет (нужна связь с сервером и лицензия)"
        self.cnt_title.setText(text)
        today = counters.by_section()
        for key, tile in getattr(self, "tiles", {}).items():
            tile.set_today(*today.get(key, (0, 0)))
        hours = counters.hourly()
        self.chart.set_rows(hours)
        if not self.dashboard.isHidden():
            self.dashboard.show_totals(items, every)
            self.dashboard.refresh(today, hours)

    def open_massping(self):
        """MassPing — отдельный процесс (tkinter): своё окно на рабочем столе, не мешает разделам. Уже открыт —
        второй запуск просто покажет его окно (MassPing.InstanceLink)."""
        import subprocess
        cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(app_dir(), "main.py")]
        try:
            subprocess.Popen([*cmd, "--massping", str(os.getpid())], cwd=app_dir(), close_fds=True)
        except OSError as e:
            QMessageBox.warning(self, "Масс-пингер", f"Не удалось открыть: {e}")

    def open_shift(self):
        from .shift import ShiftDialog
        ShiftDialog(self).exec()

    def refresh(self):
        self.refresh_counters()
        try:
            lic = current()
            allowed = set(lic.modules)
            left = lic.days_left()
            self.lic.setText(f"Лицензия до {lic.until:%d.%m.%Y}, осталось {left} дн. Код ПК: {machine_code()}")
            self._chip(self.lic_chip, "warn" if left <= 7 else "ok",
                       f"Скоро истекает: {left} дн." if left <= 7 else f"Лицензия активна: {left} дн.")
        except LicenseError as e:
            allowed = set()
            self.lic.setText(f"Лицензия: {e}. Код ПК: {machine_code()}")
            self._chip(self.lic_chip, "err", "Лицензия не действует")
        for key, title, hint in SECTIONS:
            granted = key in NO_LICENSE_SECTIONS or key in allowed
            self.tiles[key].set_licensed(granted)
            self.dashboard.set_access(key, granted)

    @staticmethod
    def _chip(label, tone, text):
        """Чип статуса: цвета задаёт QSS по свойству tone (ok / warn / err)."""
        label.setText(text)
        theme.set_state(label, "tone", tone)

    def choose_theme(self):
        """Меню тем: те же, что на сайте."""
        menu = QMenu(self)
        now = load_shell().get("theme", "classic")
        from appearance import THEMES
        for key, title in THEMES.items():
            if key == next(iter(theme.skins.SKINS), None):
                menu.addSeparator()
            a = menu.addAction(icon(f"theme_{key}"), title + ("   ✓" if key == now else ""))
            a.triggered.connect(lambda _=False, k=key: self.set_theme(k))
        menu.exec(self.btn_theme.mapToGlobal(self.btn_theme.rect().topLeft())
                  - QPoint(0, menu.sizeHint().height() + 4))

    def set_theme(self, mode):
        theme.set_mode(mode)
        theme.apply(QApplication.instance())         # QSS-часть обновляется сразу
        sh = load_shell()
        sh["theme"] = mode
        try:
            save_shell(sh)
        except OSError as e:
            QMessageBox.warning(self, "Тема", f"Тема применена, но не сохранилась: после выхода вернётся прежняя.\n\n{e}")
        self._sync_theme_button()
        self.refresh()                                # цвета статусов плиток — из новой палитры
        if any(m in sys.modules for m in ("flasher.gui", "manet.gui", "minipc.gui", "routerflash.gui")):
            QMessageBox.information(self, "Тема", "Тема применена. Открытые разделы полностью обновят цвета "
                                    "после перезапуска программы.")

    def toggle_sound(self, on):
        sound.set_enabled(on)
        sh = load_shell()
        sh["sound"] = bool(on)
        try:
            save_shell(sh)
        except OSError:
            pass
        if on:
            sound.ok()                                # услышать, что звук есть

    def _sync_theme_button(self):
        self.btn_theme.setText("Тема ▴")

    def _busy_now(self):
        """Идёт операция (прошивка) или открыт раздел — установка обновления ждёт."""
        return busy.is_busy() or bool(self.workspace.pages) or any(w is not None and w.isVisible() for w in self.modules.values())

    def _close_sections(self):
        """Обязательное обновление: закрыть открытые разделы. False — какой-то раздел отказался (идёт операция)."""
        if not self.workspace.close_all():
            return False
        for w in list(self.modules.values()):
            if w is not None and w.isVisible() and not w.close():
                return False
        return True

    def _show_login(self):
        team = session.team()
        if team:
            self._chip(self.who_chip, "ok", "Вход выполнен")
            self.who.setText("Работают: " + ", ".join(n for n, _ in team)
                             + " — вход действует во всех разделах")
            self.btn_login.setText("Сменить…")
        else:
            self._chip(self.who_chip, "warn", "Вход не выполнен")
            self.who.setText("Войдите один раз — разделы не будут спрашивать ФИО и ПИН")
            self.btn_login.setText("Войти…")
        self.btn_logout.setVisible(bool(team))

    def login(self):
        from .login import LoginDialog
        try:
            modules = set(current().modules)
        except LicenseError:
            modules = set()
        try:
            d = LoginDialog(modules, self)
        except Exception as e:                       # noqa: BLE001 — настройки сайта недоступны
            QMessageBox.warning(self, "Вход", f"Окно входа не открылось: {e}")
            return
        d.exec()

    def logout(self):
        if busy.is_busy():
            QMessageBox.warning(self, "Выход", "Идёт операция — выйти можно после её окончания.")
            return
        session.clear()

    def enter_key(self):
        from . import station_key                  # ключ станции (сайт учёта) — в том же окне
        LicenseDialog(None, "", self, station=station_key).exec()   # ключ лицензии и ключ станции
        self.refresh()

    def authorize(self, key):
        if self.updates.blocked():
            QMessageBox.warning(self, "Обновление", "Требуется обновление программы — установите его, "
                                "чтобы открыть раздел.")
            return False
        if key not in NO_LICENSE_SECTIONS and not ensure_license(self, key):
            self.refresh()
            return False
        return True

    def open_section(self, key):
        if self._return_pending or key not in self.tiles or (busy.is_busy() and not self.workspace.pages):
            return
        if not self.authorize(key):
            return
        self.dashboard.detect.setChecked(False)
        if key in self.workspace.pages:
            self.workspace.setCurrentWidget(self.workspace.pages[key])
            return
        self.refresh()
        w = self.modules.get(key)
        if w is not None and w.isVisible():
            w.raise_()
            w.activateWindow()
            return
        err = None
        with theme.wait_cursor():                 # раздел загружается несколько секунд — часики, а не «зависание»
            try:
                w = {"camera": self._open_camera, "manet": self._open_manet, "minipc": self._open_minipc,
                     "router": self._open_router}[key]()
            except Exception as e:                # noqa: BLE001
                errorreport.report(e, section=key)
                err = e
        if err is not None:
            QMessageBox.critical(self, module_title(key), f"Раздел не открылся:\n{err!r}")
            return
        if w is not None:
            self.modules[key] = w
            if self.interface.currentIndex() == 0:
                self.workspace.attach(key, w)
                return
            self._return_pending = True
            QApplication.instance().installEventFilter(self)
            self.hide()
            self.watch.start(0)

    # Оформление общее (theme.apply в run()): раздел ничего не ставит на приложение.
    @staticmethod
    def _fill_size(w, screen=None):
        """Окно раздела — на всю доступную область экрана (с учётом панели задач), до 2560×1440, по центру.
        screen — экран стартового окна (по умолчанию — основной): раздел открывается на том же мониторе.
        На маленьких экранах размер тот же, что и раньше (1256×744 на 1280×800 — без прокрутки)."""
        scr = (screen or QGuiApplication.primaryScreen()).availableGeometry()
        w.resize(min(2560, scr.width() - 24), min(1440, scr.height() - 16))
        w.move(scr.x() + max(0, (scr.width() - w.width()) // 2), scr.y() + max(0, (scr.height() - w.height()) // 2))

    def _place(self, w, key):
        """Положение и размер окна раздела: сохранённые (если помещаются на свой монитор), иначе — на весь
        экран стартового окна. Запоминаются при закрытии (uti/geometry.py). True — взято сохранённое."""
        geometry.remember(w, key)
        if geometry.restore(w, key):
            return True
        self._fill_size(w, self.screen())         # и Камере на малом экране: развернётся на этом мониторе
        return False

    def _open_camera(self):
        from flasher.gui import MainWindow, show_main
        from flasher.settings import Settings
        w = MainWindow(Settings.load())
        if self.interface.currentIndex() == 0:
            return w
        self._place(w, "camera")                  # маленький экран show_main() показывает развёрнутым
        show_main(w)
        if hasattr(w, "btn_max"):
            w.btn_max.setText("❐" if w.isMaximized() else "☐")
        return w

    def _open_router(self):
        from routerflash.gui import MainWindow
        w = MainWindow()
        if self.interface.currentIndex() == 0:
            return w
        self._place(w, "router")
        w.show()
        return w

    def _open_manet(self):
        from manet.gui import MainWindow
        w = MainWindow()
        if self.interface.currentIndex() == 0:
            return w
        self._place(w, "manet")
        w.show()
        return w

    def _open_minipc(self):
        from minipc.gui import MainWindow
        w = MainWindow()
        if self.interface.currentIndex() == 0:
            return w
        self._place(w, "minipc")
        w.show()
        return w

    def closeEvent(self, e):
        """Закрыли стартовое окно — выход из программы (если раздел не ведёт прошивку — он спросит сам)."""
        if not self._close_sections():
            e.ignore()
            self.upd_status.setText("Завершите операции в открытых разделах перед выходом.")
            return
        self._return_pending = False
        QApplication.instance().removeEventFilter(self)
        self.watch.stop()
        self.updates.stop_background()
        e.accept()
        QApplication.instance().quit()

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Hide and isinstance(obj, QWidget) and obj.isWindow()
                and self._return_pending):
            self.watch.start(0)
        return False

    def _check_return(self):
        if not self._return_pending or self.isVisible():
            return
        others = [w for w in QApplication.topLevelWidgets()
                  if w is not self and w.isVisible() and w.isWindow() and not w.inherits("QMenu")]
        if not others:
            self._return_pending = False
            QApplication.instance().removeEventFilter(self)
            self.refresh()
            self.show()
            self.raise_()
            self.updates.check_async()                # новые операции раздела — на сайт, общий счётчик обновится


def run():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("UTIFlasher" if RELEASE else "UTIFlasher.Beta")
        except Exception:                         # noqa: BLE001
            pass
    from appearance import register_station_themes
    register_station_themes()
    app = QApplication.instance() or QApplication(sys.argv)
    theme.set_mode(load_shell().get("theme", "classic"))
    theme.apply(app)                              # одна тема на все окна программы
    app.setQuitOnLastWindowClosed(False)          # закрыли раздел — программа не выходит, вернётся стартовое окно
    icon = asset("icon.ico")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    w = StartWindow()
    app.aboutToQuit.connect(w.updates.stop_background)
    geometry.remember(w, "start")                 # положение стартового окна — как в прошлый раз (если влезает)
    geometry.restore(w, "start")
    w.show()
    if RELEASE:
        from .cleanup import start_background_cleanup
        QTimer.singleShot(5000, w, start_background_cleanup)
    code = app.exec()
    hard_exit(code)


def hard_exit(code=0):
    """Завершить процесс сразу. Фоновые потоки разделов (нейросеть/OpenCV камеры, пинг, обучение) не дают
    процессу выйти обычным путём — 2026-11-20 exe оставался висеть в процессах после выхода."""
    sys.stdout and sys.stdout.flush()
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = wintypes.HANDLE          # без этого 64-битный дескриптор обрезается,
        k.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]   # и TerminateProcess не срабатывает
        k.TerminateProcess(k.GetCurrentProcess(), int(code) & 0xFFFFFFFF)
    os._exit(int(code))
