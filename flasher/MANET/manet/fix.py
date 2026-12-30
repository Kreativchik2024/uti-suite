"""Проверка модуля на несоответствие инструкции и исправление только того, что расходится.

Для каждого расхождения: что было → что стало и когда исправлено. Отчёт пишется в журнал модуля.
"""

import os
import time

from .api import NodeError
from .steps import STEP_FUNCS, Context, StepError, _atten_for, _set_both, check, need


def _fix_min_atten(ctx):
    ctx.node.set_config_advanced({"minPwAtten": ctx.t.min_atten})
    ctx.settle()
    got = ctx.node.config_advanced().get("minPwAtten")
    need(got == ctx.t.min_atten, f"мин. аттенюация {got}, нужно {ctx.t.min_atten}")


def _fix_power(ctx):
    """Только итоговая мощность (final_power_mw) — без проверки мощностью."""
    di = ctx.node.device_info()
    _set_both(ctx, _atten_for(di, ctx.t, ctx.t.final_power_mw))


# строка проверки → исправление; порядок важен: калибровка раньше мощности (мощность считается от неё),
# сеть раньше остального (после смены IP модуль на новом адресе)
FIXERS = [
    ("лицензия", lambda ctx: STEP_FUNCS["license"](ctx, force=True)),
    ("калибровка: мощность", STEP_FUNCS["calib"]),
    ("калибровка: диапазон", STEP_FUNCS["calib"]),
    ("калибровка: аттенюация TX1/TX2", STEP_FUNCS["calib"]),
    ("мин. аттенюация", _fix_min_atten),
    ("имя / ID / IP", STEP_FUNCS["network"]),
    ("DHCP-сервер", STEP_FUNCS["lan"]),
    ("Data Cache", STEP_FUNCS["lan"]),
    ("настройки .msconf", STEP_FUNCS["import"]),
    ("UART0/UART1", STEP_FUNCS["uart"]),
    ("мощность антенн", _fix_power),
    ("TX1/TX2 (RF Measurement)", _fix_power),
]
FIXABLE = {name for name, _ in FIXERS}


def mismatches(rows):
    """Строки проверки, которые не по инструкции: (название, подробности, можно ли исправить)."""
    return [(name, detail, name in FIXABLE) for name, ok, detail in rows if ok is False]


def number_for(ctx, rows_registry=None):
    """Номер узла для исправления сети: из журнала по S/N, иначе текущий ID модуля."""
    try:
        sn = ctx.node.device_info().get("deviceSn", "")
        cfg_id = int(ctx.node.config().get("id"))
    except (NodeError, TypeError, ValueError):
        return None
    for r in reversed(rows_registry or []):
        if r.get("S/N") == sn:
            try:
                return int(r["Номер"])
            except (KeyError, ValueError):
                break
    return cfg_id if 1 <= cfg_id <= 254 else None


def check_and_fix(ctx, log, report_path=None):
    """Проверка → исправление расходящихся параметров → повторная проверка.
    Возвращает список изменений: (время, название, было, стало, ok/ошибка)."""
    lines = []

    def out(msg, kind="info"):
        log(msg, kind)
        lines.append(f"{time.strftime('%H:%M:%S')} {msg}")

    before = {name: (ok, detail) for name, ok, detail in check(ctx)}
    bad = [name for name, (ok, _) in before.items() if ok is False]
    sn = before.get("S/N", (None, "?"))[1]
    out(f"Проверка {ctx.ip}, S/N {sn}: не по инструкции {len(bad)}", "event")
    if not bad:
        out("   всё по инструкции, исправлять нечего", "ok")
    changes, done_fns = [], set()
    for name, fn in FIXERS:
        if name not in bad or ctx.stop():
            continue
        if fn in done_fns:                    # калибровка / DHCP+Cache — одним этапом на несколько строк
            continue
        out(f"✎ {name}: было «{before[name][1]}» — исправляю…", "warn")
        try:
            fn(ctx)
            done_fns.add(fn)
            err = ""
            if fn is STEP_FUNCS["calib"] and "мощность антенн" not in bad and "TX1/TX2 (RF Measurement)" not in bad:
                bad.append("мощность антенн")     # мощность считается от калибровки — пересчитать
                out("   после калибровки пересчитаю и мощность антенн", "info")
        except (StepError, NodeError, OSError) as e:
            err = str(e)
            out(f"   не удалось: {err}", "error")
        changes.append([time.strftime("%H:%M:%S"), name, before[name][1], None, err])
    for name in bad:
        if name not in FIXABLE:
            out(f"⚠ {name}: {before[name][1]} — автоматически не исправляется", "warn")
    after = {name: (ok, detail) for name, ok, detail in check(ctx, relink=True)} if changes else before
    for c in changes:
        ok, detail = after.get(c[1], (None, "?"))
        c[3] = detail
        if not c[4] and ok is False:
            c[4] = "после исправления всё ещё не совпадает"
        out(f"   {c[0]}  {c[1]}: «{c[2]}» → «{detail}»" + (f"  ✘ {c[4]}" if c[4] else "  ✔"),
            "ok" if not c[4] else "error")
    left = [n for n, (ok, _) in after.items() if ok is False]
    out("Итого: всё по инструкции" if not left else f"Итого: осталось не по инструкции: {', '.join(left)}",
        "ok" if not left else "warn")
    if report_path:
        with open(report_path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    return changes, left


def fix_report_path(logs_dir, number, sn):
    os.makedirs(logs_dir, exist_ok=True)
    return os.path.join(logs_dir, f"{time.strftime('%Y-%m-%d_%H-%M-%S')}_fix_node{number}_{(sn or 'x')[:8]}.txt")


__all__ = ["check_and_fix", "mismatches", "number_for", "fix_report_path", "Context"]
