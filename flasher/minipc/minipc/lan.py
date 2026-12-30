"""Первичная и повторная установка Orange Pi O1 на изолированном Ethernet."""

import ctypes
import hashlib
import io
import ipaddress
import re
import socket
import struct
import subprocess
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from typing import Callable

import paramiko

from . import board, core, deferred, delta, exitrd, identity, packed, prepared
from .board import BOARD
from .image import Plan, prepare, require, sha
from .options import Options

KIT_HASH = "UNCONFIGURED-IMAGE-DIGEST"
PROGRESS_BYTES = 4 << 20
BOOT = (
    'set -e; umask 077; test "$(findmnt -no FSTYPE -T /tmp)" = tmpfs; '
    'kit=$(mktemp -d /tmp/o1-media.XXXXXXXX); cd "$kit"; tar -xf -; '
    'set -o pipefail; bash check.sh | tee result; '
    'work=$(sed -n "s/^RAM READY: //p" result); test -n "$work"; bash boot.sh "$work"'
)


def bundle(kit: Path, public: bytes, plan: Plan, *, golden: bool = False,
           differential: bool = False, oem_trial: bool = False) -> bytes:
    """В RAM передаётся только открытый ключ. Сценарии проверяются до запуска."""
    names = "init status service check.sh check-ssh.sh SHA256SUMS fast".split()
    files = {"boot.sh": (kit / "o1-boot-test.sh").read_bytes(),
             "reference": (kit / "o1-ext/verified").read_bytes()}
    files.update({name: (kit / "o1-test" / name).read_bytes() for name in names})
    require(sha(b"".join(hashlib.sha256(v).digest() for v in files.values())) == KIT_HASH,
            "Комплект O1 изменён или несовместим.")
    files["boot.sh"] = files["boot.sh"].replace(b"work=/tmp/o1-ram-check.iCPsHqHw", b'work="$1"')
    if golden:
        board.golden_scripts(files)
    if packed.available():
        packed.extend(files, fast=bool(plan.compressed))
    if golden or plan.compressed:
        exitrd.extend(files)
    if oem_trial:
        require(not golden and not differential and plan.digest == deferred.EMPTY
                and not plan.parts and packed.available(), "Неверный профиль OEM.")
        exitrd.extend(files)
        deferred.extend_full(files)
    if differential:
        require(golden and packed.available(), "Сверка доступна только в Golden с Zstd.")
        delta.extend(files)
        if plan.digest == deferred.EMPTY:
            require(not plan.parts, "Некорректный шаблон карты.")
            deferred.extend(files)
    for line in files["SHA256SUMS"].decode().splitlines():
        expected, name = line.split()
        files[name] = (kit / "o1-ram" / name).read_bytes()
        require(sha(files[name]) == expected, f"Ошибка проверки {name}.")
    require(bool(re.fullmatch(rb"ssh-ed25519 [A-Za-z0-9+/=]+", public)), "Неверный ключ SSH.")
    files["client.pub"] = public + b"\n"
    files.update(plan.metadata())
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as archive:
        for name, data in files.items():
            if not name.endswith(".deb"):
                data = data.replace(b"\r\n", b"\n")
                require(b"PRIVATE KEY" not in data, "Закрытый ключ в комплекте.")
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = len(data), 0o600
            archive.addfile(entry, io.BytesIO(data))
    return buf.getvalue()


def adapter() -> tuple[str, int]:
    script = r"""
    Get-NetAdapter -Physical | Where-Object { $_.InterfaceType -eq 6 -and $_.Status -eq 'Up' } |
        ForEach-Object {
            Get-NetIPAddress -InterfaceIndex $_.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
                Where-Object { $_.IPAddress -like '192.0.2.*' -and $_.PrefixLength -eq 24 -and $_.AddressState -eq 'Preferred' } |
                ForEach-Object { "$($_.IPAddress) $($_.InterfaceIndex)" }
        }
    """
    result = subprocess.run(["powershell.exe", "-NoProfile", "-Command", script],
                            capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
    rows = result.stdout.decode("ascii").splitlines()
    require(len(rows) == 1, "Нужен один активный проводной адаптер 192.0.2.x/24.")
    source, index = rows[0].split()
    require(source != BOARD and ipaddress.IPv4Address(source) in ipaddress.IPv4Network("192.0.2.0/24"),
            "Проверьте IP проводной карты.")
    return source, int(index)


def options(packet: bytes) -> dict[int, bytes]:
    values = {}
    pos = 240
    while pos < len(packet):
        tag = packet[pos]
        pos += 1
        if tag == 255:
            break
        if tag == 0:
            continue
        if pos >= len(packet):
            return {}
        n = packet[pos]
        pos += 1
        if pos + n > len(packet):
            return {}
        values[tag] = packet[pos:pos+n]
        pos += n
    return values


def _identify(source: str, keys: Path) -> str | None:
    try:
        return board.identify(source, keys)
    except (EOFError, ConnectionError, TimeoutError, paramiko.SSHException):
        # Ранний старт sshd: TCP уже доступен, но обмен ключами ещё обрывается.
        # Неизвестный ключ отвергается отдельно через FlashError.
        return None


def lease(source: str, index: int, check: Callable[[], None], keys: Path, *,
          deadline: float | None = None, notify: Callable[[str], None] | None = None) -> str:
    end = deadline if deadline is not None else time.monotonic() + 180
    status = notify or (lambda _: None)
    check()
    status("Ожидание мини-ПК · DHCP / SSH")
    system = _identify(source, keys)
    if system:
        return system
    ip, addr = map(socket.inet_aton, (source, BOARD))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        # Windows: IP_UNICAST_IF, IP_IFLIST, IP_ADD_IFLIST.
        sock.setsockopt(0, 31, struct.pack("!I", index))
        sock.setsockopt(0, 28, 1)
        sock.setsockopt(0, 29, index)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("", 67))
        sock.settimeout(1)
        client = None
        while time.monotonic() < end:
            check()
            status("Ожидание ответа DHCP" if client else "Ожидание мини-ПК · DHCP / SSH")
            try:
                d, peer = sock.recvfrom(4096)
            except socket.timeout:
                system = _identify(source, keys)
                if system:
                    return system
                continue
            if (peer[1] != 68 or d[:3] != b"\x01\x01\x06" or d[24:28] != bytes(4)
                    or d[236:240] != b"\x63\x82\x53\x63" or client not in (None, d[28:34])):
                continue
            opt = options(d)
            if opt.get(53) == b"\x01":
                client = d[28:34]
                kind = 2
            elif (client and opt.get(53) == b"\x03" and opt.get(54) == ip
                  and opt.get(50, d[12:16]) == addr):
                kind = 5
            else:
                continue
            reply = (b"\x02" + d[1:12] + bytes(4) + addr + ip + bytes(4) + d[28:44]
                     + bytes(192) + d[236:240] + bytes([53, 1, kind, 54, 4]) + ip
                     + bytes([51, 4]) + struct.pack("!I", 3600) + bytes([1, 4, 255, 255, 255, 0, 255]))
            sock.sendto(reply.ljust(300, b"\0"), ("192.0.2.255", 68))
            if kind == 5:
                break
        else:
            raise core.FlashError("Мини-ПК не найден. Проверьте питание, кабель и доступ UDP 67 в брандмауэре.",
                                  count=False)
    ssh_end = deadline if deadline is not None else time.monotonic() + 60
    while time.monotonic() < ssh_end:
        check()
        status("Адрес выдан · ожидание SSH")
        system = _identify(source, keys)
        if system:
            return system
        time.sleep(1)
    raise core.FlashError("Плата получила адрес, но SSH недоступен.", count=False)


def discover(engine: core.Engine, keys: Path) -> tuple[str, int, str]:
    following = bool(engine.previous_cid)
    deadline = float("inf") if following else time.monotonic() + core.FIRST_DEVICE_TIMEOUT
    last = ""

    def notify(stage: str) -> None:
        nonlocal last
        if following:
            engine.set_status(f"Следующий мини-ПК · {stage}", "wait")
        else:
            left = max(0, int(deadline - time.monotonic() + 0.999))
            engine.set_status(f"{stage} · осталось {left // 60:02d}:{left % 60:02d}", "wait")
        if stage != last:
            engine.log(stage, "info")
            last = stage

    while time.monotonic() < deadline:
        engine.check_abort()
        notify("Ожидание Ethernet · подключите кабель")
        try:
            source, index = adapter()
        except (core.FlashError, subprocess.TimeoutExpired):
            engine.sleep(1)
            continue
        engine.lan_source = source
        try:
            system = lease(source, index, engine.check_abort, keys, deadline=deadline, notify=notify)
        except OSError as exc:
            if exc.errno in (10048, 10013):
                raise core.FlashError("UDP 67 занят или закрыт. Проверьте другие DHCP-серверы и брандмауэр.",
                                      count=False) from exc
            if exc.errno not in (10049, 10050, 10051, 10054, 10065):
                raise
            engine.sleep(1)
            continue
        engine.check_abort()
        engine.ip_online = True
        engine.set_status("Плата найдена · проверка eMMC", "busy")
        return source, index, system
    raise core.FlashError("Не найден проводной адаптер 192.0.2.x/24. Проверьте кабель и IP.", count=False)


def connect(engine: core.Engine, client: paramiko.SSHClient, source: str, port: int,
            user: str, password: str | None = None, key: paramiko.PKey | None = None) -> None:
    end = time.monotonic() + 150
    while time.monotonic() < end:
        engine.check_abort()
        try:
            sock = socket.create_connection((BOARD, port), 3, (source, 0))
        except OSError:
            engine.sleep(1)
            continue
        client.connect(BOARD, port=port, sock=sock, username=user, password=password, pkey=key,
                       allow_agent=False, look_for_keys=False, timeout=10, auth_timeout=15, banner_timeout=20)
        return
    raise core.FlashError(f"Нет связи с O1 на порту {port}.")


def execute(client: paramiko.SSHClient, cmd: str, data: bytes = b"") -> bytes:
    stdin, stdout, _ = client.exec_command(cmd, timeout=150)
    if data:
        board.send_payload(stdin.channel, data)
    stdin.channel.shutdown_write()
    reply = stdout.read()
    require(stdout.channel.recv_exit_status() == 0, "Плата отклонила команду. Проверьте режим O1.")
    return reply.strip()


def validate(status: bytes, cid: str, plan: Plan, reference: bytes, *, golden: bool = False) -> None:
    lines = status.splitlines()
    root = b"tmpfs / tmpfs rw," if golden else b"rootfs / rootfs "
    require(lines[:3] == [b"O1_SERVICE", cid.encode(), plan.metadata()["plan"].strip()]
            and any(line.startswith(root) for line in lines[3:])
            and (not golden or (exitrd.READY in lines and b"/oldroot" not in status))
            and b"mmcblk" not in status and b"REFERENCE " + reference.strip() in lines
            and b"SPARSE " + sha(plan.index).encode() in lines
            and b"CHUNKS " + sha(plan.index).encode() in lines, "CID, режим RAM или план записи не совпали.")


def transfer(client: paramiko.SSHClient, cid: str, plan: Plan, engine: core.Engine) -> None:
    with packed.WriteProgress(engine, plan, "передано") as progress:
        reply = _send_stream(client, cid, plan, engine, progress)
    finish(client, plan, engine, reply)


def _send_stream(client, cid, plan, engine, progress):
    rows = [row.split() for row in plan.index.splitlines()]
    stdin, stdout, _ = client.exec_command(f"sparse new-{cid} {plan.digest}", timeout=120)
    sent = 0
    digest = hashlib.sha256()
    for i, (path, (_, length, expected)) in enumerate(zip(plan.parts, rows, strict=True)):
        data = path.read_bytes()
        require(len(data) == int(length) and sha(data).encode() == expected, "Часть IMG повреждена.")
        digest.update(data)
        with memoryview(data) as view:
            for offset in range(0, len(view), PROGRESS_BYTES):
                end = min(offset + PROGRESS_BYTES, len(view))
                board.send_payload(stdin.channel, view[offset:end])
                sent += end - offset
                progress.update(sent, i + int(end == len(view)))
    stdin.channel.shutdown_write()
    engine.set_status("Проверка записи eMMC", "busy")
    stdout.channel.settimeout(60)
    reply = stdout.read().splitlines()
    require(sent == plan.size and digest.hexdigest() == plan.digest
            and stdout.channel.recv_exit_status() == 0, "Передача IMG не завершена.")
    return reply


def finish(client: paramiko.SSHClient, plan: Plan, engine: core.Engine, reply: list[bytes]) -> None:
    """Записать MBR только после подтверждения всех участков в порядке плана."""
    rows = [row.split() for row in plan.index.splitlines()]
    expected_rows = [b"EXTENT " + start + b" " + count for start, count, _ in rows]
    require(b"LAST_DATA_WRITTEN" in reply
            and reply[-1:] == [b"ALL CHUNKS VERIFIED"]
            and [r for r in reply if r.startswith(b"EXTENT ")] == expected_rows,
            "Запись не подтверждена полностью. Не отключайте питание.")
    engine.set_status("Проверка MBR · не отключайте питание", "busy")
    engine.log(f"Проверено частей: {len(rows)}/{len(rows)} · запись MBR", "info")
    require(execute(client, "commit", plan.sector) == b"MBR_OK", "MBR не подтверждена.")
    engine.set_progress(100)
    engine.log("Запись eMMC · 100% · MBR подтверждена", "info")


def flash(engine: core.Engine, config: Options, work: Path) -> identity.Identity:
    with ThreadPoolExecutor(max_workers=1) as pool:
        return _flash(engine, config, work, pool)


def session_key() -> paramiko.Ed25519Key:
    """Generate an independent RAM client identity, never written to the portable folder."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    private = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption())
    return paramiko.Ed25519Key.from_private_key(io.StringIO(private.decode("ascii")))


def check_hosts(keys: Path):
    hosts = b"".join((keys / f"{name}.known_hosts").read_bytes() for name in (board.OEM, board.GOLDEN))
    require(sha(hosts) == "UNCONFIGURED-IMAGE-DIGEST",
            "Не совпали ключи плат Golden/OEM.")


def _flash(engine: core.Engine, config: Options, work: Path, pool: ThreadPoolExecutor) -> identity.Identity:
    kit, keys = Path(config.kit), Path(config.keys)
    require(core.HOST == BOARD and core.SSH_PORT == 22, "Комплект O1 рассчитан на 192.0.2.10:22.")
    engine.set_step(core.S_CONNECT, "active")
    portable = Path(config.image).suffix.lower() == ".o1"
    if portable:
        check_hosts(keys)
    key = session_key() if portable else paramiko.Ed25519Key.from_private_key_file(str(keys / "o1-media.key"))
    public = b"ssh-ed25519 " + key.get_base64().encode()
    if not portable:
        require((keys / "o1-media.key.pub").read_bytes().split()[:2] == public.split(), "Пара SSH не совпадает.")
    for name in (board.OEM, board.GOLDEN):
        require(BOARD in paramiko.HostKeys(str(keys / f"{name}.known_hosts")), "Нет доверенного ключа O1.")
    engine.section("Поиск O1 по SSH и DHCP · питание включено, без SD-карты")
    source, index, system = discover(engine, keys)
    golden = system == board.GOLDEN
    require(golden or system == board.OEM, "Система мини-ПК не определена.")
    with paramiko.SSHClient() as target:
        target.load_host_keys(str(keys / f"{system}.known_hosts"))
        connect(engine, target, source, 22, core.USER if golden else "root",
                config.password if golden else config.oem)
        target.get_transport().set_keepalive(15)
        before = board.inspect(engine, target, system)
        cid = before[1].lower()
        if engine.previous_cid and (cid == engine.previous_cid or golden):
            engine.log(f"Внимание! Плата {before[0] or before[1]} уже прошита. Запись пропущена.", "warn")
            raise core.PreviousBoard()
        name = "Уже прошит · Golden" if golden else "Заводская система OEM"
        engine.log(f"{name} · {before[0] or before[1]}", "select")
        if golden:
            engine.set_status("Подтвердите повторную прошивку", "wait")
            if not engine.confirm_reflash or not engine.confirm_reflash(before, config.image):
                engine.reset_steps()
                engine.log("Прошивка отменена. Данные на eMMC не изменены.", "info")
                raise core.Aborted()
        engine.check_abort()
        if engine.previous_cid:
            engine.dev_start = time.time()
        engine.set_step(core.S_CONNECT, "done")
        engine.set_step(core.S_SRC, "active")
        engine.set_src_check("checking", "Подготовка IMG")
        engine.set_status("Подготовка частей IMG", "busy")
        started = time.monotonic()
        image_path, cache = Path(config.image), Path(config.work)
        plan = prepared.inspect(image_path, cache)
        verification = None
        if plan is None:
            plan = prepare(Path(config.image), work, kit, engine.check_abort)
        else:
            verification = pool.submit(prepared.load, image_path, cache, engine.check_abort)
            engine.log("Проверка SHA-256 комплекта параллельно с переходом в RAM", "info")
        use_exitrd = golden or bool(plan.compressed)
        payload = bundle(kit, public, plan, golden=golden)
        engine.log(f"Подготовлено {len(plan.parts)} частей · {plan.size / (1 << 30):.2f} ГиБ · "
                   f"{time.monotonic() - started:.1f} с", "timer")
        if verification is None:
            engine.set_src_check("sd", f"IMG · {len(plan.parts)} частей")
        require(adapter() == (source, index) and board.inspect(engine, target, system) == before,
                "Сменилась плата или проводной адаптер. Запись отменена.")
        engine.check_abort()
        engine.section("Запуск автономной системы в RAM")
        engine._ip_poll_paused = True
        engine.set_status("Переход в RAM", "busy")
        pin = work / "ram.known_hosts"
        if use_exitrd:
            if verification and verification.done():
                require(verification.result() == plan, "Комплект IMG изменился.")
            exitrd.launch(target, config.password, payload, cid, pin, oem=not golden, large=bool(plan.compressed))
        else:
            output = execute(target, BOOT, payload)
            pins = re.findall(rb"^RAM HOST: (\[192\.0\.2\.205\]:2222 ssh-ed25519 [A-Za-z0-9+/=]+)$", output, re.M)
            require(len(pins) == 1 and b"REQUESTING SYSTEMD KEXEC" in output
                    and re.findall(rb"^NEW EMMC: ([0-9a-f]{32})$", output, re.M) == [cid.encode()],
                    "Не удалось подтвердить переход в RAM.")
            pin.write_bytes(pins[0] + b"\n")
    with paramiko.SSHClient() as ram:
        ram.load_host_keys(str(pin))
        connect(engine, ram, source, 2222, "ramtest", key=key)
        engine.ip_online = True
        reference = (kit / "o1-ext/verified").read_bytes()
        status = execute(ram, "status")
        validate(status, cid, plan, reference, golden=use_exitrd)
        if use_exitrd:
            engine.log("8 ядер активны · eMMC отключена от файловой системы", "info")
        capability = packed.FAST_CAPABILITY if plan.compressed else packed.CAPABILITY
        require(not plan.compressed or capability in status.splitlines(),
                "Нет поддержки восьми потоков Zstd. Запись отменена.")
        require(execute(ram, "benchmark") == b"DIRECT READ OK 256 MiB", "Ошибка чтения eMMC.")
        require(adapter() == (source, index), "Сменился сетевой адаптер.")
        validate(execute(ram, "status"), cid, plan, reference, golden=use_exitrd)
        with ExitStack() as stack:
            clients = []
            if capability in status.splitlines() and packed.available():
                for _ in range(packed.FAST_LANES if plan.compressed else packed.LANES):
                    peer = stack.enter_context(paramiko.SSHClient())
                    peer.load_host_keys(str(pin))
                    connect(engine, peer, source, 2222, "ramtest", key=key)
                    validate(execute(peer, "status"), cid, plan, reference, golden=use_exitrd)
                    clients.append(peer)
                packed.rehearse(ram, clients, plan, engine)
                if verification is not None:
                    require(verification.result() == plan and prepared.inspect(image_path, cache) == plan,
                            "Комплект IMG изменился. Запись отменена.")
                    engine.set_src_check("sd", f"IMG · {len(plan.parts)} частей")
                    engine.log("Комплект IMG и все SHA-256 проверены", "info")
                require(adapter() == (source, index), "Сменился сетевой адаптер.")
                validate(execute(ram, "status"), cid, plan, reference, golden=use_exitrd)
            require(not plan.compressed or len(clients) == packed.FAST_LANES, "Не все каналы Zstd готовы.")
            engine.log(f"LAN · Zstd 3 · потоков: {len(clients)}" if clients else "LAN · 1 поток без сжатия", "info")
            engine.set_step(core.S_SRC, "done")
            engine.set_step(core.S_WRITE, "active")
            engine.set_status("Идёт запись eMMC. Не отключайте питание!", "busy")
            engine.critical = True
            engine.check_abort()
            started = time.monotonic()
            if clients:
                reply = packed.write(ram, clients, cid, plan, engine)
                finish(ram, plan, engine, reply.splitlines())
            else:
                transfer(ram, cid, plan, engine)
        engine.write_secs = time.monotonic() - started
        engine.critical = False
        rate = plan.size / (1 << 20) / max(engine.write_secs, 0.001)
        engine.log(f"Запись LAN с проверкой eMMC · {engine.write_secs:.1f} с · {rate:.2f} МиБ/с", "timer")
        engine.set_step(core.S_WRITE, "done")
    engine.set_step(core.S_OFF, "active")
    engine.beep_next()
    engine.section("Запись проверена. Отключите питание O1")
    engine.set_status("Отключите питание O1", "wait")
    while True:
        engine.check_abort()
        try:
            with socket.create_connection((BOARD, 2222), 2, (source, 0)) as sock:
                if not core.ssh_greeting(sock, 2):
                    break
            engine.sleep(1)
        except OSError:
            break
    engine.flush_arp()
    engine.ip_online = False
    engine._ip_poll_paused = False
    engine.set_step(core.S_OFF, "done")
    after = engine.verify_boot()
    try:
        require(after[1] == before[1], "После загрузки не подтверждён CID eMMC.")
        result = identity.confirmed(before, after)
        engine.previous_cid = cid
        engine.flash_reference = ""
        try:
            from . import fingerprints
            ref = fingerprints.for_plan(image_path, plan)
            ref.rows()
            fingerprints.save(ref)
            engine.flash_reference = ref.key
        except Exception as exc:
            engine.log(f"Без привязки эталона: {exc}. Нажмите «Подготовить IMG».", "warn")
        return result
    except (ValueError, core.FlashError) as exc:
        engine.set_step(core.S_BOOT, "error")
        raise core.FlashError(str(exc), retry=False) from exc


def install(engine: core.Engine, config: Options) -> identity.Identity:
    try:
        require(not config.missing(), "Проверьте настройки LAN.")
        for value in (config.image, config.kit, config.keys, config.work):
            require(ctypes.windll.kernel32.GetDriveTypeW(Path(value).anchor) in (2, 3),
                    "Образ, инструменты и ключи должны находиться на локальном диске.")
        require(Path(config.work).is_dir(), "Проверьте рабочую папку.")
        with tempfile.TemporaryDirectory(prefix="o1-", dir=config.work) as work:
            return flash(engine, config, Path(work))
    except (core.Aborted, core.FlashError, core.PreviousBoard):
        raise
    except paramiko.AuthenticationException as exc:
        raise core.FlashError("SSH: проверьте пароль мини-ПК, пароль OEM и ключи станции.") from exc
    except FileNotFoundError as exc:
        name = Path(exc.filename).name if exc.filename else "файл комплекта O1"
        raise core.FlashError(f"Файл не найден: {name}. Проверьте пути в настройках.") from exc
    except Exception as exc:
        hint = "Не выключайте питание!" if engine.critical else "Проверьте комплект O1, пути и ключи SSH."
        raise core.FlashError(f"LAN: {type(exc).__name__}. {hint}") from exc
