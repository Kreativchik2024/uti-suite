"""Курсоры УТИ Флешера — одно место на всю программу (подключается в theme.apply(app)).

install(app) ставит фильтр событий на приложение. Каждый виджет при первом показе (QEvent.Polish)
получает курсор по своему типу, разделы ничего не делают вручную:
  рука            — кнопки (QPushButton, QToolButton, QCheckBox, QRadioButton), выпадающие списки, вкладки,
                    ползунки, пункты выпадающих списков и подсказок ввода, а также любой виджет со свойством
                    clickable=True (свойство можно ставить и после показа — курсор обновится);
  I-образный      — поля ввода: Qt ставит сам (QLineEdit, QTextEdit, поле спинбокса, редактируемый список);
  изменение размера — ручки QSplitter: Qt ставит сам по ориентации;
  стрелка         — недоступные элементы: Qt показывает курсор ближайшего доступного родителя, поэтому руки
                    над disabled-кнопкой нет. Менеджер на EnabledChange снимает руку с недоступного и
                    возвращает при включении (cursor() виджета соответствует тому, что видно).
clickable=False — снять руку с виджета (например, кнопка-надпись, которая ничего не делает).

Долгие операции:
  wait_cursor()            — синхронный блок (окно и так занято): часики, в finally возвращается как было;
  busy_while(widget, thr)  — фоновый поток: окно работает, на свободных местах окна стрелка с индикатором
                             (BusyCursor), кнопки и поля сохраняют свои курсоры. Вызывать ДО thr.start().
"""

from contextlib import contextmanager

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QApplication, QComboBox, QDial, QSlider,
                               QTabBar, QWidget)

HAND = Qt.PointingHandCursor
_HAND_TYPES = (QAbstractButton, QComboBox, QTabBar, QSlider, QDial)
_AUTO = "_utiCursor"                 # курсор поставлен здесь (а не разделом) — можно менять и снимать
_BUSY = "_utiBusy"                   # счётчик фоновых операций окна
_EVENTS = (QEvent.Polish, QEvent.EnabledChange, QEvent.DynamicPropertyChange)


def wanted(w):
    """Какой курсор нужен виджету: HAND или None (оставить как есть / курсор родителя)."""
    v = w.property("clickable")
    if v is not None:
        return HAND if v else None
    if isinstance(w, _HAND_TYPES):
        return HAND
    return None


def _popup_list(w):
    """Список в выпадающем окне (пункты QComboBox, подсказки QCompleter) — пункты кликабельны."""
    if not isinstance(w, QAbstractItemView):
        return False
    win = w.window()
    return bool(win and win.windowFlags() & Qt.Popup == Qt.Popup)


def apply(w):
    """Поставить или снять курсор виджета по правилам модуля. Свой курсор раздела не трогаем."""
    if not isinstance(w, QWidget):
        return
    if _popup_list(w):
        vp = w.viewport()
        if not vp.testAttribute(Qt.WA_SetCursor):
            vp.setCursor(HAND)
        return
    if w.isWindow():
        return
    auto = bool(w.property(_AUTO))
    if w.testAttribute(Qt.WA_SetCursor) and not auto:
        return                                     # раздел поставил курсор сам (рука, изменение размера…)
    shape = wanted(w) if w.isEnabled() else None   # недоступный — курсор родителя (стрелка), без руки
    if shape is None:
        if auto:
            w.unsetCursor()
            w.setProperty(_AUTO, None)
        return
    if not auto or w.cursor().shape() != shape:
        w.setCursor(shape)
        w.setProperty(_AUTO, True)


class _Filter(QObject):
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Polish and obj.objectName() == "qt_spinbox_lineedit":
            obj.setTextMargins(8, 0, 0, 0)         # число в QSpinBox липло к рамке: отступ из QSS Qt здесь не применяет
        if t in _EVENTS and isinstance(obj, QWidget):
            if t != QEvent.DynamicPropertyChange or bytes(ev.propertyName()) == b"clickable":
                apply(obj)
        return False


_filter = None


def install(app):
    """Включить автокурсоры для всех окон приложения. Повторный вызов ничего не делает."""
    global _filter
    if _filter is None:
        _filter = _Filter(app)
        app.installEventFilter(_filter)
    for w in app.allWidgets():                     # окна, созданные до install, тоже
        apply(w)
    return _filter


def set_clickable(widget, on=True):
    """Сделать виджет кликабельным (рука) или убрать руку."""
    widget.setProperty("clickable", bool(on))
    apply(widget)


@contextmanager
def wait_cursor(shape=Qt.WaitCursor):
    """Синхронная операция: часики поверх всех окон на время блока."""
    QApplication.setOverrideCursor(shape)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


def busy_while(widget, thread):
    """Фоновая операция окна: на свободных местах окна BusyCursor, пока поток не закончится.
    Окно не блокируется, несколько операций подряд учитываются счётчиком. Вызывать до thread.start()."""
    win = widget.window() if widget is not None else None
    if win is None or thread is None:
        return
    n = int(win.property(_BUSY) or 0)
    if n == 0:
        win.setCursor(Qt.BusyCursor)
    win.setProperty(_BUSY, n + 1)

    def done():
        try:
            left = max(0, int(win.property(_BUSY) or 1) - 1)
            win.setProperty(_BUSY, left)
            if left == 0 and win.cursor().shape() == Qt.BusyCursor:
                win.unsetCursor()
        except RuntimeError:                       # окно уже закрыто и удалено
            pass

    thread.finished.connect(done)
