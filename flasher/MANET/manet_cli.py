"""MANET Flasher — консольный режим (без интерфейса).

  python manet_cli.py check [--ip <IP модуля>] [--node 41]      — только чтение: что на модуле и что не так
  python manet_cli.py fix   [--ip …] [--node N]                — проверка + исправление только расходящегося
  python manet_cli.py find                                       — поиск модулей (UDP) + проверка известных адресов
  python manet_cli.py dump  [--ip ...] [--out папка]            — сохранить /config, /deviceinfo, /status… в JSON
  python manet_cli.py run   --node 41 [--ip <IP модуля>] [--license f.dat ...] [--msconf f.msconf]
                            [--steps rf,calib] [--from network] [--yes]   — прошивка по инструкции

Настройки — те же, что у окна (папка данных); параметры прошивки — только из профиля сайта (последняя копия).
"""

import argparse
import os
import sys
import time

from manet.api import Node, NodeError, discover
from manet.steps import STEP_ORDER, STEP_TITLES, Context, StepError, check, node_ip, run


HERE = os.path.dirname(os.path.abspath(__file__))

COLORS = {"ok": "\033[32m", "warn": "\033[33m", "error": "\033[31m", "event": "\033[36m", "info": ""}


def log(msg, kind="info"):
    print(f"{time.strftime('%H:%M:%S')} {COLORS.get(kind, '')}{msg}\033[0m", flush=True)


def load_target():
    """Настройки окна + профиль с сайта (скачать; нет связи — последняя копия)."""
    from manet.line import load_settings, sync_profile
    t, gui = load_settings()
    sync_profile(t, gui, log)
    return t


def cmd_check(a, t):
    ctx = Context(t, a.node, a.ip or t.factory_ip, log)
    log(f"Проверка {ctx.ip} (только чтение)", "event")
    rows = check(ctx)
    w = max(len(r[0]) for r in rows)
    for name, ok, detail in rows:
        mark, kind = ("✔", "ok") if ok else (("✘", "error") if ok is False else ("·", "info"))
        log(f"  {mark} {name.ljust(w)}  {detail}", kind)
    bad = sum(1 for r in rows if r[1] is False)
    log(f"Итого: {'всё по инструкции' if not bad else f'не совпадает: {bad}'}", "ok" if not bad else "warn")
    return 0 if not bad else 2


def cmd_fix(a, t):
    """Проверка на несоответствие и исправление только расходящихся параметров."""
    from manet.fix import check_and_fix, fix_report_path, number_for
    from manet.line import data_dir, read_registry
    ctx = Context(t, None, a.ip or t.factory_ip, log)
    ctx.number = a.node or number_for(ctx, read_registry())
    sn = ctx.node.device_info().get("deviceSn", "")
    rep = fix_report_path(os.path.join(data_dir(), "logs"), ctx.number, sn)
    _, left = check_and_fix(ctx, log, rep)
    log(f"Отчёт: {rep}")
    return 0 if not left else 2


def cmd_find(a, t):
    log("UDP-поиск (порт 7000)…", "event")
    ips = discover(2.5)
    log(f"  ответили: {', '.join(ips) or 'никто (ответы может резать брандмауэр Windows)'}")
    cand = [ip for ip in [t.factory_ip] if ip] + ([node_ip(t, a.node)] if a.node else [])
    for ip in dict.fromkeys(cand + ips):
        n = Node(ip)
        if n.alive(2):
            c = n.config()
            log(f"  {ip}: {c.get('name')} / ID {c.get('id')} / ПО {n.version()}", "ok")
        else:
            log(f"  {ip}: нет ответа", "warn")
    return 0


def cmd_dump(a, t):
    n = Node(a.ip or t.factory_ip)
    out = a.out or os.path.join(HERE, "dumps", time.strftime("%Y%m%d_%H%M%S") + "_" + n.ip)
    os.makedirs(out, exist_ok=True)
    for p in ("config", "configadvanced", "deviceinfo", "status", "statusadvanced", "statuscompound", "netinfo"):
        try:
            with open(os.path.join(out, p + ".json"), "w", encoding="utf-8") as f:
                f.write(n.get(p, 10))
            log(f"  {p}", "ok")
        except NodeError as e:
            log(f"  {p}: {e}", "warn")
    log(f"Сохранено: {out}")
    return 0


def cmd_run(a, t):
    if a.license:
        t.license_files = a.license
    if a.msconf:
        t.msconf = a.msconf
    if a.force_license:
        t.license_force = True
    steps = [s.strip() for s in a.steps.split(",")] if a.steps else list(STEP_ORDER)
    for s in steps:
        if s not in STEP_ORDER:
            log(f"неизвестный этап {s}; есть: {', '.join(STEP_ORDER)}", "error")
            return 1
    if a.start:
        steps = steps[steps.index(a.start):]
    ip = a.ip or (node_ip(t, a.node) if steps[0] not in ("info", "license", "rf", "calib", "network") else t.factory_ip)
    log(f"Модуль {ip} → node{a.node}, IP {node_ip(t, a.node)}", "event")
    for s in steps:
        log(f"  {s:9} {STEP_TITLES[s]}")
    if node_ip(t, a.node).rsplit(".", 1)[1] in ("99", "97", "98"):
        log("ВНИМАНИЕ: такой адрес может совпасть с адресом этого компьютера", "warn")
    if not a.yes and input("Начать? [y/N] ").strip().lower() not in ("y", "д", "yes", "да"):
        return 1
    ctx = Context(t, a.node, ip, log)
    try:
        sec = run(ctx, steps)
    except (StepError, NodeError) as e:
        log(f"ОШИБКА: {e}", "error")
        log(f"Продолжить с этого места: --from <этап> --ip {ctx.ip}", "warn")
        return 1
    except KeyboardInterrupt:
        log("Прервано", "warn")
        return 1
    log(f"Модуль прошит и настроен за {sec:.0f} c. S/N {ctx.info.get('sn', '?')}", "ok")
    return 0


def main(argv=None):
    if os.name == "nt":
        os.system("")                     # включить ANSI-цвета в консоли Windows
        reconfigure = getattr(sys.stdout, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="MANET Flasher — консоль")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("check", "fix", "find", "dump", "run"):
        sp = sub.add_parser(name)
        sp.add_argument("--ip")
        sp.add_argument("--node", type=int, help="номер узла: имя node<N>, ID <N>, IP <префикс>.<N>")
        if name == "dump":
            sp.add_argument("--out")
        if name == "run":
            sp.add_argument("--license", nargs="+", help="файлы лицензии по порядку (новая, затем старее)")
            sp.add_argument("--force-license", action="store_true",
                            help="ставить лицензию, даже если модуль уже в установленной")
            sp.add_argument("--msconf")
            sp.add_argument("--steps", help="через запятую: " + ",".join(STEP_ORDER))
            sp.add_argument("--from", dest="start")
            sp.add_argument("--yes", action="store_true")
    a = p.parse_args(argv)
    if a.cmd == "run" and a.node is None:
        p.error("для run нужен --node")
    t = load_target()
    from manet.steps import NO_PROFILE, missing_profile
    miss = missing_profile(t)
    if miss and a.cmd in ("check", "fix", "run"):
        log(NO_PROFILE.format(", ".join(miss)), "error")
        return 4
    from manet.lic import LicenseError, check_manet, machine_code
    try:
        lic = check_manet()                       # без лицензии консольный режим тоже не работает
    except LicenseError as e:
        log(f"Лицензия: {e}. Код этого компьютера: {machine_code()} — ключ вводится в окне программы "
            f"(python manet_gui.py)", "error")
        return 3
    log(f"Лицензия: {lic.describe()}")
    return {"check": cmd_check, "fix": cmd_fix, "find": cmd_find, "dump": cmd_dump, "run": cmd_run}[a.cmd](a, t)


if __name__ == "__main__":
    sys.exit(main())
