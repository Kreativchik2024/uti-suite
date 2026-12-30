"""Главное окно: построение интерфейса и связи сигналов."""

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMenu, QPushButton, QScrollArea, QSpinBox, QToolButton,
                               QVBoxLayout, QWidget)

from ..line import data_dir, registry_path
from ..steps import STEP_ORDER, STEP_TITLES
from .common import bind_keys, caption, card, label, theme, uw
from .widgets import PathRow


class LayoutMixin:
    """Главное окно: построение интерфейса и связи сигналов."""

    # ---- построение ----
    def _build(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)
        self._mroot = root

        # левая колонка: настройки (с прокруткой)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 6, 0)
        lv.setSpacing(12)


        # диапазон
        c, lay = card()
        lay.addWidget(caption("Диапазон IP-адресов"))
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        self.prefix = QLineEdit(self.t.net_prefix or "")
        self.prefix.setMaximumWidth(120)
        self.r_from = QSpinBox()
        self.r_to = QSpinBox()
        for sb, v in ((self.r_from, self.gui["range_from"]), (self.r_to, self.gui["range_to"])):
            sb.setRange(1, 254)
            sb.setValue(int(v))
            sb.setMinimumWidth(70)
        g.addWidget(QLabel("Сеть"), 0, 0)
        g.addWidget(self.prefix, 0, 1)
        g.addWidget(QLabel(".x"), 0, 2)
        g.addWidget(QLabel("с"), 1, 0)
        g.addWidget(self.r_from, 1, 1)
        g.addWidget(QLabel("по"), 1, 2)
        g.addWidget(self.r_to, 1, 3)
        lay.addLayout(g)
        self.range_info = QLabel()
        self.range_info.setObjectName("muted")
        self.range_info.setWordWrap(True)
        lay.addWidget(self.range_info)
        self.btn_batch = QPushButton("Новая партия — нумерация заново")
        self.btn_batch.setObjectName("small")
        self.btn_batch.setToolTip("Журнал прошитых модулей уходит в архив (папка «Партии»), все номера диапазона\n"
                                  "снова свободны. Для новой партии, когда старые модули уже не в этой сети.")
        self.btn_batch.clicked.connect(self.new_batch)
        lay.addWidget(self.btn_batch)
        bl = QHBoxLayout()
        bl.addWidget(QLabel("Запрещённые"))
        self.blocked = QLineEdit(str(self.gui.get("blocked") or ""))
        self.blocked.setToolTip("Номера (последнее число IP), которые модулям не выдаются: через запятую,\n"
                                "диапазоны через дефис. Задаётся на сайте: «Профиль модулей связи»")
        bl.addWidget(self.blocked, 1)
        lay.addLayout(bl)
        nx = QHBoxLayout()
        nx.addWidget(QLabel("Следующий номер"))
        self.next_num = QSpinBox()
        self.next_num.setRange(0, 254)
        self.next_num.setSpecialValueText("авто")
        self.next_num.setToolTip("авто — наименьший свободный из диапазона; можно задать вручную для первого модуля")
        nx.addWidget(self.next_num)
        nx.addStretch(1)
        lay.addLayout(nx)
        self.factory = QLineEdit(self.t.factory_ip or "")
        self.factory.setMaximumWidth(160)
        fr = QHBoxLayout()
        fr.addWidget(QLabel("Заводской IP"))
        fr.addWidget(self.factory)
        lay.addLayout(fr)
        lv.addWidget(c)

        # файлы
        c, lay = card()
        lay.addWidget(caption("Файлы"))
        src = QHBoxLayout()
        src.addWidget(QLabel("Лицензии брать"))
        self.lic_source = QComboBox()
        self.lic_source.addItem("из папки на этом ПК", "local")
        self.lic_source.addItem("с сервера (сайт учёта)", "server")
        self.lic_source.setCurrentIndex(1 if self.t.license_source == "server" else 0)
        src.addWidget(self.lic_source, 1)
        lay.addLayout(src)
        lic = self.t.license_files[0] if self.t.license_files else "files"
        self.lic_row = PathRow("Лицензии (папка, с подпапками)", lic, True)
        # сервер хранилища лицензий
        self.srv_box = QWidget()
        sv = QVBoxLayout(self.srv_box)
        sv.setContentsMargins(0, 0, 0, 0)
        sf = QFormLayout()
        self.lic_host = QLineEdit(self.t.lic_host)
        self.lic_host.setPlaceholderText("192.0.2.10 или \\\\сервер\\папка")
        self.lic_user = QLineEdit(self.t.lic_user)
        self.lic_pass = QLineEdit(self.t.lic_password)
        self.lic_pass.setEchoMode(QLineEdit.Password)
        self.lic_dir = QLineEdit(self.t.lic_dir)
        sf.addRow("Сервер", self.lic_host)
        sf.addRow("Пользователь", self.lic_user)
        sf.addRow("Пароль", self.lic_pass)
        sf.addRow("Папка", self.lic_dir)
        self.srv_form = QWidget()
        self.srv_form.setLayout(sf)
        self.srv_form.setVisible(bool(self.t.lic_host))     # SFTP/общая папка — только если задано в настройках
        sv.addWidget(self.srv_form)
        hint = QLabel("Лицензии загружает администратор на сайте: «Лицензии модулей связи». "
                      "Адрес и ключ — из блока «Сайт учёта».")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        hint.setVisible(not self.t.lic_host)
        sv.addWidget(hint)
        sb = QHBoxLayout()
        self.btn_lic_down = QPushButton("Обновить с сервера")
        self.btn_lic_down.setObjectName("pick")
        self.btn_lic_up = QPushButton("Выложить папку на сервер…")
        self.btn_lic_up.setObjectName("pick")
        self.btn_lic_up.setToolTip("Загрузить на сервер .dat и .xlsx из выбранной папки (с подпапками)")
        sb.addWidget(self.btn_lic_down)
        sb.addWidget(self.btn_lic_up)
        self.btn_lic_up.setVisible(bool(self.t.lic_host))
        sb.addStretch(1)
        sv.addLayout(sb)
        self.srv_info = QLabel()
        self.srv_info.setObjectName("muted")
        self.srv_info.setWordWrap(True)
        sv.addWidget(self.srv_info)
        lay.addWidget(self.srv_box)
        self.ms_row = PathRow("Бэкап настроек (.msconf)", self.t.msconf, False, "Настройки (*.msconf);;Все (*.*)")
        lay.addWidget(self.lic_row)
        self.lic_force = QCheckBox("Ставить лицензию всегда (принудительно)")
        self.lic_force.setToolTip("Подходящая по таблице серийников лицензия загружается, даже если на модуле\n"
                                  "уже стоит не стоковая. Выкл. — только модулям со стоковой (2 узла).")
        self.lic_force.setChecked(bool(self.t.license_force))
        lay.addWidget(self.lic_force)
        lay.addWidget(self.ms_row)
        lv.addWidget(c)

        # сайт учёта
        c, lay = card()
        lay.addWidget(caption("Сайт учёта"))
        self.site_on = QCheckBox("Записывать прошитые модули на сайт")
        self.site_on.setChecked(bool(self.t.site_enabled))
        lay.addWidget(self.site_on)
        self.site_url = QLineEdit(self.t.site_url)
        self.site_url.setPlaceholderText("https://station.example.invalid")
        self.site_key = QLineEdit(self.t.site_key)
        self.site_key.setEchoMode(QLineEdit.Password)
        self.site_key.setPlaceholderText("ключ станции с сайта («Станции»); можно ввести в окне «Лицензия»")
        sf = QFormLayout()
        sf.addRow("Адрес", self.site_url)
        sf.addRow("Ключ", self.site_key)
        lay.addLayout(sf)
        sr = QHBoxLayout()
        self.btn_site_check = QPushButton("Проверить связь")
        self.btn_site_check.setObjectName("pick")
        self.btn_site_send = QPushButton("Отправить очередь")
        self.btn_site_send.setObjectName("pick")
        sr.addWidget(self.btn_site_check)
        sr.addWidget(self.btn_site_send)
        sr.addStretch(1)
        lay.addLayout(sr)
        self.site_info = QLabel()
        self.site_info.setObjectName("muted")
        self.site_info.setWordWrap(True)
        lay.addWidget(self.site_info)
        lv.addWidget(c)

        # этапы
        c, lay = card()
        lay.addWidget(caption("Этапы"))
        self.step_boxes = {}
        for s in STEP_ORDER:
            cb = QCheckBox(STEP_TITLES[s])
            cb.setToolTip(STEP_TITLES[s])
            cb.setChecked(bool(self.gui["steps"].get(s, True)))
            self.step_boxes[s] = cb
            lay.addWidget(cb)
        self.continuous = QCheckBox("Поток: после модуля ждать следующий")
        self.continuous.setChecked(bool(self.gui.get("continuous", True)))
        lay.addSpacing(6)
        lay.addWidget(self.continuous)
        tw = QHBoxLayout()
        tw.addWidget(QLabel("Ждать узлы после перезагр., c"))
        self.topo_wait = QSpinBox()
        self.topo_wait.setRange(10, 1800)
        self.topo_wait.setValue(int(self.t.topology_wait or 0))
        tw.addWidget(self.topo_wait)
        tw.addWidget(QLabel("перезагр."))
        self.topo_first = QSpinBox()
        self.topo_first.setRange(5, 600)
        self.topo_first.setValue(int(self.t.topology_first_wait or 0))
        self.topo_first.setToolTip("Сколько ждать узлы ДО перезагрузки, c (после неё — «Ждать связь с узлами»)")
        self.topo_reboots = QSpinBox()
        self.topo_reboots.setRange(0, 5)
        self.topo_reboots.setValue(int(self.t.topology_reboots or 0))
        self.topo_reboots.setToolTip("Если за это время других узлов не видно — перезагрузить модуль и ждать снова (раз)")
        tw.addWidget(self.topo_reboots)
        tw.addStretch(1)
        tf = QHBoxLayout()
        tf.addWidget(QLabel("До перезагрузки ждать, c"))
        tf.addWidget(self.topo_first)
        tf.addStretch(1)
        lay.addLayout(tw)
        lay.addLayout(tf)
        ph = QHBoxLayout()
        ph.addWidget(QLabel("Проверка мощностью (обе антенны), c"))
        self.power_hold = QSpinBox()
        self.power_hold.setRange(0, 120)
        self.power_hold.setValue(int(self.t.test_power_hold or 0))
        self.power_hold.setToolTip("Обе антенны сразу на мощность проверки на это время, затем на итоговую. 0 — без проверки. Задаётся на сайте")
        ph.addWidget(self.power_hold)
        ph.addStretch(1)
        lay.addLayout(ph)
        lv.addWidget(c)

        # печать наклейки
        c, lay = card()
        lay.addWidget(caption("Печать наклейки"))
        self.label_print = QCheckBox("Печатать наклейку на термопринтере")
        self.label_print.setChecked(bool(self.t.label_print_enabled))
        self.label_print.setToolTip("Если принтера нет — снимите галочку: после прошивки наклейка печататься не будет")
        lay.addWidget(self.label_print)
        lf = QHBoxLayout()
        lf.addWidget(QLabel("Протяжка после печати, мм"))
        self.label_feed = QSpinBox()
        self.label_feed.setRange(0, 60)
        self.label_feed.setValue(int(self.t.label_feed_mm))
        self.label_feed.setToolTip("Насколько протянуть бумагу после печати, чтобы наклейка встала под отрыв")
        lf.addWidget(self.label_feed)
        lf.addStretch(1)
        lay.addLayout(lf)
        lv.addWidget(c)
        lv.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidget(left)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # все настройки — в отдельном окне, чтобы не мешали на экране прошивки
        self.settings_dlg = QDialog(self)
        self.settings_dlg.setWindowTitle(f"Настройки — {label('manet', 'Модуль связи')}")
        dv = QVBoxLayout(self.settings_dlg)
        dv.setContentsMargins(12, 12, 12, 12)
        dv.addWidget(scroll, 1)
        done = QPushButton("Готово")
        done.setObjectName("start")
        done.setMinimumHeight(36)
        done.clicked.connect(self.close_settings)
        dv.addWidget(done)
        scr = QGuiApplication.primaryScreen().availableGeometry()
        self.settings_dlg.resize(min(520, scr.width() - 40), min(860, scr.height() - 60))
        self.settings_dlg.finished.connect(lambda _=0: self.close_settings())

        # главное окно: шапка, текущий модуль, этапы, журнал
        right = QVBoxLayout()
        right.setSpacing(8)
        self._right = right
        top = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(4)
        sub = f"версия {theme.APP_VERSION} · прошивка и настройка модулей связи"
        self._brand = (theme.section_brand("manet", sub) if hasattr(theme, "section_brand")
                       else theme.brand("МС", label("manet", "Модуль связи"), sub))
        tl.addWidget(self._brand)
        self.summary = QLabel()
        self.summary.setObjectName("muted")
        self.summary.setWordWrap(True)
        tl.addWidget(self.summary)
        top.addLayout(tl, 1)
        self.range_chip = QLabel()                # активный диапазон — заметно, рядом с «Настройки»
        self.range_chip.setObjectName("chip")
        top.addWidget(self.range_chip, 0, Qt.AlignTop)
        self.lbl_online = uw.chip("● нет связи")      # связь с модулем — чип в шапке, как в других разделах
        top.addWidget(self.lbl_online, 0, Qt.AlignTop)
        top.addSpacing(theme.S["sm"])
        self.btn_settings = QPushButton(label("settings", "Настройки"))
        self.btn_settings.setMinimumHeight(36)
        self.btn_settings.clicked.connect(self.open_settings)
        top.addWidget(self.btn_settings, 0, Qt.AlignTop)
        right.addLayout(top)
        c, lay = card()
        self._mod_lay = lay
        top = QHBoxLayout()
        box = QVBoxLayout()
        self.dev_caption = caption(label("device_no", "Устройство №{n}").format(n=1))
        box.addWidget(self.dev_caption)
        self.cur_title = QLabel("—")
        self.cur_title.setObjectName("big")
        box.addWidget(self.cur_title)
        self.cur_sn = QLabel("S/N: ещё не прочитан")
        self.cur_sn.setObjectName("snLabel")                 # S/N — данные: моноширинный (QSS)
        self.cur_sn.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.cur_sn)
        top.addLayout(box, 1)
        # счётчики сессии — общая полоса (uti/widgets.SessionStrip), как в других разделах
        self.strip = uw.SessionStrip(framed=False)
        top.addWidget(self.strip, 0, Qt.AlignTop)
        lay.addLayout(top)
        op = QHBoxLayout()
        self.lbl_operator = QLabel("Оператор: — (не вошёл)")
        self.btn_login = QPushButton("Войти")
        self.btn_login.setObjectName("pick")
        op.addWidget(self.lbl_operator)
        op.addWidget(self.btn_login)
        op.addStretch(1)
        self.lbl_license = QLabel()
        op.addWidget(self.lbl_license)
        lay.addLayout(op)
        self.indicator = QLabel()
        self.indicator.setObjectName("chip")                # состояние модуля — крупный залитый чип (tone)
        self.indicator.setProperty("size", "lg")
        self.indicator.setAlignment(Qt.AlignCenter)
        self.indicator.setMinimumHeight(36)
        lay.addWidget(self.indicator)
        self.status = QLabel("Нажмите «Старт» и подключите модуль")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.set_indicator("idle", "Модуль не подключён")    # что делать — строкой ниже (без повтора)
        right.addWidget(c)

        mid = QHBoxLayout()
        mid.setSpacing(12)
        c, lay = card()
        lay.setSpacing(3)                             # 11 этапов — плотный список
        self._stage_lay = lay
        lay.addWidget(caption("Этапы модуля"))
        self.stage_list = uw.StageList([(s, STEP_TITLES[s]) for s in STEP_ORDER], spacing=1)
        self.stage_rows = self.stage_list.rows            # {этап: строка} — .set(состояние), .state
        lay.addWidget(self.stage_list)
        lay.addStretch(1)
        c.setMinimumWidth(240)                        # ширина гибкая: на узком экране этапы и журнал делят место
        mid.addWidget(c, 2)
        c, lay = card()
        self._log_lay = lay
        lh = QHBoxLayout()
        lh.addWidget(caption(label("log", "Журнал")))
        lh.addStretch(1)
        self.only_events = QCheckBox(label("only_events", "Только события"))
        lh.addWidget(self.only_events)
        lay.addLayout(lh)
        # общий журнал (uti/widgets.LogView): уровни, фильтр, меню по правому клику, следование за концом
        self.log_view = uw.LogView("Журнал пуст. Нажмите «Старт» и подключите модуль — здесь появятся этапы.",
                                   log_dir=lambda: os.path.join(data_dir(), "logs"), name="модуль_связи")
        self.log_view.bind_filter(self.only_events)
        self.log_view.setMinimumHeight(120)           # журнал сжимается, но не пропадает
        lay.addWidget(self.log_view, 1)
        self._log_card = c
        mcol = QVBoxLayout()                          # журнал и под ним карточка ошибки (на низком экране —
        mcol.setSpacing(8)                            # карточка на месте журнала, окно не растёт)
        mcol.addWidget(c, 1)
        self._mcol = mcol
        mid.addLayout(mcol, 3)
        right.addLayout(mid, 1)

        # Рабочий поток ждёт решения оператора через Bridge.answer.
        self.err_card = uw.ErrorCard("Ошибка — модуль ждёт решения", label("retry", "Повторить этап"),
                                     label("next_device", "Следующее устройство"))
        self.err_card.btn_secondary.setToolTip("Пропустить этот модуль и ждать следующий")
        self.err_card.primaryClicked.connect(lambda: self._answer_card("retry"))
        self.err_card.secondaryClicked.connect(lambda: self._answer_card("skip"))
        self.btn_defect = QPushButton("Внести брак на сайт…")
        self.btn_defect.setMinimumHeight(34)
        self.btn_defect.setToolTip("Модуль бракованный: записать его на сайт с кодом неисправности и перейти к следующему")
        self.btn_defect.clicked.connect(self._defect_from_card)
        self.err_card.row.insertWidget(self.err_card.row.count() - 1, self.btn_defect)
        mcol.addWidget(self.err_card)

        btns = QHBoxLayout()
        self.btn_start = QPushButton(label("start", "Старт"))
        self.btn_start.setObjectName("start")
        self.btn_start.setToolTip("Начать поток: ждать модуль, прошить, проверить")
        self.btn_stop = QPushButton("■  Стоп")
        self.btn_stop.setObjectName("stop")
        self.btn_stop.setEnabled(False)
        self.btn_fix = QPushButton("Проверить модуль")
        self.btn_fix.setToolTip("Проверка модуля на соответствие инструкции (все параметры — в журнал).\n"
                                "Если есть расхождения — предложит записать нужные; в журнале и отчёте —\n"
                                "что было, что стало и когда")
        self.btn_batch_check = QPushButton("Несколько модулей")
        self.btn_batch_check.setToolTip("Найти все модули в сети и проверить по очереди; итог — таблицей.\n"
                                        "Можно в потоке: подключили следующий — он проверится сам")
        self.btn_sn = QPushButton("Копировать S/N")
        self.btn_print = QPushButton("Печать наклейки")
        self.btn_print.setToolTip("Печать наклейки 48×25 мм на термопринтере: S/N и IP текущего модуля\n"
                                  "и строка диапазона частот. После прошивки печатается сама.")
        self.btn_print.setEnabled(bool(self.t.label_print_enabled))
        self.btn_reg = QPushButton("Прошитые модули")
        self.btn_logs = QPushButton("Журналы")
        for b in (self.btn_start, self.btn_stop):
            b.setMinimumHeight(40)
        btns.addWidget(self.btn_start, 2)
        btns.addWidget(self.btn_stop, 1)
        # низкий экран: второстепенные действия — в меню «Ещё ▾», а не вплотную к «Старт» / «Стоп»
        self.btn_more = QToolButton()
        self.btn_more.setText(label("more", "Ещё ▾"))
        self.btn_more.setToolTip("Проверить модуль, копировать S/N, печать наклейки, прошитые модули, журналы")
        self.btn_more.setPopupMode(QToolButton.InstantPopup)
        self.btn_more.setMinimumHeight(34)
        more = QMenu(self.btn_more)
        self._more_actions = []
        for b in (self.btn_fix, self.btn_batch_check, self.btn_sn, self.btn_print, self.btn_reg, self.btn_logs):
            act = more.addAction(b.text())
            act.setToolTip(b.toolTip())
            act.triggered.connect(b.click)
            self._more_actions.append((act, b))
        more.aboutToShow.connect(lambda: [a.setEnabled(b.isEnabled()) for a, b in self._more_actions])
        self.btn_more.setMenu(more)
        self.btn_more.hide()
        btns.addWidget(self.btn_more)
        right.addLayout(btns)
        self._btns = btns
        sec = QHBoxLayout()                           # второстепенные действия — отдельной строкой
        sec.setSpacing(theme.S["sm"])
        self._sec = sec
        # готовность перед стартом (диапазон, лицензии) — в этой же строке: на низком экране кнопки строки
        # уходят в «Ещё ▾», и готовность занимает строку одна (окно не растёт)
        self.ready = uw.ReadyBar() if hasattr(uw, "ReadyBar") else None
        if self.ready is not None:
            sec.addWidget(self.ready, 1)
        for b in (self.btn_fix, self.btn_batch_check, self.btn_sn, self.btn_print, self.btn_reg, self.btn_logs):
            sec.addWidget(b)
        right.addLayout(sec)
        inner = QWidget()                             # без прокрутки: на низком экране — компактная раскладка
        inner.setLayout(right)
        root.addWidget(inner, 1)
        self._low = None
        scr = QGuiApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            self._apply_low(g.height() < self.LOW_H or g.width() < self.LOW_W)
        if hasattr(uw, "FarView"):                    # F11 — режим «издалека»
            self.far = uw.FarView(self, self._far_state, self.btn_start, self.btn_stop, "manet")
        self.result = uw.ResultView(self)             # итог проверки на всё окно: ГОДЕН / БРАК
        uw.first_focus(self.btn_start)                # рамка фокуса — у «Старт», а не у «Настройки»

    # ---- низкий экран (ноутбук 14": 672–728 px) — компактно, без прокрутки ----
    LOW_H = 800
    LOW_W = 1580                                      # строка второстепенных кнопок шире — в «Ещё ▾»

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._apply_low(self.height() < self.LOW_H or self.width() < self.LOW_W)

    def _apply_low(self, low):
        if low == getattr(self, "_low", None) or not hasattr(self, "_sec"):
            return
        self._low = low
        m = 10 if low else 16
        self._mroot.setContentsMargins(m, m, m, m)
        self._right.setSpacing(6 if low else 8)
        self._mod_lay.setSpacing(4 if low else theme.S["md"])
        self._mod_lay.setContentsMargins(14, 8 if low else 12, 14, 8 if low else 12)
        self._stage_lay.setSpacing(0 if low else 3)
        self._stage_lay.setContentsMargins(14, 8 if low else 12, 14, 8 if low else 12)
        self._log_lay.setContentsMargins(14, 8 if low else 12, 14, 8 if low else 12)
        self.log_view.setMinimumHeight(80 if low else 120)
        self.strip.set_compact(low)
        self.indicator.setMinimumHeight(28 if low else 36)
        sub = getattr(self._brand, "subtitle", None)
        if sub is not None:
            sub.setVisible(not low)
        for b in (self.btn_start, self.btn_stop):
            b.setMinimumHeight(34 if low else 40)
        # второстепенные кнопки: на низком экране — меню «Ещё ▾» (ряд «Старт / Стоп» без лишних кнопок)
        for b in (self.btn_fix, self.btn_batch_check, self.btn_sn, self.btn_print, self.btn_reg, self.btn_logs):
            b.setVisible(not low)
        self.btn_more.setVisible(low)
        # «Готовность» на низком экране — в ряду «Старт / Стоп» (строка второстепенных кнопок пуста, окно не растёт)
        ready = getattr(self, "ready", None)
        if ready is not None:
            if low:
                self._btns.insertWidget(0, ready, 0)
            else:
                self._sec.insertWidget(0, ready, 1)

    def _wire(self):
        b = self.bridge
        b.sig_log.connect(self._log)
        b.sig_stage.connect(lambda s, st: self.stage_rows[s].set(st))
        b.sig_stage.connect(self._stage_progress)        # после обновления строки этапа
        b.sig_status.connect(self.status.setText)
        b.sig_state.connect(self._on_state)
        b.sig_started.connect(self._started)
        b.sig_finished.connect(self._finished)
        b.sig_ask.connect(self._ask)
        self.btn_start.clicked.connect(self.start)
        bind_keys(self, self.btn_start)                 # F5 — «Старт» (Enter в окне ошибки — «Повторить»)
        self.btn_stop.clicked.connect(self.request_stop)
        self.btn_fix.clicked.connect(self.fix_module)
        self.btn_batch_check.clicked.connect(self.batch_check)
        self.btn_login.clicked.connect(self.login_operator)
        self.btn_site_check.clicked.connect(self.check_site)
        self.btn_site_send.clicked.connect(lambda: self.flush_site(quiet=False))
        self.btn_sn.clicked.connect(self.copy_sn)
        self.btn_print.clicked.connect(self.print_label)
        self.btn_reg.clicked.connect(lambda: self._open(registry_path()))
        self.btn_logs.clicked.connect(lambda: self._open(os.path.join(data_dir(), "logs")))
        for w in (self.r_from, self.r_to):
            w.valueChanged.connect(self.refresh_next)
        self.prefix.textChanged.connect(self.refresh_next)
        self.blocked.textChanged.connect(self.refresh_next)
        self.lic_row.edit.textChanged.connect(self.refresh_files)
        self.lic_source.currentIndexChanged.connect(self._lic_source_changed)
        self.btn_lic_down.clicked.connect(self.lic_download)
        self.btn_lic_up.clicked.connect(self.lic_upload)
        self._lic_source_changed()
        self.ms_row.edit.textChanged.connect(self.refresh_files)
        self.refresh_files()
