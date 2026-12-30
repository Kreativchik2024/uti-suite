"""Общие компоненты разделов УТИ Флешера: один вид и одно поведение в Камере, Модуле связи, Роутере, Мини-ПК.

StageList    — список этапов: значок слева (цветной только он), текст нейтральный, активный — жирный,
               ошибка — красным текстом.
SessionStrip — полоса счётчиков сессии: Готово, Ошибки, Время устройства, Среднее время, Время сессии.
ErrorCard    — карточка ошибки: причина, «что делать», основная и вторичная кнопка, Enter = основная.
LogView      — журнал: уровни и цвета, «Только события», контекстное меню (копировать, последняя ошибка,
               сохранить, папка журналов), следование за концом (LogFollower).

Цвета — только через QSS (uti/theme.py) и свойства state / tone; виджеты сами палитру не задают.
"""

import os
import time
from datetime import datetime

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QKeySequence, QShortcut,
                           QTextBlockFormat, QTextCharFormat, QTextCursor)
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu,
                               QMessageBox, QPushButton, QSizePolicy, QTextEdit, QVBoxLayout, QWidget)

from . import theme


def _l(key, default):
    return theme.LABELS.get(key, default)


def fmt_hms(sec):
    if sec is None:
        return "—"
    sec = int(sec)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


# ------------------------------------------------------------------ этапы
STAGE_MARKS = {"pending": "○", "active": "●", "done": "✔", "error": "✘", "skip": "–"}


class StageRow(QWidget):
    """Строка этапа: значок + название. state — pending | active | done | error | skip."""

    def __init__(self, title, wrap=True):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setSpacing(theme.S["sm"])
        self.mark = QLabel()
        self.mark.setObjectName("stageMark")
        self.mark.setFixedWidth(18)
        self.mark.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.text = QLabel(title)
        self.text.setObjectName("stageText")
        self.text.setWordWrap(wrap)
        self.title = self.text                      # прежнее имя (Камера: StageItem.title)
        lay.addWidget(self.mark, 0, Qt.AlignTop)
        lay.addWidget(self.text, 1)
        self.state = None
        self.set("pending")

    def set(self, state):
        if state not in STAGE_MARKS:
            state = "pending"
        if state == self.state:
            return
        self.state = state
        self.mark.setText(STAGE_MARKS[state])
        theme.set_state(self.mark, "state", state)
        theme.set_state(self.text, "state", state)


class StageList(QWidget):
    """Список этапов. items — [(ключ, название)]; rows — {ключ: StageRow} в порядке этапов."""

    def __init__(self, items, spacing=2, wrap=True):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(spacing)
        self.rows = {}
        for key, title in items:
            row = StageRow(title, wrap)
            self.rows[key] = row
            lay.addWidget(row)

    def set(self, key, state):
        row = self.rows.get(key)
        if row is not None:
            row.set(state)

    def reset(self):
        for row in self.rows.values():
            row.set("pending")

    def states(self):
        return {k: r.state for k, r in self.rows.items()}

    def setSpacing(self, n):                         # noqa: N802 — как у QLayout
        self.layout().setSpacing(n)


# ------------------------------------------------------------------ счётчики сессии
STRIP_ITEMS = (("done", "Готово"), ("errors", "Ошибки"), ("device", "Время устройства"),
               ("avg", "Среднее время"), ("session", "Время сессии"))
_STRIP_LABEL_KEYS = {"done": "done", "errors": "errors", "device": "device_time", "avg": "avg", "session": "session"}


def tabular_font(size_pt=15, bold=True):
    """Шрифт с табличными цифрами (OpenType tnum у Inter): цифры одной ширины, таймер не «прыгает»."""
    f = QFont(theme.FONT_UI, size_pt, QFont.Bold if bold else QFont.Normal)
    try:
        f.setFeature(QFont.Tag("tnum"), 1)
    except (AttributeError, TypeError):             # Qt < 6.7: без tnum — цифры моноширинным шрифтом
        f = QFont(theme.FONT_MONO, size_pt, QFont.Bold if bold else QFont.Normal)
    return f


class SessionStrip(QFrame):
    """Полоса счётчиков. keys — какие ячейки показать (по умолчанию все из STRIP_ITEMS).
    framed=False — без своей рамки (внутри карточки)."""

    def __init__(self, keys=None, framed=True):
        super().__init__()
        self.setObjectName("strip" if framed else "stripBare")
        keys = keys or [k for k, _ in STRIP_ITEMS]
        titles = dict(STRIP_ITEMS)
        g = QGridLayout(self)
        self._grid = g
        g.setHorizontalSpacing(theme.S["xl"])
        g.setVerticalSpacing(0)
        self.values, self.captions = {}, {}
        for i, key in enumerate(keys):
            cap = QLabel(_l(_STRIP_LABEL_KEYS.get(key, key), titles.get(key, key)))
            cap.setObjectName("stripCaption")
            val = QLabel("0" if key in ("done", "errors") else "—")
            val.setObjectName("stripValue")
            val.setFont(tabular_font())
            val.setTextInteractionFlags(Qt.NoTextInteraction)
            g.addWidget(cap, 0, i)
            g.addWidget(val, 1, i)
            g.setColumnStretch(i, 1)
            self.values[key], self.captions[key] = val, cap
        self.set_compact(False)

    def set_compact(self, on):
        m = (theme.S["md"], 4, theme.S["md"], 4) if on else (theme.S["lg"], theme.S["sm"], theme.S["lg"], theme.S["sm"])
        if self.objectName() == "stripBare":
            m = (0, 0, 0, 0)
        self._grid.setContentsMargins(*m)
        self._grid.setHorizontalSpacing(theme.S["lg"] if on else theme.S["xl"])

    def set(self, key, text):
        if key in self.values and self.values[key].text() != text:
            self.values[key].setText(text)

    def set_time(self, key, seconds):
        self.set(key, fmt_hms(seconds))

    def set_counts(self, done, errors):
        self.set("done", str(done))
        self.set("errors", str(errors))
        if "done" in self.values:
            theme.set_tone(self.values["done"], "ok" if done else "idle")
        if "errors" in self.values:
            theme.set_tone(self.values["errors"], "err" if errors else "idle")


# ------------------------------------------------------------------ карточка ошибки
class ErrorCard(QFrame):
    """Карточка ошибки: заголовок, причина (красным), подсказка «что делать», кнопки.
    primary — основная кнопка (акцент, Enter, пока карточка видна); secondary — вторичная.
    Нет primary и secondary — одна кнопка «Скрыть» (только отображение, поток не ждёт)."""
    primaryClicked = Signal()
    secondaryClicked = Signal()

    def __init__(self, title="Ошибка", primary=None, secondary=None):
        super().__init__()
        self.setObjectName("errCard")
        v = QVBoxLayout(self)
        v.setContentsMargins(theme.S["lg"], theme.S["md"], theme.S["lg"], theme.S["md"])
        v.setSpacing(theme.S["sm"])
        self.title = QLabel(title)
        self.title.setObjectName("errTitle")
        head = QHBoxLayout()
        head.setSpacing(theme.S["sm"])
        head.addWidget(self.title, 1)
        v.addLayout(head)
        self.reason = QLabel()
        self.reason.setObjectName("errText")
        self.reason.setWordWrap(True)
        self.reason.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.reason)
        self.hint = QLabel()
        self.hint.setObjectName("errHint")
        self.hint.setWordWrap(True)
        v.addWidget(self.hint)
        v.addStretch(1)                             # карточка выше содержимого — кнопки прижаты к низу
        row = QHBoxLayout()
        row.setSpacing(theme.S["sm"])
        self.row = row                              # сюда раздел может добавить свои поля (Камера: «с этапа»)
        row.addStretch(1)
        self.btn_primary = self.btn_secondary = None
        if primary:
            self.btn_primary = QPushButton(primary)
            self.btn_primary.setObjectName("start")
            self.btn_primary.setToolTip("Клавиша: Enter")
            self.btn_primary.clicked.connect(self.primaryClicked.emit)
            row.addWidget(self.btn_primary)
        if secondary or not primary:
            self.btn_secondary = QPushButton(secondary or _l("hide", "Скрыть"))
            self.btn_secondary.clicked.connect(self.secondaryClicked.emit)
            if not primary and not secondary:        # только «Скрыть» — в строке заголовка (карточка ниже)
                self.btn_secondary.clicked.connect(self.hide)
                self.btn_secondary.setObjectName("pick")
                head.addWidget(self.btn_secondary, 0, Qt.AlignTop)
            else:
                row.addWidget(self.btn_secondary)
        for b in (self.btn_primary, self.btn_secondary if primary or secondary else None):
            if b is not None:
                b.setMinimumHeight(34)
        if primary or secondary:
            v.addLayout(row)
        self._enters = []
        self.hide()

    def show_error(self, reason, hint="", title=None):
        if title is not None:
            self.title.setText(title)
        self.reason.setText(reason)
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        self.show()

    def _press_primary(self):
        b = self.btn_primary
        if b is not None and self.isVisible() and b.isEnabled():
            b.click()

    def _ensure_keys(self):
        if self._enters or self.btn_primary is None:
            return
        win = self.window()
        for key in (Qt.Key_Return, Qt.Key_Enter):
            sc = QShortcut(QKeySequence(key), win)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(self._press_primary)
            self._enters.append(sc)

    def showEvent(self, ev):
        super().showEvent(ev)
        self._ensure_keys()
        for sc in self._enters:
            sc.setEnabled(True)

    def hideEvent(self, ev):
        super().hideEvent(ev)
        for sc in self._enters:
            sc.setEnabled(False)


# ------------------------------------------------------------------ журнал
PAUSE_S = 6.0      # сколько секунд не мешать оператору, листающему журнал вверх
NEAR_PX = 24       # «почти внизу» — считаем, что внизу


class LogFollower(QObject):
    """Журнал «следует» за работой: новые строки всегда видны без ручной прокрутки.
    Оператор прокрутил вверх (читает историю) — не дёргаем, но через PAUSE_S секунд без касаний
    журнал снова уезжает к последней строке."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.bar = view.verticalScrollBar()
        self._touched = 0.0
        self._ours = False
        self.bar.valueChanged.connect(self._on_value)
        self.bar.rangeChanged.connect(lambda *_: self._maybe_follow())
        view.viewport().installEventFilter(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(int(PAUSE_S * 1000))
        self._timer.timeout.connect(self.to_end)

    def at_bottom(self):
        return self.bar.maximum() - self.bar.value() <= NEAR_PX

    def _on_value(self, _v):
        if not self._ours:
            self._touched = 0.0 if self.at_bottom() else time.monotonic()
            if self._touched:
                self._timer.start()
            else:
                self._timer.stop()

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.Wheel, QEvent.MouseButtonPress):
            self._touched = time.monotonic()
            self._timer.start()
        return False

    def _maybe_follow(self):
        if self._touched and time.monotonic() - self._touched < PAUSE_S:
            return
        self.to_end()

    def to_end(self):
        self._timer.stop()
        self._ours = True
        try:
            self.bar.setValue(self.bar.maximum())
        finally:
            self._ours = False
        self._touched = 0.0


def follow(view):
    """Подключить «следование» к QTextEdit/QPlainTextEdit; возвращает объект."""
    view._follower = LogFollower(view)
    return view._follower


# уровень → цвет палитры; «info» — подробности (скрываются фильтром «Только события»)
LOG_COLORS = {"info": "info", "note": "text", "event": "cyan", "ok": "green", "warn": "amber", "error": "red"}
LOG_TAGS = {"info": "инфо", "note": "инфо", "event": "событие", "ok": "успех", "warn": "внимание", "error": "ошибка"}


class LogView(QTextEdit):
    """Журнал раздела. add(текст, уровень) — строка с временем; heading=True — заголовок кеглем heading_size.
    Хранит записи сам: фильтр «Только события» перерисовывает без потерь; сохраняется всё, без фильтра."""
    filterChanged = Signal(bool)

    def __init__(self, placeholder="", log_dir=None, name="журнал", max_lines=5000, heading_size=12):
        super().__init__()
        self.setReadOnly(True)
        self.setObjectName("log")
        self.heading_size = heading_size
        self.log_dir = log_dir                      # папка журналов раздела (str или функция) — пункт меню
        self.name = name                            # имя файла при «Сохранить журнал…»
        self.max_lines = max(1, max_lines)
        self.setUndoRedoEnabled(False)
        self._blocks = []  # число блоков Qt у каждой видимой записи, включая переводы строк
        self._pending = []
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.timeout.connect(self.flush)
        self.items = []                             # (время, текст, уровень, заголовок)
        self.only_events = False
        self._toggle = None
        hint = "Правый клик — копировать или сохранить журнал."
        self.setPlaceholderText(placeholder or hint)      # Qt показывает только одну строку
        self.follower = follow(self)

    # ---- запись ----
    def add(self, msg, kind="info", ts=None, heading=False):
        item = (ts or datetime.now().strftime("%H:%M:%S"), str(msg), kind if kind in LOG_COLORS else "info",
                bool(heading))
        if len(self.items) >= self.max_lines:
            self.flush()
            self._trim(min(len(self.items), len(self.items) + 1 - self.max_lines * 4 // 5))
        self.items.append(item)
        if self._shown(item):
            self._pending.append(item)
            if not self.isVisible() or len(self._pending) >= 128 or kind == "error" or heading:
                self.flush()
            elif not self._flush_timer.isActive():
                self._flush_timer.start(16)

    def flush(self):
        if not self._pending:
            return
        self._flush_timer.stop()
        batch, self._pending = self._pending, []
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()
        for item in batch:
            self._write(cursor, item)
        cursor.endEditBlock()

    def _trim(self, count):
        visible = sum(self._shown(i) for i in self.items[:count])
        del self.items[:count]
        if not visible:
            return
        blocks = sum(self._blocks[:visible])
        del self._blocks[:visible]
        if not self._blocks:
            self.clear()
            return
        first = self.document().findBlockByNumber(blocks)
        cursor = QTextCursor(self.document())
        cursor.setPosition(first.position(), QTextCursor.KeepAnchor)
        cursor.removeSelectedText()

    def _reset_document(self):
        self._flush_timer.stop()
        self._pending.clear()
        self._blocks.clear()
        self.clear()

    def clear_log(self):
        self.items.clear()
        self._reset_document()

    def _shown(self, item):
        return not (self.only_events and item[2] == "info" and not item[3])

    def _write(self, cursor, item):
        ts, msg, kind, heading = item
        c = theme.C
        cursor.movePosition(QTextCursor.End)
        block = QTextBlockFormat()
        block.setTopMargin(10 if heading else 0)
        if cursor.position():
            cursor.insertBlock(block)
        else:
            cursor.setBlockFormat(block)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(c["log_ts"]))
        start = cursor.blockNumber()
        cursor.insertText(f"{ts}  ", fmt)
        fmt.setForeground(QColor(c[LOG_COLORS[kind]]))
        if heading or kind in ("event", "warn", "error", "ok"):
            fmt.setFontWeight(QFont.Bold if heading else QFont.DemiBold)
        if heading:
            fmt.setFontPointSize(self.heading_size)
        cursor.insertText(msg, fmt)
        self._blocks.append(cursor.blockNumber() - start + 1)

    def rerender(self):
        self._reset_document()
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()
        for item in self.items:
            if self._shown(item):
                self._write(cursor, item)
        cursor.endEditBlock()
        self.follower.to_end()

    # ---- фильтр ----
    def set_only_events(self, on):
        on = bool(on)
        if on == self.only_events:
            return
        self.only_events = on
        if self._toggle is not None and self._toggle.isChecked() != on:
            self._toggle.blockSignals(True)
            self._toggle.setChecked(on)
            self._toggle.blockSignals(False)
        self.rerender()
        self.filterChanged.emit(on)

    def bind_filter(self, toggle):
        """Переключатель «Только события» в заголовке журнала (QCheckBox/Toggle) — в одну сторону с меню."""
        self._toggle = toggle
        toggle.setChecked(self.only_events)
        toggle.toggled.connect(self.set_only_events)

    # ---- действия ----
    def last_error(self):
        return next((i for i in reversed(self.items) if i[2] == "error"), None)

    def copy_last_error(self):
        it = self.last_error()
        if it:
            QApplication.clipboard().setText(f"{it[0]} {it[1]}")
        return bool(it)

    def plain_text(self):
        return "\n".join(f"{ts}\t{LOG_TAGS.get(kind, kind)}\t{msg}" for ts, msg, kind, _h in self.items)

    def folder(self):
        d = self.log_dir() if callable(self.log_dir) else self.log_dir
        return d if d and os.path.isdir(d) else None

    def save_to(self, path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.plain_text() + "\n")

    def save_dialog(self):
        start = self.folder() or os.path.expanduser("~")
        name = f"{self.name}_{datetime.now():%Y-%m-%d_%H-%M}.txt"
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить журнал", os.path.join(start, name),
                                              "Текст (*.txt);;Все файлы (*)")
        if not path:
            return False
        try:
            self.save_to(path)
        except OSError as e:
            QMessageBox.warning(self, "Журнал не сохранён", f"Не удалось записать файл:\n{path}\n\n{e}\n\n"
                                "Выберите другую папку (например, «Документы») и сохраните снова.")
            return False
        return True

    def open_folder(self):
        d = self.folder()
        if d:
            QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def build_menu(self):
        m = QMenu(self)
        a = m.addAction("Копировать")
        a.setShortcut(QKeySequence.Copy)
        a.setEnabled(self.textCursor().hasSelection())
        a.triggered.connect(self.copy)
        a = m.addAction("Выделить всё")
        a.setShortcut(QKeySequence.SelectAll)
        a.triggered.connect(self.selectAll)
        a = m.addAction("Копировать последнюю ошибку")
        a.setEnabled(self.last_error() is not None)
        a.triggered.connect(self.copy_last_error)
        m.addSeparator()
        a = m.addAction(_l("only_events", "Только события"))
        a.setCheckable(True)
        a.setChecked(self.only_events)
        a.toggled.connect(self.set_only_events)
        m.addSeparator()
        a = m.addAction("Сохранить журнал…")
        a.setEnabled(bool(self.items))
        a.triggered.connect(self.save_dialog)
        if self.folder():
            m.addAction("Открыть папку журналов").triggered.connect(self.open_folder)
        return m

    def contextMenuEvent(self, ev):
        self.build_menu().exec(ev.globalPos())


def first_focus(button):
    """Начальный фокус окна — на основной кнопке (иначе рамка фокуса достаётся первой кнопке шапки
    и выглядит как акцент второстепенного действия)."""
    button.setFocus(Qt.OtherFocusReason)
    QTimer.singleShot(0, button, lambda: button.isVisible() and button.window().focusWidget() is None
                      and button.setFocus(Qt.OtherFocusReason))


def chip(text="", tone=None, large=False):
    """Чип-статус: QLabel#chip, цвета по tone (ok | warn | err | busy | без тона — приглушённый)."""
    lbl = QLabel(text)
    lbl.setObjectName("chip")
    if large:
        lbl.setProperty("size", "lg")
    if tone:
        lbl.setProperty("tone", tone)
    lbl.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return lbl


# ------------------------------------------------------------------ готовность перед стартом
def readiness(items):
    """items — [{"text", "ok", "required"=True, ...}]. Возвращает (можно стартовать, [красные обязательные],
    [необязательные с предупреждением])."""
    missing = [i["text"] for i in items if i.get("required", True) and not i.get("ok")]
    warns = [i["text"] for i in items if not i.get("required", True) and not i.get("ok")]
    return not missing, missing, warns


class ReadyBar(QFrame):
    """«Готовность» перед стартом — одна строка чипов: ✔ зелёный, ✘ красный (обязательный — «Старт» закрыт),
    ! янтарный (необязательный — только предупреждение). У не-зелёного пункта с fix — кнопка «Исправить».
    set_items([{"text", "ok", "required", "fix": функция, "tip"}]); ready — можно ли стартовать."""
    changed = Signal(bool)

    def __init__(self, title="Готовность", framed=False):
        super().__init__()
        self.setObjectName("readyBar")
        if framed:
            self.setProperty("framed", "true")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(theme.S["sm"])
        self._lay = lay
        cap = QLabel(title + ":")
        cap.setObjectName("caption")
        lay.addWidget(cap)
        self._extra = []                             # чужие виджеты в начале строки (чип источника файлов Камеры)
        self._items = []
        self._dyn = []
        self.ready = True
        lay.addStretch(1)

    def add_widget(self, w):
        """Встроить готовый чип раздела (например, источник файлов Камеры) первым пунктом."""
        self._lay.insertWidget(1 + len(self._extra), w)
        self._extra.append(w)

    def set_items(self, items):
        for w in self._dyn:
            w.hide()
            w.deleteLater()
        self._dyn = []
        pos = 1 + len(self._extra)
        for it in items:
            ok, req = bool(it.get("ok")), it.get("required", True)
            mark = "✓" if ok else ("✕" if req else "!")
            c = chip(f"{mark} {it['text']}", "ok" if ok else ("err" if req else "warn"))
            tip = it.get("tip") or ""
            if not ok:
                tip = (tip + "\n" if tip else "") + ("Обязательно: «Старт» недоступен, пока не исправлено"
                                                     if req else "Не обязательно: можно работать, но проверьте")
            c.setToolTip(tip)
            self._lay.insertWidget(pos, c)
            pos += 1
            self._dyn.append(c)
            if not ok and it.get("fix"):
                b = QPushButton("Исправить")
                b.setObjectName("pick")
                b.setToolTip(f"Исправить: {it['text']}")
                b.clicked.connect(it["fix"])
                self._lay.insertWidget(pos, b)
                pos += 1
                self._dyn.append(b)
        self._items = list(items)
        ready = readiness(items)[0]
        if ready != self.ready:
            self.ready = ready
            self.changed.emit(ready)
        self.ready = ready
        return ready

    def missing(self):
        return readiness(self._items)[1]


# ------------------------------------------------------------------ итог на всё окно
class ResultView(QWidget):
    """Итог поверх всего окна: огромное слово (ГОДЕН / БРАК), чей итог, причины и кнопки — видно с двух метров.
    buttons — [(подпись, функция)]: первая основная (Enter). Esc и «Закрыть» — просто убрать экран.
    Любая кнопка сначала убирает экран, потом зовёт функцию."""

    def __init__(self, win):
        super().__init__(win)
        self.setObjectName("far")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.win = win
        v = QVBoxLayout(self)
        v.setContentsMargins(40, 28, 40, 28)
        v.setSpacing(theme.S["md"])
        v.addStretch(1)
        self.title, self.who, self.note = QLabel(), QLabel(), QLabel()
        self.reasons = QLabel()
        for lbl, name in ((self.title, "resTitle"), (self.who, "resWho"), (self.reasons, "resText"), (self.note, "resNote")):
            lbl.setObjectName(name)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setWordWrap(True)
            lbl.setTextFormat(Qt.PlainText)
            v.addWidget(lbl)
        self.who.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addStretch(1)
        self.row = QHBoxLayout()
        self.row.setSpacing(theme.S["md"])
        v.addLayout(self.row)
        self.buttons = []
        self._keys = []
        for key, fn in ((Qt.Key_Return, self._primary), (Qt.Key_Enter, self._primary), (Qt.Key_Escape, self.hide)):
            sc = QShortcut(QKeySequence(key), win)
            sc.setContext(Qt.WindowShortcut)
            sc.setEnabled(False)
            sc.activated.connect(fn)
            self._keys.append(sc)
        win.installEventFilter(self)
        self.hide()

    def show_result(self, tone, title, who="", reasons=(), buttons=()):
        theme.set_state(self, "tone", tone)
        theme.set_state(self.title, "tone", tone)
        self.title.setText(title)
        self.who.setText(who)
        self.who.setVisible(bool(who))
        more = len(reasons) - 5
        self.reasons.setText("\n".join(list(reasons)[:5]) + (f"\n…и ещё {more} — в журнале" if more > 0 else ""))
        self.reasons.setVisible(bool(reasons))
        self.set_note("")
        while self.row.count():
            w = self.row.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        self.buttons = []
        self.row.addStretch(1)
        for i, (text, fn) in enumerate(list(buttons) + [("Закрыть", None)]):
            b = QPushButton(text)
            b.setObjectName("resBtn")
            b.setProperty("main", "true" if i == 0 else "false")
            b.setMinimumHeight(56)
            b.clicked.connect(lambda _=False, fn=fn: self._click(fn))
            self.row.addWidget(b)
            self.buttons.append(b)
        self.row.addStretch(1)
        self.setGeometry(self.win.rect())
        self.show()
        self.raise_()
        self.buttons[0].setFocus(Qt.OtherFocusReason)

    def set_note(self, text, tone=""):
        """Строка под причинами: «Уже был на проверке…» (приходит с сайта позже итога)."""
        self.note.setText(text)
        self.note.setVisible(bool(text))
        theme.set_state(self.note, "tone", tone)

    def _click(self, fn):
        self.hide()
        if fn is not None:
            fn()

    def _primary(self):
        if self.isVisible() and self.buttons:
            self.buttons[0].click()

    def showEvent(self, ev):
        super().showEvent(ev)
        for sc in self._keys:
            sc.setEnabled(True)

    def hideEvent(self, ev):
        super().hideEvent(ev)
        for sc in self._keys:
            sc.setEnabled(False)

    def eventFilter(self, obj, ev):
        if obj is getattr(self, "win", None) and ev.type() == QEvent.Resize and self.isVisible():   # окно уже удаляется
            self.setGeometry(self.win.rect())
        return False


# ------------------------------------------------------------------ режим «издалека» (F11)
NEXT_HINT_FAR = "Отключите устройство и подключите следующее"


def far_state(kind, stage="", pct=None, reason="", hint=""):
    """Тексты режима «издалека» по состоянию раздела: wait | busy | ok | err.
    Возвращает {"title", "stage", "tone"} — один словарь для всех разделов."""
    if kind == "busy":
        title = f"Идёт: {stage}" if stage else "Идёт работа"
        if pct is not None:
            title += f" {int(pct)}%"
        return {"title": title, "stage": hint, "tone": "busy"}
    if kind == "ok":
        return {"title": "ГОТОВО", "stage": hint or NEXT_HINT_FAR, "tone": "ok"}
    if kind == "err":
        return {"title": "ОШИБКА", "stage": reason or "причина — в журнале", "tone": "err"}
    return {"title": "Подключите устройство", "stage": hint, "tone": "idle"}


class FarView(QWidget):
    """Полноэкранный вид поверх окна раздела: огромный итог и этап, фон по итогу, счётчик за смену, одна
    большая кнопка «Старт / Стоп». F11 — войти/выйти, Esc — только выйти (ничего не останавливает).

    provider() → {"title", "stage", "tone", "asking"(bool), "btn_hint"} (см. far_state) — читает то же состояние
    окна, что обновляют сигналы раздела; опрос 4 раза в секунду, только пока режим включён.
    Кнопка нажимает настоящие «Стоп» (с подтверждением раздела) или «Старт» окна — логика та же.
    asking=True (карточка ошибки ждёт решения) — режим выключается сам: решение принимается в обычном окне."""

    def __init__(self, win, provider, start_btn, stop_btn, section=None):
        super().__init__(win)
        self.setObjectName("far")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.win, self.provider, self.section = win, provider, section
        self.start_btn, self.stop_btn = start_btn, stop_btn
        self._prev = None
        v = QVBoxLayout(self)
        v.setContentsMargins(48, 40, 48, 40)
        v.setSpacing(theme.S["lg"])
        top = QHBoxLayout()
        self.count = QLabel()
        self.count.setObjectName("farCount")
        top.addWidget(self.count, 1)
        hint = QLabel("F11 или Esc — обычный вид")
        hint.setObjectName("farHint")
        top.addWidget(hint, 0, Qt.AlignTop)
        v.addLayout(top)
        v.addStretch(1)
        self.title = QLabel()
        self.title.setObjectName("farTitle")
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setWordWrap(True)
        v.addWidget(self.title)
        self.stage = QLabel()
        self.stage.setObjectName("farStage")
        self.stage.setAlignment(Qt.AlignCenter)
        self.stage.setWordWrap(True)
        v.addWidget(self.stage)
        v.addStretch(1)
        self.btn = QPushButton()
        self.btn.setObjectName("farBtn")
        self.btn.setMinimumHeight(90)
        self.btn.clicked.connect(self._press)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.btn, 2)
        row.addStretch(1)
        v.addLayout(row)
        self.hide()
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.refresh)
        win.installEventFilter(self)
        f11 = QShortcut(QKeySequence(Qt.Key_F11), win)
        f11.setContext(Qt.WindowShortcut)
        f11.activated.connect(self.toggle)
        self.esc = QShortcut(QKeySequence(Qt.Key_Escape), win)
        self.esc.setContext(Qt.WindowShortcut)
        self.esc.setEnabled(False)
        self.esc.activated.connect(self.leave)
        self._shortcuts = (f11, self.esc)

    def active(self):
        return self.isVisible()

    def toggle(self):
        self.leave() if self.active() else self.enter()

    def enter(self):
        if self.active():
            return
        w = self.win
        self._prev = {"max": w.isMaximized(), "full": w.isFullScreen(), "geo": w.normalGeometry()
                      if w.isMaximized() else w.geometry()}
        w._far_active = True                         # uti/geometry: полноэкранный вид не запоминается
        self.setGeometry(w.rect())
        self.show()
        self.raise_()
        self.esc.setEnabled(True)
        self.refresh()
        self.timer.start()
        w.showFullScreen()
        self.btn.setFocus(Qt.OtherFocusReason)

    def leave(self):
        if not self.active():
            return
        self.timer.stop()
        self.esc.setEnabled(False)
        self.hide()
        w, prev = self.win, self._prev or {}
        if prev.get("full"):
            pass
        elif prev.get("max"):
            w.showMaximized()
        else:
            w.showNormal()
            if prev.get("geo") is not None and not prev["geo"].isEmpty():
                w.setGeometry(prev["geo"])
        w._far_active = False
        if self.start_btn.isEnabled() and self.start_btn.isVisible():
            self.start_btn.setFocus(Qt.OtherFocusReason)

    def eventFilter(self, obj, ev):
        if obj is getattr(self, "win", None) and ev.type() == QEvent.Resize and self.isVisible():   # окно уже удаляется
            self.setGeometry(self.win.rect())
        return False

    def counts_text(self):
        try:
            from . import counters
            done, err = counters.by_section().get(self.section, (0, 0))
        except Exception:                            # noqa: BLE001
            return ""
        return f"Сегодня: {done} готово / {err} ошибок"

    def refresh(self):
        try:
            d = self.provider() or {}
        except Exception:                            # noqa: BLE001 — окно раздела в переходном состоянии
            return
        if d.get("asking"):                          # карточка ошибки ждёт решения — в обычный вид
            self.leave()
            return
        if self.title.text() != d.get("title", ""):
            self.title.setText(d.get("title", ""))
        if self.stage.text() != d.get("stage", ""):
            self.stage.setText(d.get("stage", ""))
        self.stage.setVisible(bool(d.get("stage")))
        tone = d.get("tone", "idle")
        if self.property("tone") != tone:
            theme.set_state(self, "tone", tone)
        self.count.setText(self.counts_text())
        stop = self.stop_btn.isEnabled()
        start = self.start_btn.isEnabled()
        text = "■  Стоп" if stop else ("Старт" if start else (d.get("btn_hint") or "Старт недоступен"))
        if self.btn.text() != text:
            self.btn.setText(text)
        if (self.btn.property("stop") == "true") != stop:
            theme.set_state(self.btn, "stop", "true" if stop else "false")
        self.btn.setEnabled(stop or start)

    def _press(self):
        if self.stop_btn.isEnabled():
            self.stop_btn.click()                    # «Стоп» раздела — с его подтверждением
        elif self.start_btn.isEnabled():
            self.start_btn.click()
        self.refresh()
