"""
Считыватель номера камеры — место сборки кронштейна с камерой.

Камера подключена по LAN → «Считать номер» (вход в камеру тем же способом, что у флешера,
запрос magicBox.getSerialNo) → номер подставляется сам, сайт показывает, кто камеру прошил →
оператор заполняет поля вкладки «Кронштейн с камерой» → «Записать на сайт».

Окно программы CameraFlasher.exe: кнопка «Считыватель» во флешере, CameraFlasher.exe --reader
или «Открывать считыватель при запуске» в настройках. Кнопка «Проверить камеру» — проверка как
итоговая у флешера (без стрелки); не прошита — флешер прошивает с нужного этапа.
Настройки (адрес сайта, ключ станции, пароли камеры) — общие с флешером.
"""

import html
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QScrollArea, QSplitter, QCompleter, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from . import camera_api as ca
from . import site
from . import version_string
from .gui import (C, FW_TITLES, FitDialog, fw_summary, OperatorDialog, SiteFlushThread, SiteSettingsBox, available_geometry,
                  caption, card, dark_titlebar, play_sound, queue_reason, scrollable, team_label)
from .gui.common import set_tone, uw
from .settings import Settings

FIELDS = [("camera_status", "Камера"), ("night_camera_status", "Ночная камера"),
          ("speed_sensor_status", "Датчик скорости"), ("suspension_status", "Подвес камеры")]


def camera_ips(s, typed=""):
    """Где искать камеру: вписанный адрес, новый (после прошивки), заводской — без повторов."""
    return [a for a in dict.fromkeys([typed.strip(), s.new_ip, s.old_ip]) if a]


def seen_head(chain):
    """«Уже был на проверке» по записям сайта: (строка, тон). Прошивка — не повтор: считаются сборки кронштейна,
    а код неисправности (его отдаёт обновлённый сайт) важен в последней записи любой вкладки."""
    done = [c for c in chain if c.get("sheet") == site.BRACKET_SHEET]
    fault = (chain[-1].get("fault_code") or "") if chain else ""
    parts = []
    if done:
        n = len(done)
        parts.append(f"Уже был на проверке {n} {'раза' if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else 'раз'}")
    if fault:
        parts.append(f"последняя запись — неисправность: {fault}")
    text = ", ".join(parts)
    return text[:1].upper() + text[1:], "warn" if parts else ""


def read_serial(ip, s):
    """Номер камеры: вход новым паролем, затем заводским (камера могла быть не прошита).
    ip — адрес или список адресов: берётся первый отвечающий. Возвращает (номер, адрес)."""
    ips = [ip] if isinstance(ip, str) else list(ip)
    found = next((a for a in ips if a and ca.is_online(a)), None)
    if not found:
        raise ca.CameraError(f"Камера не отвечает ни на {', ни на '.join(ips)}" if len(ips) > 1
                             else f"Камера не отвечает на {ips[0] if ips else '—'}")
    ip = found
    last = None
    pwds = [p for p in dict.fromkeys([s.password, s.factory_password]) if p]     # без повторов и пустых
    if not pwds:
        raise ca.CameraError("Не заданы пароли камеры — введите их в настройках")
    for pwd in pwds:
        cam = ca.Camera(ip)
        try:
            cam.login(s.admin_user, pwd)
            try:
                return cam.serial(), ip
            finally:
                cam.logout()
        except ca.CameraError as e:
            last = e
            if e.code != ca.WRONG_PASSWORD:
                break
    raise last or ca.CameraError("Не удалось войти в камеру")


class ReaderSettings(FitDialog):
    def __init__(self, s: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройки считывателя")
        self.s = s
        form = QFormLayout(scrollable(self))
        form.addRow(caption("Камера (ищется сама на обоих адресах)"))
        self.ip = QLineEdit(s.new_ip or "")
        self.old_ip = QLineEdit(s.old_ip or "")
        for w in (self.ip, self.old_ip):           # адреса — только с сайта («Профиль камер»)
            w.setEnabled(False)
            w.setToolTip("Задаётся на сайте: «Профиль камер»")
        self.user = QLineEdit(s.admin_user)
        self.pwd = QLineEdit(s.password)
        self.pwd.setEchoMode(QLineEdit.Password)
        form.addRow("Новый IP (после прошивки)", self.ip)
        form.addRow("Заводской IP", self.old_ip)
        form.addRow("Пользователь", self.user)
        form.addRow("Пароль", self.pwd)
        self.start_reader = QCheckBox("Открывать считыватель при запуске программы")
        self.start_reader.setChecked(s.start_mode == "reader")
        form.addRow("", self.start_reader)
        self.checks_upload = QCheckBox("Снимки проверки и оценку ИИ отправлять на сервер обучения")
        self.checks_upload.setChecked(bool(getattr(s, "checks_upload", True)))
        self.checks_upload.setToolTip("Сайт УТИ, по ключу станции" if s.sync_via_site else
                                      f"Сервер: {s.sync_host}, папка {s.sync_dir}/checks")
        form.addRow("", self.checks_upload)
        self.site_box = SiteSettingsBox(s, form)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def apply(self):
        self.s.admin_user = self.user.text().strip()
        self.s.password = self.pwd.text()
        self.s.start_mode = "reader" if self.start_reader.isChecked() else "flasher"
        self.s.checks_upload = self.checks_upload.isChecked()
        self.site_box.apply()


class _Bus(QObject):
    read_done = Signal(str, str, object, str)  # номер, ошибка, цепочка с сайта (list | str), найденный IP
    sent = Signal(bool, str)
    employees = Signal(list)                   # сотрудники с сайта — для «Кто собирал кронштейн»
    codes = Signal(list, str)                  # коды неисправностей с сайта (или сохранённые) + ошибка связи
    checked = Signal(object, object)           # результат проверки камеры (dict), цепочка с сайта
    fw_checked = Signal(str, object)           # какая прошивка (day / thermal), результат (dict) или текст ошибки
    check_log = Signal(str, str)               # строки проверки — в журнал по мере выполнения
    check_passed = Signal(str, int)
    ready = Signal(str, str)                   # индикатор: состояние (ready | booting | offline), адрес
    early_serial = Signal(str, str)            # «Проверить камеру»: номер и адрес — сразу, до проверки
    chain_ready = Signal(str, object)          # цепочка с сайта для номера (в фоне)


class ReaderWindow(QWidget):
    def __init__(self, settings=None, flasher=None):
        super().__init__()
        self.s = settings or Settings.load()     # открыт из флешера — общие настройки
        from . import profile as cam_profile      # адреса камеры — только из профиля сайта (последняя копия)
        cam_profile.apply(self.s)
        self.flasher = flasher
        self.setWindowTitle(f"Считыватель камеры {version_string()}")
        scr = available_geometry()                       # под экран: не выше рабочей области
        self.resize(min(1060, scr.width() - 20), min(780, scr.height() - 60))
        self.setMinimumSize(380, 480)
        self.operator = None
        self.pins = {}
        from .gui import shared_login
        if shared_login():                   # общий вход из стартового окна
            shared_login()[1].subscribe(self._shared_changed)
            QTimer.singleShot(0, self._shared_changed)
        self.busy = False
        self.bus = _Bus()
        self.bus.read_done.connect(self._read_done)
        self.bus.sent.connect(self._sent)
        self.bus.checked.connect(self._check_done)
        self.bus.check_log.connect(self.log)
        self._check_id = 0
        self.bus.check_passed.connect(self._show_check_passed)
        self.bus.fw_checked.connect(self._fw_done)
        self.bus.early_serial.connect(self._early_serial)
        self.bus.chain_ready.connect(lambda sn, ch: self._show_chain(ch) if self.serial.text().strip() == sn else None)
        self.flusher = None
        self.flash_codes = []
        self._build()
        self.timer = QTimer(self, interval=60_000, timeout=self.flush)
        self.timer.start()
        self._show_operator()
        self.bus.employees.connect(self._fill_employees)
        self.bus.codes.connect(self._fill_codes)
        threading.Thread(target=self._load_employees, daemon=True).start()
        # индикатор «камера готова к проверке»: раз в 2 с, адреса — параллельно, без попыток входа
        self._probing = False
        self.bus.ready.connect(self._show_ready)
        self.ready_timer = QTimer(self, interval=2000, timeout=self._probe)
        self.ready_timer.start()
        QTimer.singleShot(300, self._probe)
        # общее обучение (когда флешер не открыт): модель — с сервера, у тренера — приём проверок
        self.syncer = None
        self.sync_failed = False
        self.sync_timer = QTimer(self, interval=max(60, int(self.s.sync_interval or 600)) * 1000,
                                 timeout=self._sync)
        self.sync_timer.start()
        QTimer.singleShot(8000, self._sync)

    def _load_employees(self):
        try:
            names = site.Site(self.s, timeout=5).employees() if self.s.site_enabled else []
        except site.SiteError:
            names = []
        self.bus.employees.emit(names)
        codes, err = site.fault_codes_cached(self.s, site.BRACKET_SHEET) if self.s.site_enabled else ([], "")
        self.bus.codes.emit(codes, err or "")
        if self.s.site_enabled:
            self.flash_codes = site.fault_codes_cached(self.s, site.FLASH_SHEET)[0]

    def _fill_codes(self, codes, err):
        cur = self.fault.currentText()
        self.fault.clear()
        self.fault.addItem("", "")
        for fault in codes:
            text = f"{fault['code']} — {fault.get('description') or ''}"
            if fault.get("group"):
                text += f"({fault['group']})"
            self.fault.addItem(text, fault["code"])
        self.fault.setCurrentText(cur)
        summary = f"Справочник: {len(codes)} кодов" if codes else "Справочник кодов пуст"
        if err:
            source = "сохранённый, " if codes else ""
            summary += f" — {source}сайт недоступен ({err})"
        self.fault_info.setText(summary + ". Можно вписать неисправность словами — сайт подберёт код.")

    def fault_value(self):
        """Что отправить: код выбранного пункта или вписанный текст (код или описание)."""
        text = self.fault.currentText().strip()
        i = self.fault.findText(text)
        return (self.fault.itemData(i) or "") if i >= 0 else text

    def _fill_employees(self, names):
        cur = self.assembled_by.currentText()
        self.assembled_by.clear()
        self.assembled_by.addItems([""] + list(names))
        self.assembled_by.setCurrentText(cur)

    # ---------- разметка ----------
    def _build(self):
        # шапка; ниже — разделитель: слева форма (прокрутка), справа журнал — он виден всегда.
        # Узкое окно — форма сверху, журнал снизу (см. resizeEvent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(12)
        form_w = QWidget()
        root = QVBoxLayout(form_w)
        root.setContentsMargins(0, 0, 6, 0)
        root.setSpacing(12)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(form_w)
        area.setMinimumWidth(340)

        head = QHBoxLayout()
        t = QLabel("Кронштейн с камерой")
        t.setObjectName("title")
        head.addWidget(t)
        head.addStretch(1)
        self.btn_operator = QPushButton()
        self.btn_operator.setObjectName("pill")
        self.btn_operator.clicked.connect(self.login_operator)
        self.btn_settings = QPushButton("Настройки")
        self.btn_settings.setObjectName("pill")
        self.btn_settings.clicked.connect(self.open_settings)
        self.btn_flasher = QPushButton("Флешер")
        self.btn_flasher.setObjectName("pill")
        self.btn_flasher.setToolTip("Прошивка камер — окно этой же программы")
        self.btn_flasher.clicked.connect(lambda: self.open_flasher())
        head.addWidget(self.btn_operator)
        head.addWidget(self.btn_flasher)
        head.addWidget(self.btn_settings)
        outer.addLayout(head)

        cam, cl = card()
        cl.addWidget(caption("Камера"))
        # адрес не вводится: программа сама ищет камеру на новом и на заводском IP
        self.ip = QLabel()
        self.ip.setObjectName("subtitle")
        self.ip.setToolTip("Камера ищется сама: на новом IP (после прошивки) и на заводском.\n"
                           "Адреса — в настройках (кнопка «Настройки»)")
        self._show_ip_hint()
        cl.addWidget(self.ip)
        self.ready_pill = QLabel("○  Ищу камеру…")
        self.ready_pill.setObjectName("chip")             # статус — залитый чип (цвет по tone, QSS)
        self.ready_pill.setProperty("size", "lg")
        self.ready_pill.setAlignment(Qt.AlignCenter)
        self.ready_pill.setMinimumHeight(34)
        self._ready_state = None
        self._show_ready("offline", "")
        cl.addWidget(self.ready_pill)
        row = QHBoxLayout()
        # основное действие окна — «Записать на сайт» (заливка акцентом); считать и проверить — контрастные
        # с рамкой акцента (action в общей теме): обычные вторичные сливались с карточкой
        self.btn_read = QPushButton("Считать номер")
        self.btn_read.clicked.connect(self.read)
        self.btn_check = QPushButton("Проверить камеру")
        for b in (self.btn_read, self.btn_check):
            b.setObjectName("action")
            b.setMinimumHeight(38)
            row.addWidget(b, 1)
        cl.addLayout(row)
        row = QHBoxLayout()                               # только версия прошивки: быстро, ничего не запускает
        self.fw_buttons = {}
        for what, text in (("thermal", "Проверить ПО тепловизора"), ("day", "Проверить ПО дневной")):
            b = QPushButton(text)
            b.setObjectName("action")
            b.setMinimumHeight(38)
            b.setToolTip("Считать версию прошивки с камеры и сверить с нужной. Камера не меняется.")
            b.clicked.connect(lambda _=False, w=what: self.check_fw(w))
            self.fw_buttons[what] = b
            row.addWidget(b, 1)
        cl.addLayout(row)
        self.btn_check.setToolTip("Как итоговая проверка флешера (без стрелки и без перезагрузки): пароль, версия ПО,\n"
                                  "тепловизор, настройки, пользователь root, IP. Не прошита или не всё\n"
                                  "настроено — откроется флешер и прошьёт камеру с нужного этапа.")
        self.btn_check.clicked.connect(self.check)
        self.serial = QLineEdit()
        self.serial.setObjectName("serial")
        self.serial.setPlaceholderText("№ камеры — считается сам или впишите")
        # моноширинный шрифт — общий (theme.FONT_MONO), задан в QSS: QLineEdit#serial
        self.serial.editingFinished.connect(self._serial_edited)
        cl.addWidget(self.serial)
        self.thermal_sn = QLineEdit()
        self.thermal_sn.setReadOnly(True)
        self.thermal_sn.setPlaceholderText("S/N тепловизора — при проверке камеры")
        self.serial.textChanged.connect(self.thermal_sn.clear)
        thermal_row = QFormLayout()
        thermal_row.addRow("S/N тепловизора", self.thermal_sn)
        cl.addLayout(thermal_row)
        self.chain = QLabel("")
        self.chain.setWordWrap(True)
        self.chain.setObjectName("subtitle")
        cl.addWidget(self.chain)
        self._cam_lay = cl

        frm, fl = card()
        self._frm_lay = fl
        fl.addWidget(caption("Кронштейн"))
        form = QFormLayout()
        form.setSpacing(8)
        self._form = form
        self.bracket_sn = QLineEdit()
        self.bracket_sn.setPlaceholderText("необязательно")
        form.addRow("S/N кронштейна", self.bracket_sn)
        # кто собирал кронштейн — необязательно; не очищается между камерами (обычно один человек)
        self.assembled_by = QComboBox()
        self.assembled_by.setEditable(True)
        self.assembled_by.addItem("")
        self.assembled_by.lineEdit().setPlaceholderText("необязательно")
        form.addRow("Кто собирал кронштейн", self.assembled_by)
        self.combos = {}
        for name, label in FIELDS:
            cb = QComboBox()
            cb.addItems(site.STATUS_OPTIONS[name])
            self.combos[name] = cb
            form.addRow(label, cb)
        # код неисправности — как на сайте: выбрать из справочника (поиск по коду и описанию)
        # или вписать описание словами — сайт подставит код похожей неисправности или заведёт новый
        self.fault = QComboBox()
        self.fault.setEditable(True)
        self.fault.setInsertPolicy(QComboBox.NoInsert)
        self.fault.addItem("", "")
        self.fault.lineEdit().setPlaceholderText("нет — или выберите / впишите неисправность")
        comp = self.fault.completer()
        comp.setFilterMode(Qt.MatchContains)
        comp.setCompletionMode(QCompleter.PopupCompletion)
        self.fault_info = QLabel("")
        self.fault_info.setObjectName("subtitle")
        self.fault_info.setWordWrap(True)
        form.addRow("Код неисправности", self.fault)
        form.addRow("", self.fault_info)
        self.notes = QLineEdit()
        self.notes.setPlaceholderText("необязательно")
        form.addRow("Примечание", self.notes)
        fl.addLayout(form)
        self.btn_send = QPushButton("Записать на сайт")
        self.btn_send.setObjectName("start")
        self.btn_send.setMinimumHeight(40)
        self.btn_send.clicked.connect(self.send)
        fl.addWidget(self.btn_send)
        root.addWidget(frm)
        root.addStretch(1)

        # слева — камера и журнал под ней, справа — форма кронштейна: на ноутбуке 14" всё видно без прокрутки
        # (прокрутка формы остаётся только для совсем маленького окна)
        logc, ll = card()
        lh = QHBoxLayout()
        lh.addWidget(caption("Журнал"))
        lh.addStretch(1)
        b_clear = QPushButton("Очистить")
        b_clear.setObjectName("pick")
        b_clear.setToolTip("Очистить журнал")
        lh.addWidget(b_clear)
        ll.addLayout(lh)
        # общий журнал (uti/widgets.LogView): правый клик — копировать, сохранить; следует за работой
        self.log_view = uw.LogView(log_dir=self.s.logs_dir, name="считыватель", heading_size=16)
        self.log_view.setMinimumHeight(100)
        b_clear.clicked.connect(self.log_view.clear_log)
        ll.addWidget(self.log_view, 1)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(12)
        self._left_lay = lv
        lv.addWidget(cam)
        lv.addWidget(logc, 1)
        self._outer, self._root_lay = outer, root
        self._low = None

        self.split = QSplitter(Qt.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(left)
        self.split.addWidget(area)
        self.split.setStretchFactor(0, 4)
        self.split.setStretchFactor(1, 5)
        outer.addWidget(self.split, 1)
        uw.first_focus(self.btn_send)               # рамка фокуса — у основного действия, не у кнопки шапки

    def _apply_low(self, low):
        """Низкое окно (ноутбук 14"): плотнее отступы и строки формы — форма кронштейна без прокрутки."""
        if low == self._low:
            return
        self._low = low
        self._outer.setContentsMargins(12, 8, 12, 8) if low else self._outer.setContentsMargins(16, 14, 16, 14)
        self._outer.setSpacing(8 if low else 12)
        for lay in (self._root_lay, self._left_lay):
            lay.setSpacing(8 if low else 12)
        for lay in (self._cam_lay, self._frm_lay):
            lay.setContentsMargins(14, 8 if low else 12, 14, 8 if low else 12)
            lay.setSpacing(6 if low else 12)
        self._form.setSpacing(4 if low else 8)
        self.btn_send.setMinimumHeight(34 if low else 40)
        for b in (self.btn_read, self.btn_check, *self.fw_buttons.values()):
            b.setMinimumHeight(34 if low else 38)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if hasattr(self, "split"):
            self._apply_low(self.height() < 800)
        # узкое окно — журнал под формой, широкое — справа от неё
        orient = Qt.Horizontal if self.width() >= 900 else Qt.Vertical
        if hasattr(self, "split") and self.split.orientation() != orient:
            self.split.setOrientation(orient)
            if orient == Qt.Vertical:
                self.split.setSizes([max(300, self.height() * 3 // 5), max(160, self.height() * 2 // 5)])

    # ---------- индикатор «камера готова к проверке» ----------
    def _probe(self):
        if self._probing or not self.isVisible():
            return
        self._probing = True
        ips = camera_ips(self.s)

        def work():
            from concurrent.futures import ThreadPoolExecutor
            state, where = "offline", ""
            try:
                with ThreadPoolExecutor(max_workers=len(ips) or 1) as ex:
                    alive = list(ex.map(lambda ip: ca.camera_present(ip, self.s.admin_user), ips))
                where = next((ip for ip, ok in zip(ips, alive) if ok), "")
                if where:
                    state = "ready"
            finally:
                self._probing = False
                self.bus.ready.emit(state, where)
        threading.Thread(target=work, daemon=True).start()

    def _show_ready(self, state, ip):
        if self.busy:
            text, tone = "Идёт проверка / считывание…", "busy"
        elif state == "ready":
            text, tone = f"●  Камера готова к проверке  ·  {ip}", "ok"
        elif state == "booting":
            text, tone = f"◐  Камера загружается — подождите  ·  {ip}", "warn"
        else:
            text, tone = "○  Камера не подключена", ""
        self.ready_pill.setText(text)
        set_tone(self.ready_pill, tone)
        if state != self._ready_state and not self.busy:
            if state == "ready" and self._ready_state is not None:
                self.log(f"Камера на связи ({ip}) — можно проверять", "event")
                play_sound("connected")
            self._ready_state = state

    def _show_ip_hint(self, found=None):
        if found:
            self.ip.setText(f"Камера найдена на {found}")
            set_tone(self.ip, "ok")
        else:
            self.ip.setText("IP подбирается сам: " + " или ".join(camera_ips(self.s)))
            set_tone(self.ip, "")

    def log(self, msg, kind="info"):
        """Строка журнала (общий LogView). Подробности проверки — уровнем «note» (видны всегда)."""
        self.log_view.add(msg, "note" if kind == "info" else kind)

    # ---------- оператор / настройки ----------
    def _show_operator(self):
        left = len(site.pending())
        text = f"{team_label(self.operator)}" if self.operator else "Оператор: войти"
        self.btn_operator.setText(text + (f"· в очереди {left}" if left else ""))

    def _shared_changed(self):
        from .gui import shared_login
        team = shared_login()[1].team_for(site.BRACKET_SHEET)
        self.operator = [n for n, _ in team] or None
        if not team:
            self.pins.clear()                    # выход — ПИН забывается
        self.pins.update(dict(team))
        if hasattr(self, "btn_operator"):
            self._show_operator()

    def login_operator(self, *_):
        from .gui import shared_login
        sh = shared_login()
        if sh:
            team = sh[0].ask(self, site.BRACKET_SHEET, force=self.sender() is getattr(self, "btn_operator", None))
            if not team:
                return False
            result, offline = team, False
        else:
            d = OperatorDialog(self.s, site.BRACKET_SHEET, self, "Сборщик кронштейна")
            dark_titlebar(d)
            if not d.exec():
                return False
            result, offline = d.result, d.offline
        self.operator = [n for n, _ in result]
        self.pins.update(dict(result))
        self.s.site_operator = "; ".join(self.operator)
        self._save()
        self.log(f"Сборщики: {', '.join(self.operator)}" + (" (сайт недоступен — ПИН проверится при отправке)"
                                                 if offline else ""), "event")
        self._show_operator()
        self.flush()
        return True

    def open_settings(self):
        d = ReaderSettings(self.s, self)
        dark_titlebar(d)
        if d.exec():
            d.apply()
            self._show_ip_hint()
            self._save()
            self._show_operator()

    def _save(self):
        try:
            self.s.save()
        except OSError as e:
            self.log(f"Не удалось сохранить настройки: {e}", "warn")

    # ---------- считывание ----------
    def read(self):
        if self.busy:
            return
        ips = camera_ips(self.s)                         # новый IP, потом заводской — сам выбирает
        self._show_ip_hint()
        self.busy = True
        self._enable_checks(False)
        self.btn_read.setText("Считываю…")
        self._show_ready(self._ready_state, "")
        self.chain.setText("")
        s = self.s

        def work():
            sn, err, chain, found = "", "", None, ""
            try:
                sn, found = read_serial(ips, s)
            except Exception as e:                       # noqa: BLE001 — сеть, пароль
                err = str(e)
            if sn and s.site_enabled:
                chain = self._chain(sn)
            self.bus.read_done.emit(sn, err, chain, found)
        threading.Thread(target=work, daemon=True).start()

    def _chain(self, sn):
        try:
            return site.Site(self.s, timeout=5).camera(sn)
        except site.SiteError as e:
            return f"сайт: {e}"

    def _read_done(self, sn, err, chain, found=""):
        self.busy = False
        self._enable_checks(True)
        self.btn_read.setText("Считать номер")
        if err:
            self.log(f"Номер не считан: {err}", "error")
            play_sound("error")
            return
        self.serial.setText(sn)
        self._show_ip_hint(found)
        self.log(f"Камера {sn} (на {found})" if found else f"Камера {sn}", "ok")
        play_sound("connected")
        self._show_chain(chain)

    def _serial_edited(self):
        sn = self.serial.text().strip()
        if sn and self.s.site_enabled and not self.busy:
            self._show_chain(self._chain(sn))

    def _show_chain(self, chain):
        if chain is None:
            self.chain.setText("")
        elif isinstance(chain, str):
            self.chain.setText(chain)
        elif not chain:
            self.chain.setText("Внимание: на сайте этой камеры ещё нет — прошивка не записана")
            set_tone(self.chain, "warn")
            return
        else:
            lines = [f"{c['date']}  {c['title']}: {', '.join(c['workers']) or '—'}"
                     + (f" (кронштейн {c['serial_number']})" if c.get("serial_number") else "") for c in chain]
            head, tone = seen_head(chain)
            self.chain.setText("\n".join(([head] if head else []) + lines))
            set_tone(self.chain, tone)
            return
        set_tone(self.chain, "")

    # ---------- только версия прошивки: тепловизор или дневная камера ----------
    def check_fw(self, what):
        if self.busy:
            return
        if self.flasher and self.flasher.worker and self.flasher.worker.isRunning():
            QMessageBox.information(self, "Проверка", "Флешер сейчас прошивает камеру — дождитесь окончания.")
            return
        self.busy = True
        self._enable_checks(False)
        self.log(f"{FW_TITLES[what]}: считываю версию", "event")
        if what == "thermal":
            self.thermal_sn.clear()
        s = self.s

        def work():
            from . import pipeline
            try:
                res = pipeline.check_firmware(s, what)
            except Exception as e:                       # noqa: BLE001 — сеть, камера
                res = str(e)
            self.bus.fw_checked.emit(what, res)
        threading.Thread(target=work, daemon=True).start()

    def _enable_checks(self, on):
        self.btn_send.setEnabled(on)
        for b in (self.btn_read, self.btn_check, *self.fw_buttons.values()):
            b.setEnabled(on)

    def _fw_done(self, what, res):
        self.busy = False
        self._enable_checks(True)
        if not isinstance(res, str):
            if res["serial"] != self.serial.text().strip():      # другая камера — её номер и история
                self.serial.setText(res["serial"])
                self._serial_edited()
            self._show_ip_hint(res["ip"])
            if what == "thermal":
                self.thermal_sn.setText(res.get("thermal_serial", ""))
        kind, title, text = fw_summary(what, res)
        if what == "thermal" and not isinstance(res, str):
            text += "\nS/N тепловизора: " + (self.thermal_sn.text() or "не получен")
        self.log(f"{title}. " + text.replace("\n", " · "), kind)
        play_sound({"ok": "ok", "warn": "attention", "error": "error"}[kind])
        self._result_box(kind, title, text, {})

    # ---------- проверка камеры (как итоговая у флешера, без стрелки) ----------
    def check(self):
        if self.busy:
            return
        if self.flasher and self.flasher.worker and self.flasher.worker.isRunning():
            QMessageBox.information(self, "Проверка", "Флешер сейчас прошивает камеру — дождитесь окончания.")
            return
        self.busy = True
        self._enable_checks(False)
        self.btn_check.setText("Проверяю…")
        self._check_id += 1
        self.thermal_sn.clear()
        self._show_ready(self._ready_state, "")
        self.chain.setText("")
        self.log("Проверка камеры", "event")
        from copy import deepcopy
        s = deepcopy(self.s)

        def work():
            from . import pipeline, profile
            profile_error = ""
            prof = None
            if s.profile_from_site:
                try:
                    if not s.site_enabled:
                        raise ValueError("сайт отключён")
                    prof, _ = profile.download(s)
                    profile.apply(s, prof)
                    if not profile.overridden(s, "thermal_fw"):
                        raise ValueError("в профиле нет файла ПО тепловизора")
                except Exception as exc:
                    profile_error = f"Не удалось подтвердить актуальный профиль: {exc}"
            # номер — сразу (как «Считать номер»): не ждать конца проверки и не нажимать дважды
            try:
                sn, found = read_serial(camera_ips(s), s)
                self.bus.early_serial.emit(sn, found)
            except Exception:                            # noqa: BLE001 — причину покажет проверка
                pass
            try:
                res = pipeline.check_camera(s, log=lambda m, k="info": self.bus.check_log.emit(str(m), k))
                if prof and not profile_error:
                    res["reader_profile"] = prof
                if profile_error and not res.get("error"):
                    res["error"] = profile_error
                if not res.get("error") and res.get("versions_ok", {}).get("Тепловизор") is None:
                    res["error"] = "Не удалось сверить ПО тепловизора. Проверьте версию в имени файла прошивки."
            except Exception as e:                       # noqa: BLE001 — сеть, камера
                res = {"error": f"Сбой проверки: {e}", "serial": "", "results": [], "start_step": None}
            chain = self._chain(res["serial"]) if res.get("serial") and s.site_enabled else None
            if res.get("images"):                        # оценка снимков ИИ — до окна итога
                from . import checks
                try:
                    res["ai"] = checks.analyze(s, res["images"])
                    for name, verdict, detail in checks.summary(res["ai"]):
                        self.bus.check_log.emit(f"ИИ, {name}: {verdict}" + (f" ({detail})" if detail else ""),
                                                "ok" if verdict == "хорошо" else "warn")
                    if getattr(s, "checks_upload", True):
                        res["rec"] = checks.enqueue(res, res["ai"], version_string())
                except Exception as e:                   # noqa: BLE001 — ИИ не должен мешать проверке
                    self.bus.check_log.emit(f"ИИ: снимки не оценены ({e})", "warn")
            self.bus.checked.emit(res, chain)
            auto_flash = not res.get("error") and res.get("versions_ok", {}).get("Тепловизор") is False
            if auto_flash:
                self._upload_checks()
        threading.Thread(target=work, daemon=True).start()

    def _early_serial(self, sn, ip):
        self.serial.setText(sn)
        self._show_ip_hint(ip)
        self.log(f"Камера {sn} (на {ip}) — идёт проверка…", "ok")
        play_sound("connected")
        if self.s.site_enabled:                          # кто прошивал — тоже сразу, в фоне
            threading.Thread(target=lambda: self.bus.chain_ready.emit(sn, self._chain(sn)), daemon=True).start()

    def _check_done(self, res, chain):
        from .settings import STEP_TITLES
        self.busy = False
        self._enable_checks(True)
        self.btn_check.setText("Проверить камеру")
        if res.get("reader_profile"):
            from . import profile
            profile.apply(self.s, res["reader_profile"])
        if res.get("serial"):
            self.serial.setText(res["serial"])
            self.thermal_sn.setText(res.get("thermal_serial", ""))
            self._show_chain(chain)
        self._show_ip_hint(res.get("ip"))
        step = res.get("start_step")
        sn = res.get("serial", "")
        if sn and not res.get("error"):
            _count("camera_check", sn)
        if res.get("error"):
            self.log(res["error"], "error")
            play_sound("error")
            self._result_box("error", "Камеру проверить не удалось", res["error"], res)
            return
        if (res.get("versions_ok") or {}).get("Тепловизор") is False:
            if not sn:
                self.log("Нет S/N камеры — автопрошивка отменена", "error")
                return
            self.log(f"Камера {sn}: ПО тепловизора отличается от профиля. Запускаю перепрошивку.", "warn")
            self.open_flasher(start_step="login", expected_serial=sn)
            return
        if not step:
            play_sound("ok")
            self._result_box("ok", "Всё настроено и прошито", f"Камера {sn}", res)
            return
        only = res.get("only")
        what = (("этапы: " + ", ".join(STEP_TITLES.get(st, st) for st in only)) if only
                else f"с этапа «{STEP_TITLES.get(step, step)}»")
        self.log(f"Камера {sn} не прошита или настроена не полностью — запускаю флешер, {what}", "warn")
        play_sound("attention")
        self._result_box("warn", "Камера не прошита или настроена не полностью",
                         f"Камера {sn}: запущена прошивка, {what}.", res)
        self.open_flasher(start_step=step, only=only)

    def _result_box(self, kind, title, text, res):
        """Итог проверки — окно на экране: крупный заголовок цветом и список пунктов [OK] / ✖."""
        icon = {"ok": "✔", "warn": "!", "error": "✖"}[kind]
        d = FitDialog(self)
        d.setWindowTitle("Проверка камеры")
        d.setMinimumWidth(480 if not res.get("images") else 640)
        lay = QVBoxLayout(d)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        head = QLabel(f"{icon}  {title}")
        head.setWordWrap(True)
        head.setObjectName("resultHead")                 # крупный итог; цвет — по tone (общий QSS)
        head.setProperty("tone", {"ok": "ok", "warn": "warn", "error": "err"}[kind])
        lay.addWidget(head)
        sub = QLabel(text)
        sub.setWordWrap(True)
        sub.setObjectName("rowTitle")
        lay.addWidget(sub)
        if res.get("thermal_serial"):
            lay.addWidget(QLabel("S/N тепловизора: " + res["thermal_serial"]))
        if res.get("versions"):                      # прошивки дневной камеры и тепловизора — всегда на виду
            same = res.get("versions_ok") or {}
            mark = {True: ("✔ ", C["green"], " — соответствует"), False: ("✖ ", C["red"], " — не соответствует")}

            def line(n, v):
                icon, color, word = mark.get(same.get(n), ("", "", ""))
                t = html.escape(f"{icon}Прошивка — {n.lower()}: {v}{word}")
                return f'<span style="color:{color}">{t}</span>' if color else t
            ver = QLabel("<br>".join(line(n, v) for n, v in res["versions"]))
            ver.setTextFormat(Qt.RichText)
            ver.setWordWrap(True)
            ver.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lay.addWidget(ver)
        imgs = res.get("images") or []
        if imgs:                                     # снимки дневной и ночной камеры, клик — крупно
            from .gui import ImageTile
            scr = available_geometry(self)
            h = max(150, min(260, scr.height() // 4))
            pics = QHBoxLayout()
            pics.setSpacing(12)
            for title, path in imgs:
                pics.addWidget(ImageTile(path, title, h))
            lay.addLayout(pics)
        ai_rows = []
        if res.get("ai"):
            from . import checks
            ai_rows = checks.summary(res["ai"])
        if ai_rows:
            vc = {"хорошо": C["green"], "брак": C["red"]}
            lbl = QLabel("<b>Оценка ИИ:</b><br>" + "<br>".join(
                f'{name}: <span style="color:{vc.get(v, C["amber"])}; font-weight:700">{v}</span>'
                + (f' <span style="color:{C["muted"]}">— {d}</span>' if d else "") for name, v, d in ai_rows))
            lbl.setTextFormat(Qt.RichText)
            lbl.setWordWrap(True)
            lay.addWidget(lbl)
        rows = res.get("results") or []
        if rows:
            items = "<br>".join(
                f'<span style="color:{C["green"] if ok else C["red"]}">{"✔" if ok else "✖"}</span> {name}'
                + (f' <span style="color:{C["muted"]}">— {detail}</span>' if detail else "")
                for name, ok, detail in rows)
            lst = QLabel(items)
            lst.setTextFormat(Qt.RichText)
            lst.setWordWrap(True)
            lay.addWidget(lst)
        rec = res.get("rec")
        if len(imgs) > 1 and res.get("serial"):
            q = QLabel("Ночная камера: при выборе брака можно оформить его на сайте.")
            q.setWordWrap(True)
            q.setObjectName("muted")
            lay.addWidget(q)
            row = QHBoxLayout()
            for text, label, tone in (("Ночная: хорошо", "good", "ok"), ("Ночная: брак", "bad", "err")):
                if not rec and label == "good":
                    continue
                b = QPushButton(text)
                b.setMinimumHeight(38)
                b.setProperty("tone", tone)                  # цвет текста — общий QSS QPushButton[tone]
                b.clicked.connect(lambda _=False, lb=label: self._label_check(d, rec, lb, res))
                row.addWidget(b)
            lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok)
        bb.accepted.connect(d.accept)
        lay.addWidget(bb)
        check_id = self._check_id

        def finish(code):
            sn = res.get("serial", "")
            passed = (kind == "ok" and code == QDialog.Accepted and sn
                      and d.property("night_label") != "bad"
                      and (not rec or len(imgs) < 2 or d.property("night_label") == "good"))
            threading.Thread(target=self._upload_checks, args=(sn if passed else "", check_id), daemon=True).start()

        if res:
            d.finished.connect(finish)
        dark_titlebar(d)
        d.setModal(kind != "warn")                   # «прошивка запущена» не мешает флешеру
        d.show()
        d.raise_()
        d.activateWindow()
        self._last_result = d

    def _label_check(self, dlg, rec, label, res):
        from . import checks
        dlg.setProperty("night_label", label)
        if rec and checks.set_label(rec, label):
            self.log(f"Оценка ночной камеры сохранена: {'хорошо' if label == 'good' else 'БРАК'}",
                     "ok" if label == "good" else "warn")
        elif rec:
            dlg.setProperty("night_label", "unsaved")
            self.log("Оценка не сохранена: запись проверки недоступна", "warn")
        dlg.accept()
        if label == "bad":
            self._reader_defect(res)

    def _reader_defect(self, res):
        from .gui import shared_login
        from .gui.dialogs import DefectDialog
        sn = res["serial"]
        if not self.s.site_enabled:
            self.log(f"Камера {sn}: брак не отправлен — сайт выключен", "warn")
            return
        reason = "Оператор забраковал снимок ночной камеры"
        dialog = DefectDialog(self.s, sn, reason, self.flash_codes, self)
        dark_titlebar(dialog)
        if not dialog.exec():
            self.log(f"Камера {sn}: запись брака на сайт отменена", "warn")
            return
        shared = shared_login()
        if shared:
            team = shared[1].team_for(site.FLASH_SHEET) or shared[0].ask(self, site.FLASH_SHEET)
        else:
            login = OperatorDialog(self.s, site.FLASH_SHEET, self, "Оператор прошивки")
            team = login.result if login.exec() else []
        if not team:
            self.log(f"Камера {sn}: брак не отправлен — нужен вход на участок прошивки", "warn")
            return
        self.pins.update(dict(team))
        item = site.make_item("flash", [name for name, _ in team], camera_serial=sn,
                              thermal_serial=res.get("thermal_serial"), fault_code=dialog.fault_value() or "брак",
                              notes=f"БРАК (считыватель): {reason}")
        try:
            site.enqueue(item)
        except OSError as exc:
            self.log(f"Камера {sn}: ошибка записи брака в очередь: {exc}", "error")
            return
        self.log(f"Камера {sn}: брак в очереди отправки", "event")
        self._show_operator()
        self.flush()

    # ---------- общее обучение: модель с сервера (тренер — ещё и забирает проверки) ----------
    def _sync(self):
        if self.flasher is not None or not self.s.sync_enabled:      # флешер открыт — обменивается он
            return
        if self.syncer and self.syncer.isRunning():
            return
        from .gui import SyncThread
        self.syncer = SyncThread(self.s)
        self.syncer.done.connect(self._sync_done)
        self.syncer.start()

    def _sync_done(self, ok, text):
        if ok:
            if self.sync_failed or any(w in text for w in ("получена новая", "опубликована", "проверок", "очищено")):
                self.log(f"Общее обучение: {text}", "ok")
            self.sync_failed = False
        elif not self.sync_failed:
            self.log("Общее обучение: сервер недоступен — работает последняя модель", "warn")
            self.sync_failed = True

    def _show_check_passed(self, sn, check_id):
        if check_id == self._check_id and self.serial.text().strip() == sn:
            self.log_view.add(f"✔ Камера прошита и настроена · {sn}", "event", heading=True)

    def _upload_checks(self, passed_sn="", check_id=0):
        """Очередь снимков проверки — на сервер обучения (в фоновом потоке; нет связи — позже)."""
        from . import checks
        try:
            if getattr(self.s, "checks_upload", True) and checks.pending():
                sent, left = checks.upload(self.s)
                if sent:
                    self.bus.check_log.emit(f"Снимки проверки отправлены на сервер обучения ({sent})"
                                            + (f", в очереди ещё {left}" if left else ""), "ok")
        except Exception as e:                           # noqa: BLE001 — сеть, сервер
            self.bus.check_log.emit(f"Сервер обучения недоступен ({type(e).__name__}) — снимки в очереди "
                                    f"({len(checks.pending())})", "warn")
            return
        if passed_sn:
            self.bus.check_passed.emit(passed_sn, check_id)

    def open_flasher(self, start_step=None, only=None, expected_serial=None):
        """Флешер — окно этой же программы с общими настройками; start_step — сразу прошивать с этапа,
        only — сразу прошивать только эти этапы."""
        from .gui import MainWindow, show_main
        if self.flasher is None:
            self.flasher = MainWindow(self.s)
            self.flasher.reader = self
        if not getattr(self.flasher, "_reader_wired", False):
            self.flasher.bridge.sig_dev_done.connect(self._flash_done)
            self.flasher._reader_wired = True
        show_main(self.flasher)
        if expected_serial:
            started = self.flasher.start(start_step="login", continuous=False, expected_serial=expected_serial)
        elif only:
            started = self.flasher.start(continuous=False, only=only)
        else:
            started = not start_step or self.flasher.start(start_step=start_step, continuous=False)
        if not started:
            self.log("Прошивка не запущена (флешер занят или отменено)", "warn")

    def _flash_done(self, number, ok, seconds, info):
        sn = info.get("serial", "")
        if ok:
            self.log(f"Флешер: камера {sn} прошита — можно проверить ещё раз и записать кронштейн", "ok")
            if sn:
                self.serial.setText(sn)
                self.thermal_sn.setText(info.get("thermal_serial", ""))
                self._show_chain(self._chain(sn) if self.s.site_enabled else None)
        else:
            self.log(f"Флешер: камера {sn} — ошибка: {info.get('error', '')}", "error")

    # ---------- отправка ----------
    def send(self):
        if self.busy:
            return
        sn = self.serial.text().strip()
        if not sn:
            QMessageBox.warning(self, "Кронштейн", "Сначала считайте номер камеры (или впишите его).")
            return
        if not self.s.site_enabled:
            QMessageBox.warning(self, "Кронштейн", "Запись на сайт выключена в настройках.")
            return
        if not self.operator and not self.login_operator():
            return
        fields = {name: cb.currentText() for name, cb in self.combos.items()}
        item = site.make_item("bracket", self.operator, camera_serial=sn,
                              thermal_serial=self.thermal_sn.text().strip(),
                              serial_number=self.bracket_sn.text().strip(), notes=self.notes.text().strip(),
                              assembled_by=self.assembled_by.currentText().strip(),
                              fault_code=self.fault_value(),
                              **fields)
        site.enqueue(item)
        _count("bracket", sn)
        self.btn_send.setEnabled(False)
        self.flush(after_send=item["uid"])

    def flush(self, after_send=None):
        if not self.pins or (self.flusher and self.flusher.isRunning()) or not site.pending():
            self.btn_send.setEnabled(True)
            return
        self.flusher = SiteFlushThread(self.s, self.pins)
        self.flusher.sig_log.connect(self.log)
        self.flusher.done.connect(lambda sent, left: self.bus.sent.emit(bool(after_send), after_send or ""))
        self.flusher.start()

    def _sent(self, was_send, uid):
        self.btn_send.setEnabled(True)
        self._show_operator()
        if not was_send:
            return
        if any(it.get("uid") == uid for it in site.failed()):
            play_sound("error")                          # сайт отказал — форма остаётся, причина в журнале
            return
        if any(it.get("uid") == uid for it in site.pending()):
            why = queue_reason(self.flusher.report if self.flusher else {}, 1) or "Сайт недоступен"
            self.log(f"Камера {self.serial.text().strip()} в очереди, отправится сама. {why}", "warn")
            play_sound("attention")
        else:
            play_sound("ok")
        # следующая камера: номер и кронштейн очищаются, состояние «Работает» остаётся
        self.serial.clear()
        self.bracket_sn.clear()
        self.notes.clear()
        self.fault.setCurrentIndex(0)
        self.chain.setText("")
        for cb in self.combos.values():
            cb.setCurrentIndex(0)
        self.serial.setFocus()


def run():
    from .gui import run as run_app
    return run_app(reader=True)


def _count(key, serial=None):
    """Общий счётчик операций УТИ Флешера (главное окно); раздел, запущенный отдельно, не считает."""
    try:
        from uti import counters
        counters.add(key, serial=serial)
    except Exception:                                    # noqa: BLE001 — нет пакета uti / ошибка записи
        pass
