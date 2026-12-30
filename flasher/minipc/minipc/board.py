"""Определение системы O1 без перебора паролей и проверка загрузки с eMMC."""

import re
import shlex
import socket
from pathlib import Path

import paramiko

from . import core, identity
from .image import require

BOARD = "192.0.2.10"
OEM = "orangepi-emmc"
GOLDEN = "orangepi-sd"
GOLDEN_ROOT = "/dev/mmcblk0p2 ext4 19833744-32ef-40f6-8218-771d22ee2a6b"
GOLDEN_BOOT = "/dev/mmcblk0p1 vfat 415A-E748"


def identify(source: str, keys: Path) -> str | None:
    """Опознать ключ до авторизации. Неизвестный ключ не принимаем."""
    try:
        sock = socket.create_connection((BOARD, 22), 1, (source, 0))
    except OSError:
        return None
    with sock, paramiko.Transport(sock) as transport:
        transport.start_client(timeout=8)
        key = transport.get_remote_server_key()
    matches = [name for name in (OEM, GOLDEN)
               if paramiko.HostKeys(str(keys / f"{name}.known_hosts")).check(BOARD, key)]
    require(len(matches) == 1, "Неизвестный или неоднозначный ключ SSH. Проверьте плату и ключи.")
    return matches[0]


def inspect(engine: core.Engine, client: paramiko.SSHClient, system: str) -> identity.Identity:
    """Один и тот же Golden может работать с SD или eMMC. Проверяем фактический носитель."""
    _, out, _ = client.exec_command(
        'set -e; test "$(cat /sys/block/mmcblk0/device/type)" = MMC; '
        'test "$(cat /sys/block/mmcblk0/removable)" = 0; test ! -e /dev/mmcblk1; '
        'findmnt -rn -o SOURCE,FSTYPE,UUID /; findmnt -rn -o SOURCE,FSTYPE,UUID -T /boot',
        timeout=10,
    )
    rows = out.read().decode("ascii", "replace").splitlines()
    require(out.channel.recv_exit_status() == 0 and len(rows) == 2,
            "Не подтверждена встроенная eMMC. Извлеките SD-карту и перезапустите плату.")
    if system == GOLDEN:
        require(rows == [GOLDEN_ROOT, GOLDEN_BOOT], "Не подтверждена загрузка Golden с eMMC. Проверьте SD и разметку.")
    else:
        require(system == OEM and rows[0].startswith("/dev/mmcblk0p1 ext4 "), "Не подтверждена заводская система.")
    device = engine.read_identity(client)
    require(bool(re.fullmatch("[0-9A-Fa-f]{32}", device[1])) and len(set(device[1])) > 1,
            "Нет CID встроенной eMMC.")
    return device


def golden_scripts(files: dict[str, bytes]) -> None:
    """Для проверенного комплекта O1 заменить только проверки заводской разметки."""
    root = b'test "$(findmnt -no SOURCE /)" = /dev/mmcblk0p1'
    checks = (
        f'test "$(findmnt -rn -o SOURCE,FSTYPE,UUID /)" = "{GOLDEN_ROOT}"\n'
        f'test "$(findmnt -rn -o SOURCE,FSTYPE,UUID -T /boot)" = "{GOLDEN_BOOT}"\n'
        'test "$(cat /sys/block/mmcblk0/mmcblk0p1/start)" = 2048\n'
        'test "$(cat /sys/block/mmcblk0/mmcblk0p1/size)" = 2088960\n'
        'test "$(cat /sys/block/mmcblk0/mmcblk0p2/start)" = 2091008\n'
        'test "$(cat /sys/block/mmcblk0/mmcblk0p2/size)" = 120133632\n'
        'test ! -e /dev/mmcblk1'
    ).encode()
    for name in ("check.sh", "boot.sh"):
        require(files[name].count(root) == 1, "Несовместимый сценарий O1.")
        files[name] = files[name].replace(root, checks)
    script = files["check.sh"]
    start = script.index(b'    test "$(cat /sys/block/mmcblk0/mmcblk0p1/start)" = 8192')
    end = script.index(b'    test "$(cat /sys/class/net/eth1/carrier)"', start)
    files["check.sh"] = (script[:start] + b'    test -f "$kit/reference"\n' + script[end:]).replace(
        b"mktemp -d /tmp/o1-ram-check.", b'mktemp -d "${kit%/*}"/o1-ram-check.'
    ).replace(b"OEM PREFLIGHT", b"GOLDEN PREFLIGHT")


def send_payload(channel: paramiko.Channel, data: bytes | memoryview) -> None:
    """Передать буфер без копирования остатка после каждого пакета SSH."""
    remaining = memoryview(data)
    while remaining:
        count = channel.send(remaining)
        if count <= 0:
            raise ConnectionError("Канал SSH закрыт во время передачи.")
        remaining = remaining[count:]


def boot_golden(client: paramiko.SSHClient, command: str, payload: bytes, password: str) -> bytes:
    """Дождаться готовности sudo, чтобы пароль не смешался с архивом при NOPASSWD."""
    select_tmp = (
        'set -e; base=; for dir in /tmp /run; do '
        'test "$(findmnt -no FSTYPE -T "$dir")" = tmpfs || continue; '
        'case ",$(findmnt -no OPTIONS -T "$dir")," in *,noexec,*) continue;; esac; '
        'base=$dir; break; done; test -n "$base"; '
    )
    command = select_tmp + command.replace("/tmp", '"$base"')
    cmd = "sudo -k -S -p 'O1-PASSWORD:' bash -c " + shlex.quote("echo O1-READY; " + command)
    with client.get_transport().open_session(timeout=15) as chan:
        chan.settimeout(150)
        chan.set_combine_stderr(True)
        chan.exec_command(cmd)
        buf = b""
        sent = False
        while b"O1-READY\n" not in buf:
            data = chan.recv(4096)
            require(bool(data) and len(buf) < 65536, "Не удалось получить права sudo на мини-ПК.")
            buf += data
            if b"O1-PASSWORD:" in buf:
                require(not sent, "sudo не принял пароль мини-ПК.")
                chan.sendall(password.encode() + b"\n")
                sent = True
                buf = b""
        send_payload(chan, payload)
        chan.shutdown_write()
        output = chan.makefile("rb").read()
        require(chan.recv_exit_status() == 0, "Golden: плата не прошла проверку перед переходом в RAM.")
        return output
