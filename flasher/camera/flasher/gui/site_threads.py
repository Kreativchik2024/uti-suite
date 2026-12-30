"""Фоновые запросы к сайту учёта и общий вход оператора."""

from PySide6.QtCore import QThread, Signal


def shared_login():
    """Общий вход «УТИ Флешер» (uti.login, uti.session) или None — раздел запущен отдельно, вход свой."""
    try:
        from uti import login, session
    except ImportError:
        return None
    return login, session


def team_label(team):
    """«Иванов О.П.» / «Иванов О.П. + 2» — для кнопки в шапке."""
    return team[0] + (f" + {len(team) - 1}" if len(team) > 1 else "")


class SiteLookupThread(QThread):
    """Записи сайта по номеру камеры (цепочка: прошивка, кронштейн) — в фоне.
    done(номер, список записей | текст ошибки)."""
    done = Signal(str, object)

    def __init__(self, s, serial):
        super().__init__()
        self.s, self.serial = s, serial

    def run(self):
        from .. import site
        try:
            chain = site.Site(self.s, timeout=5).camera(self.serial)
        except site.SiteError as e:
            chain = str(e)
        except Exception as e:                           # noqa: BLE001
            chain = f"{type(e).__name__}: {e}"
        self.done.emit(self.serial, chain)


class SiteFlushThread(QThread):
    """Отправка очереди на сайт в фоне: прошивка и окно не ждут сеть."""
    sig_log = Signal(str, str)
    done = Signal(int, int)
    report = {}                                          # последний отчёт: offline, waiting (см. site.flush)

    def __init__(self, s, pins):
        super().__init__()
        self.s, self.pins = s, dict(pins)
        self.report = {}

    def run(self):
        from .. import site
        try:
            sent, left = site.flush(self.s, self.pins, lambda m, k="info": self.sig_log.emit(m, k), self.report)
        except Exception as e:                           # noqa: BLE001 — диск и т. п.
            self.sig_log.emit(f"Сайт: ошибка отправки очереди: {e}", "warn")
            sent, left = 0, len(site.pending())
        self.done.emit(sent, left)


def queue_reason(report, left):
    """Почему записи остались в очереди — строка для журнала (None — сообщать нечего)."""
    if not left:
        return None
    if report.get("offline"):
        return f"Сайт недоступен — в очереди {left}, отправятся позже"
    if report.get("waiting"):
        return (f"В очереди {left}: ждут входа исполнителей {', '.join(report['waiting'])} "
                "(нужен их ПИН — «Оператор»)")
    return None
