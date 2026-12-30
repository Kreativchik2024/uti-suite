"""Итог проверки модуля одним словом: ГОДЕН / НЕ НАСТРОЕН / БРАК / НЕ ПО ИНСТРУКЦИИ.

«НЕ НАСТРОЕН» важнее «БРАКА»: с чужими настройками (имя сети, частоты) модуль и не должен видеть другие узлы —
сначала записать настройки, потом судить о связи.
"""

from collections import namedtuple

from .fix import FIXABLE

TITLES = {"ok": "ГОДЕН", "fix": "НЕ НАСТРОЕН", "bad": "БРАК", "warn": "НЕ ПО ИНСТРУКЦИИ", "err": "НЕ ПРОВЕРЕН"}
TONES = {"ok": "ok", "fix": "warn", "bad": "err", "warn": "warn", "err": "warn"}
LINK = "топология"                                  # строка проверки «видит ли другие узлы»

Verdict = namedtuple("Verdict", "kind title tone reasons")      # reasons: [(строка проверки, подробности)]


def make(kind, reasons=()):
    return Verdict(kind, TITLES[kind], TONES[kind], list(reasons))


def verdict(rows):
    """rows — строки manet.steps.check [(название, True/False/None, подробности)] или текст ошибки."""
    if isinstance(rows, str):
        return make("err", [("проверка", rows)])
    bad = [(name, str(detail)) for name, ok, detail in rows if ok is False]
    names = {n for n, _ in bad}
    if not bad:
        return make("ok")
    if names & FIXABLE:
        return make("fix", bad)
    return make("bad" if LINK in names else "warn", bad)


def info(rows):
    """(S/N, имя узла) из строк проверки."""
    d = {name: detail for name, _ok, detail in rows} if not isinstance(rows, str) else {}
    return str(d.get("S/N") or ""), str(d.get("имя / ID / IP") or "").split(" / ")[0]


def plain(name, detail):
    """Причина для человека: связь — фразой, остальное — «что: сколько»."""
    if name != LINK:
        return f"{name}: {detail}"
    text = detail[6:] if detail.startswith("БРАК: ") else f"Связь с узлами: {detail}"
    return text[:1].upper() + text[1:]


def reason_text(reasons, limit=2000):
    """Причины одной строкой — в примечание записи на сайте и в таблицу."""
    return "; ".join(plain(n, d) for n, d in reasons)[:limit]


def suggest_fault(reasons):
    """Подсказка для поля «Код неисправности»: сайт подберёт код похожей или заведёт новый."""
    return "Не видит другие узлы" if any(n == LINK for n, _ in reasons) else ""


def seen_text(res):
    """Ответ сайта GET seen → (текст, тон) или ("", "") — записей нет / сайт не ответил."""
    if not isinstance(res, dict) or not res.get("count"):
        return "", ""
    n = int(res["count"])
    times = "раз" if n % 10 not in (2, 3, 4) or n % 100 in (12, 13, 14) else "раза"
    who = f", {res['workers']}" if res.get("workers") else ""
    return (f"Уже был на проверке {n} {times}. Последний — {res.get('record_date') or '?'}{who}: "
            f"{res.get('status_text') or 'без замечаний'}", "warn" if res.get("health") == "red" else "busy")
