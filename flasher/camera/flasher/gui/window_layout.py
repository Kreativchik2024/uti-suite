"""Главное окно: построение интерфейса, связи сигналов, компактный режим, рамка без заголовка."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget

from .. import version_string
from ..settings import STEP_ORDER, STEP_TITLES
from .common import bind_keys, caption, card, label, theme, uw
from .widgets import FileRow, Ring, TitleBar, Toggle
from .workers import play_sound


class LayoutMixin:
    """Главное окно: построение интерфейса, связи сигналов, компактный режим, рамка без заголовка."""

    # ---------- разметка ----------
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)
        self._root = root

        # шапка вместо стандартного заголовка Windows: перетаскивание окна, свои кнопки
        self.titlebar = TitleBar(self)
        head = QHBoxLayout(self.titlebar)
        head.setContentsMargins(0, 0, 0, 0)
        sub = f"версия {version_string()} · прошивка дневной камеры и тепловизора"
        brand = (theme.section_brand("camera", sub) if hasattr(theme, "section_brand")
                 else theme.brand("К", label("camera", "Камера"), sub))
        head.addWidget(brand)
        self.subtitle = brand.subtitle
        head.addSpacing(8)
        # активный источник файлов и профиль — первым пунктом строки «Готовность» над «Старт»
        # (меняется в «Файлы прошивки»); в шапке его больше нет — шапка 14" не переполняется
        self.src_chip = QLabel()
        self.src_chip.setObjectName("chip")
        head.addStretch(1)
        # статусы — залитые чипы (не кнопки): связь с камерой и состояние линии
        self.ip_pill = uw.chip("○ нет связи")
        self.state_pill = uw.chip("● Готов к работе")
        self.btn_settings = QPushButton(label("settings", "Настройки"))
        self.btn_settings.setObjectName("pill")
        self.btn_learn = QPushButton("Обучение")
        self.btn_learn.setObjectName("pill")
        self.btn_learn.setToolTip("Обучение проверки зума и шума тепловизора")
        self.btn_operator = QPushButton("Оператор: войти")
        self.btn_operator.setObjectName("pill")
        self.btn_reader = QPushButton("Считыватель")
        self.btn_reader.setObjectName("pill")
        self.btn_reader.setToolTip("Считыватель номера камеры (сборка кронштейна) — окно этой же программы")
        # узкое окно: «Считыватель», «Обучение», «Настройки» — в меню «Ещё ▾» (без сокращений)
        self.btn_head_more = QToolButton()
        self.btn_head_more.setText(label("more", "Ещё ▾"))
        self.btn_head_more.setObjectName("pill")
        self.btn_head_more.setToolTip("Считыватель, обучение, настройки")
        self.btn_head_more.setPopupMode(QToolButton.InstantPopup)
        head_menu = QMenu(self.btn_head_more)
        self._head_actions = []
        for b in (self.btn_reader, self.btn_learn, self.btn_settings):
            act = head_menu.addAction(b.text())
            act.setToolTip(b.toolTip())
            act.triggered.connect(b.click)
            self._head_actions.append((act, b))
        head_menu.setToolTipsVisible(True)
        head_menu.aboutToShow.connect(lambda: [a.setEnabled(b.isEnabled()) for a, b in self._head_actions])
        self.btn_head_more.setMenu(head_menu)
        self.btn_head_more.hide()
        for w in (self.ip_pill, self.state_pill, self.btn_operator, self.btn_reader, self.btn_learn,
                  self.btn_settings, self.btn_head_more):
            head.addWidget(w)
        head.addSpacing(10)
        self.btn_min, self.btn_max, self.btn_close = QPushButton("—"), QPushButton("☐"), QPushButton("✕")
        for b, name, tip in ((self.btn_min, "winbtn", "Свернуть"), (self.btn_max, "winbtn", "Развернуть"),
                             (self.btn_close, "winclose", "Закрыть")):
            b.setObjectName(name)
            b.setToolTip(tip)
            b.setFixedSize(34, 30)
            b.setFocusPolicy(Qt.NoFocus)
            head.addWidget(b)
        self.btn_min.clicked.connect(self.showMinimized)
        self.btn_max.clicked.connect(self.toggle_max)
        self.btn_close.clicked.connect(self.close)
        root.addWidget(self.titlebar)

        # всё под шапкой — без прокрутки: на низком экране (ноутбук 14") включается компактная раскладка
        body_w = QWidget()
        body = QHBoxLayout(body_w)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(12)
        self._body = body
        root.addWidget(body_w, 1)

        # левая колонка
        left = QVBoxLayout()
        left.setSpacing(12)
        self._left = left
        prog, pl = card()
        top = QHBoxLayout()
        self.prog_caption = caption("Прогресс записи")
        top.addWidget(self.prog_caption)
        top.addStretch(1)
        self.dev_label = QLabel(label("device_no", "Устройство №{n}").format(n="—"))
        self.dev_label.setObjectName("rowTitle")
        top.addWidget(self.dev_label)
        pl.addLayout(top)
        self.ring = Ring()
        pl.addWidget(self.ring, 1)
        self.next_hint = QLabel("Отключите камеру и подключите следующую")   # под итогом, после «Готово»/«Ошибка»
        self.next_hint.setObjectName("nextHint")
        self.next_hint.setAlignment(Qt.AlignCenter)
        self.next_hint.setWordWrap(True)
        self.next_hint.hide()
        pl.addWidget(self.next_hint)
        left.addWidget(prog, 5)
        stages, sl = card(spacing=2)
        sl.addWidget(caption("Этапы прошивки"))
        sl.addSpacing(4)
        self.stage_list = uw.StageList([(st, STEP_TITLES[st]) for st in STEP_ORDER], spacing=2)
        self.stage_items = self.stage_list.rows           # {этап: строка} — .set(состояние), как раньше
        sl.addWidget(self.stage_list)
        sl.addStretch(1)
        left.addWidget(stages, 6)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(320)
        self.left_col = lw
        body.addWidget(lw)

        # правая колонка
        right = QVBoxLayout()
        right.setSpacing(12)
        self._right = right
        # счётчики сессии — общая полоса (uti/widgets.SessionStrip): Готово, Ошибки, время
        self.strip = uw.SessionStrip()
        right.addWidget(self.strip)

        files, fl = card(spacing=8)
        self._files_lay = fl
        fh = QHBoxLayout()
        self.files_caption = caption("Файлы прошивки и конфигурации")
        fh.addWidget(self.files_caption)
        fh.addStretch(1)
        fh.addWidget(QLabel("Начать с:"))
        self.start_from = QComboBox()
        self.start_from.setToolTip("С какого этапа начать первую камеру (например, после перезапуска программы\n"
                                   "посреди камеры). Следующие камеры на потоке проходят все этапы.")
        self.start_from.setMinimumWidth(240)
        self.start_from.currentIndexChanged.connect(lambda _i: self._mark_start_from())
        fh.addWidget(self.start_from)
        fh.addSpacing(8)
        self.continuous = Toggle("На поток")
        self.continuous.setChecked(True)
        self.continuous.setToolTip("После каждой камеры ждать следующую")
        fh.addWidget(self.continuous)
        fl.addLayout(fh)
        # откуда брать файлы и параметры — как «Лицензии брать» у модуля связи
        src = QHBoxLayout()
        src.addWidget(QLabel("Файлы прошивки:"))
        self.fw_source = QComboBox()
        self.fw_source.addItem("свои (на этом ПК)", "local")
        self.fw_source.addItem("с сервера (сайт учёта)", "server")
        self.fw_source.setToolTip("С сервера — прошивки и конфигурация из «Профиля камер» на сайте\n"
                                  "(без связи — последняя скачанная копия). Свои — файлы, выбранные на этом ПК.\n"
                                  "Параметры прошивки — всегда только с сайта.")
        self.fw_source.setCurrentIndex(1 if getattr(self.s, "profile_from_site", True) else 0)
        self.fw_source.setMinimumWidth(240)
        self.fw_source.currentIndexChanged.connect(self._fw_source_changed)
        src.addWidget(self.fw_source)
        self.btn_profile = QPushButton("Обновить с сервера")
        self.btn_profile.setObjectName("pick")
        self.btn_profile.clicked.connect(lambda: self.start_profile(manual=True))
        src.addWidget(self.btn_profile)
        src.addStretch(1)
        fl.addLayout(src)
        self.profile_info = QLabel()
        self.profile_info.setObjectName("subtitle")
        self.profile_info.setWordWrap(True)
        fl.addWidget(self.profile_info)
        self.rows = {
            "upgrade": FileRow("Прошивка дневной камеры", "upgrade", "Прошивка (*.bin);;Все файлы (*)", self._files_changed),
            "config": FileRow("Конфигурация дневной камеры", "config", "Конфигурация (*.backup);;Все файлы (*)", self._files_changed),
            "thermal": FileRow("Прошивка тепловизора", "thermal", "Прошивка тепловизора (*.img);;Все файлы (*)", self._files_changed),
        }
        for key, row in self.rows.items():
            row.enabled.blockSignals(True)
            row.enabled.setChecked(self.s.steps.get(key, True))
            row.enabled.blockSignals(False)
            fl.addWidget(row)
        self._show_profile_files()
        self._fill_start_from()
        right.addWidget(files)

        # карточка ошибки (общая, uti/widgets.ErrorCard): появляется, когда поток встал на паузу после ошибки.
        # Enter — «Повторить этап» (с выбранного этапа), пока карточка видна
        self.err_card = uw.ErrorCard("Ошибка — поток на паузе", label("retry", "Повторить этап"),
                                     label("next_device", "Следующее устройство"))
        self.err_text = self.err_card.reason
        self.err_hint = ("Исправьте причину (стрелка в кадре, файл, кабель, настройки) и повторите этап. "
                         "Пройденные этапы повторяться не будут.")
        self.err_step = QComboBox()
        self.err_step.setToolTip("С какого этапа продолжить эту камеру")
        for st in STEP_ORDER:
            self.err_step.addItem(STEP_TITLES[st], st)
        self.err_card.row.insertWidget(0, QLabel("С этапа:"))
        self.err_card.row.insertWidget(1, self.err_step, 1)
        self.btn_retry, self.btn_skip = self.err_card.btn_primary, self.err_card.btn_secondary
        self.btn_error_defect = QPushButton("Записать брак на сайт")
        self.btn_error_defect.setObjectName("pick")
        self.btn_error_defect.setMinimumHeight(self.btn_skip.minimumHeight())
        self.btn_error_defect.clicked.connect(self.defect_on_pause)
        self.err_card.row.addWidget(self.btn_error_defect)
        right.addWidget(self.err_card)

        logc, ll = card()
        self.log_card = logc
        self._log_lay = ll
        lh = QHBoxLayout()
        lh.addWidget(caption("Журнал событий"))
        lh.addStretch(1)
        self.only_events = Toggle(label("only_events", "Только события"))
        lh.addWidget(self.only_events)
        self.btn_logs = QPushButton("Журналы")
        self.btn_logs.setObjectName("pick")
        self.btn_logs.setToolTip("Открыть папку с журналами и снимками")
        lh.addWidget(self.btn_logs)
        self.btn_clean = QPushButton("Очистить")
        self.btn_clean.setObjectName("pick")
        self.btn_clean.setToolTip("Очистить старые журналы: удалить снимки старых сессий, если они уже\n"
                                  "размечены для обучения. Журналы событий и паспорта камер остаются.")
        lh.addWidget(self.btn_clean)
        self.btn_registry = QPushButton("Прошитые камеры")
        self.btn_registry.setObjectName("pick")
        self.btn_registry.setToolTip("Скачать список прошитых камер: серийный номер, версии и даты прошивки")
        lh.addWidget(self.btn_registry)
        ll.addLayout(lh)
        # общий журнал (uti/widgets.LogView): уровни, «Только события», меню по правому клику, следование за концом
        self.log_view = uw.LogView("Журнал пуст. Здесь появятся события прошивки: этапы, ошибки, итоги.",
                                   log_dir=self.s.logs_dir, name="камера")
        self.log_view.setMinimumHeight(70)
        self.log_view.bind_filter(self.only_events)
        ll.addWidget(self.log_view, 1)
        right.addWidget(logc, 1)
        right.addStretch(0)                         # журнал скрыт (пауза на низком экране) — карточки не растягиваются

        btns = QHBoxLayout()
        btns.setSpacing(12)
        self._btns = btns
        self.btn_start = QPushButton(label("start", "Старт"))
        self.btn_start.setObjectName("start")
        self.btn_start.setToolTip("Прошить подключённую камеру (на потоке — и следующие)")
        self.btn_stop = QPushButton("■  Стоп")
        self.btn_stop.setObjectName("stop")
        self.btn_stop.setEnabled(False)
        # разовые действия — одной кнопкой-меню в стороне от «Запустить» / «Стоп» (выход — ✕ в шапке)
        self.btn_extra = QToolButton()
        self.btn_extra.setText("Отдельно ▾")
        self.btn_extra.setToolTip("Разовые действия с подключённой камерой: прошить только ночник, дневную\n"
                                  "или параметры; посмотреть версии ПО и параметры")
        self.btn_extra.setPopupMode(QToolButton.InstantPopup)
        extra_menu = QMenu(self.btn_extra)
        self.btn_only_thermal = extra_menu.addAction("Прошить ночник")
        self.btn_only_thermal.setToolTip("Прошивка тепловизора, импорт конфигурации и проверка снимка. Повтор — по настройкам.\n"
                                         "Камера ищется на новом и заводском адресе, вход нашим или заводским паролем.")
        self.btn_only_day = extra_menu.addAction("Прошить дневную")
        self.btn_only_day.setToolTip("Прошивка дневной камеры и обязательный импорт конфигурации.\n"
                                     "Камера ищется на новом и заводском адресе, вход нашим или заводским паролем.")
        self.btn_only_config = extra_menu.addAction("Залить параметры")
        self.btn_only_config.setToolTip("Только импорт файла конфигурации (параметров) в подключённую камеру\n"
                                        "и выключение Auto Reboot. Камера ищется на новом и заводском адресе,\n"
                                        "вход нашим или заводским паролем.")
        extra_menu.addSeparator()
        self.view_actions = {}
        for what, text, tip in (
                ("thermal", "Версия ПО ночника", "Версия прошивки тепловизора на камере и сверка с файлом прошивки"),
                ("day", "Версия ПО дневной камеры", "Версия прошивки дневной камеры и сверка с нужной версией"),
                ("params", "Посмотреть параметры", "Параметры камеры рядом с нашим файлом конфигурации,\n"
                                                   "расхождения — красным")):
            self.view_actions[what] = a = extra_menu.addAction(text)
            a.setToolTip(tip + (".\nДля чтения версии временно открывается канал к ночнику по LAN."
                                if what != "day" else "."))
        extra_menu.setToolTipsVisible(True)
        self.btn_extra.setMenu(extra_menu)
        for b in (self.btn_start, self.btn_stop, self.btn_extra):
            b.setMinimumHeight(38)
        btns.addWidget(self.btn_start, 3)
        btns.addWidget(self.btn_stop, 2)
        btns.addWidget(self.btn_extra, 1)
        # одна строка над кнопками: «Готовность» (источник файлов, файлы, оператор, сайт)
        self.ready = uw.ReadyBar()
        self.ready.add_widget(self.src_chip)
        right.addWidget(self.ready)
        # очередь брака — карточкой в левой колонке под этапами (строка готовности и так широкая на 14")
        self.defect_bar, dl = card(spacing=6)
        self.defect_label = uw.chip("", "warn")
        self.defect_label.setToolTip("Камеры с ошибкой, по которым не решено, заносить ли их на сайт как брак")
        self.btn_defect = QPushButton("Оформить")
        self.btn_defect.setObjectName("pick")
        self.btn_defect.setToolTip("Открыть окно брака для первой камеры в очереди")
        self.btn_defect_skip = QPushButton("Пропустить")
        self.btn_defect_skip.setObjectName("pick")
        self.btn_defect_skip.setToolTip("Не заносить первую камеру очереди на сайт")
        dl.addWidget(self.defect_label)
        drow = QHBoxLayout()
        drow.setSpacing(6)
        drow.addWidget(self.btn_defect, 1)
        drow.addWidget(self.btn_defect_skip, 1)
        dl.addLayout(drow)
        self.defect_bar.hide()
        self._left.addWidget(self.defect_bar)
        right.addLayout(btns)
        body.addLayout(right, 1)
        self._update_counts()
        self._status("Готов к работе")
        if hasattr(uw, "FarView"):                    # F11 — режим «издалека»
            self.far = uw.FarView(self, self._far_state, self.btn_start, self.btn_stop, "camera")
        uw.first_focus(self.btn_start)              # рамка фокуса — у «Старт», а не у первой кнопки шапки

    def _wire(self):
        b = self.bridge
        b.sig_log.connect(self._log)
        b.sig_stage.connect(lambda st, state: self.stage_items[st].set(state) if st in self.stage_items else None)
        b.sig_progress.connect(self._progress)
        b.sig_status.connect(self._status)
        b.sig_dev_start.connect(self._dev_start)
        b.sig_dev_done.connect(self._dev_done)
        b.sig_online.connect(self._online)
        b.sig_identified.connect(self._check_on_site)
        b.sig_error.connect(self._on_error)
        b.sig_review.connect(self._on_review)
        b.sig_sound.connect(lambda ev: play_sound(ev) if self.s.sounds else None)
        self.btn_learn.clicked.connect(self.open_learning)
        self.btn_operator.clicked.connect(self.login_operator)
        self.btn_retry.clicked.connect(self._retry)
        self.btn_skip.clicked.connect(lambda: self._decide("skip"))
        self.btn_start.clicked.connect(lambda: self.start())
        self.btn_only_thermal.triggered.connect(lambda: self.start(only=["thermal"]))
        self.btn_only_day.triggered.connect(lambda: self.start(only=["upgrade"]))
        self.btn_only_config.triggered.connect(lambda: self.start(only=["config"]))
        for what, act in self.view_actions.items():
            act.triggered.connect(lambda _=False, w=what: self.view_camera(w))
        # F5 — «Старт»; Enter, пока видна карточка ошибки, — «Повторить этап» (ErrorCard); Esc ничего не останавливает
        _f5, self._enter_keys = bind_keys(self, self.btn_start)
        self.btn_reader.clicked.connect(self.open_reader)
        self.btn_stop.clicked.connect(self.request_stop)
        self.btn_settings.clicked.connect(self.open_settings)
        self.btn_logs.clicked.connect(self.open_logs)
        self.btn_clean.clicked.connect(self.clean_logs)
        self.btn_registry.clicked.connect(self.save_registry)
        self.btn_defect.clicked.connect(self.defect_enter)
        self.btn_defect_skip.clicked.connect(self.defect_skip)
        self._refresh_ready()

    # ---------- узкое / низкое окно: компактная раскладка (без прокрутки) ----------
    LOW_H = 800                                    # ниже — компактно по высоте (14" ноутбук: 672–728 px)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._apply_compact(self.width() < 1400)          # 14" (1280–1366): шапка и подписи короче
        self._apply_low(self.height() < self.LOW_H)

    def _apply_low(self, low):
        """Низкое окно: меньше отступы, кольцо и строки файлов; доп. кнопки — в один ряд с «Запустить»;
        пояснение профиля — одной строкой (полный текст — в подсказке)."""
        if low == getattr(self, "_low", None) or not hasattr(self, "left_col"):
            return
        self._low = low
        m, sp = (10, 8) if low else (16, 12)
        self._root.setContentsMargins(m, m, m, m)
        for lay in (self._root, self._body, self._left, self._right, self._btns):
            lay.setSpacing(sp)
        self._files_lay.setSpacing(4 if low else 8)
        self._files_lay.setContentsMargins(16, 8 if low else 12, 16, 8 if low else 12)
        self._log_lay.setContentsMargins(16, 8 if low else 12, 16, 8 if low else 12)
        self.ring.setMinimumSize(*((130, 130) if low else (190, 190)))
        self.strip.set_compact(low)
        for row in self.rows.values():
            row.setMinimumHeight(46 if low else 60)
            row.layout().setContentsMargins(12, 4 if low else 8, 12, 4 if low else 8)
        # пояснение профиля на низком экране — одной строкой, обрезается по ширине (весь текст — в подсказке)
        from PySide6.QtWidgets import QSizePolicy
        self.profile_info.setWordWrap(not low)
        self.profile_info.setSizePolicy(QSizePolicy.Ignored if low else QSizePolicy.Preferred, QSizePolicy.Preferred)
        for b in (self.btn_start, self.btn_stop, self.btn_extra):
            b.setMinimumHeight(34 if low else 38)

    def _apply_compact(self, compact):
        """Узкое окно: левая колонка уже, подзаголовок скрыт; «Считыватель», «Обучение», «Настройки» —
        в меню «Ещё ▾» (полные слова, без сокращений). Подписи — обычным регистром."""
        if compact == self._compact or not hasattr(self, "left_col"):
            return
        self._compact = compact
        self.left_col.setFixedWidth(300 if compact else 320)
        self.prog_caption.setText("Прогресс" if compact else "Прогресс записи")
        self.files_caption.setText("Файлы" if compact else "Файлы прошивки и конфигурации")
        self.subtitle.setVisible(not compact)
        self.start_from.setMinimumWidth(150 if compact else 240)
        for b in (self.btn_reader, self.btn_learn, self.btn_settings):
            b.setVisible(not compact)
        self.btn_head_more.setVisible(compact)
        self.btn_registry.setText("Прошитые" if compact else "Прошитые камеры")
        self.only_events.setText("События" if compact else label("only_events", "Только события"))

    def toggle_max(self):
        if not self.isWindow():
            return
        if self.isMaximized():
            self.showNormal()
            self.btn_max.setText("☐")
        else:
            self.showMaximized()
            self.btn_max.setText("❐")

    def _edges(self, pos):
        if not self.isWindow() or self.isMaximized():
            return Qt.Edges()
        e, g, r = Qt.Edges(), self.GRIP, self.rect()
        if pos.x() <= g:
            e |= Qt.LeftEdge
        if pos.x() >= r.width() - g:
            e |= Qt.RightEdge
        if pos.y() <= g:
            e |= Qt.TopEdge
        if pos.y() >= r.height() - g:
            e |= Qt.BottomEdge
        return e

    def mouseMoveEvent(self, ev):
        e = self._edges(ev.position().toPoint())
        if e in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeFDiagCursor)
        elif e in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeBDiagCursor)
        elif e & (Qt.LeftEdge | Qt.RightEdge):
            self.setCursor(Qt.SizeHorCursor)
        elif e & (Qt.TopEdge | Qt.BottomEdge):
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(ev)

    def mousePressEvent(self, ev):
        e = self._edges(ev.position().toPoint())
        if ev.button() == Qt.LeftButton and e and self.windowHandle():
            self.windowHandle().startSystemResize(e)
            return
        super().mousePressEvent(ev)
