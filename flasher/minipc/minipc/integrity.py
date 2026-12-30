"""Read-only comparison with the installed O1 Golden, independent of the flash worker."""

import json
import shlex
import time
from pathlib import Path

import paramiko

from . import board, core, fingerprints, lan, site
from .image import require

MBR = fingerprints.GOLDEN_MBR
PROMPT = b"O1-CHECK-PASSWORD:"

# No files are installed on the board. Only paths, never expected hashes, are sent.
READER = r"""
import hashlib, json, os, stat, sys

def digest(path, link):
    try:
        mode = os.lstat(path).st_mode
        if link and stat.S_ISLNK(mode):
            return hashlib.sha256(os.readlink(path).encode()).hexdigest()
        if not link and stat.S_ISREG(mode):
            h = hashlib.sha256()
            with open(path, 'rb') as f:
                for block in iter(lambda: f.read(1048576), b''):
                    h.update(block)
            return h.hexdigest()
    except OSError:
        pass
    return None

with open('/dev/mmcblk0', 'rb', buffering=0) as disk:
    print('MBR', hashlib.sha256(disk.read(512)).hexdigest(), flush=True)
for line in sys.stdin:
    print(json.dumps([digest(*pair) for pair in json.loads(line)]), flush=True)
"""


def reference():
    return fingerprints.golden().rows()


def compare(engine, rows, exchange, *, trial=False):
    errors = 0
    for pos in range(0, len(rows), 256):
        engine.check_abort()
        batch = rows[pos:pos + 256]
        result = exchange([r[:2] for r in batch])
        require(isinstance(result, list) and len(result) == len(batch), "Получен неполный ответ платы.")
        for (path, _, expected), actual in zip(batch, result):
            if expected != actual:
                errors += 1
                if errors <= 20:
                    reason = "отличается SHA-256" if actual else "нет файла, другой тип или ошибка чтения"
                    engine.log(f"{path}: {reason}", "warn" if trial else "error")
        if errors and trial:
            return False
        n = pos + len(batch)
        engine.set_progress(min(99, 100 * n // len(rows)))
        engine.set_status(f"SHA-256 · {n}/{len(rows)} · расхождений: {errors}", "busy")
        if n % 5120 == 0 or n == len(rows):
            engine.log(f"Сверено файлов: {n}/{len(rows)} · расхождений: {errors}", "info")
    require(not errors, f"Отличий от эталона: {errors}. Подробности в журнале.")
    return True


def match(engine, mbr, candidates, exchange):
    seen = {}

    def cached(paths):
        missing = [pair for pair in paths if tuple(pair) not in seen]
        if missing:
            result = exchange(missing)
            require(isinstance(result, list) and len(result) == len(missing), "Получен неполный ответ платы.")
            seen.update(zip(map(tuple, missing), result))
        return [seen[tuple(pair)] for pair in paths]

    for ref in candidates:
        engine.check_abort()
        if ref.mbr != mbr:
            engine.log(f"{ref.name}: другой MBR.", "info")
            continue
        rows = ref.rows()
        engine.log(f"Сверяю {ref.name} · {ref.key[:12]}", "info")
        if compare(engine, rows, cached, trial=True):
            engine.matched_image = ref.name
            return len(rows)
    raise core.FlashError("Нет совпадения MBR и файлов среди доступных эталонов. Проверьте каталог и журнал.")


def read_files(engine, channel, password, candidates):
    channel.settimeout(30)
    channel.set_combine_stderr(True)
    channel.exec_command("sudo -k -S -p O1-CHECK-PASSWORD: /usr/bin/python3 -I -B -S -c " + shlex.quote(READER))
    buffer = bytearray()
    sent = False

    def line():
        nonlocal sent
        end = time.monotonic() + 150
        while b"\n" not in buffer:
            engine.check_abort()
            require(time.monotonic() < end, "Истекло время ожидания данных проверки.")
            if not channel.recv_ready():
                require(not channel.exit_status_ready(), "Плата прервала проверку. Проверьте sudo и Python 3.")
                engine.sleep(0.05)
                continue
            data = channel.recv(32768)
            require(data and len(buffer) < 65536, "Некорректный ответ платы.")
            buffer.extend(data)
            if buffer.startswith(PROMPT):
                require(not sent, "Проверьте пароль мини-ПК для sudo.")
                channel.sendall(password.encode() + b"\n")
                sent = True
                del buffer[:len(PROMPT)]
        value, _, rest = buffer.partition(b"\n")
        buffer[:] = rest
        return bytes(value)

    header = line()
    require(header.startswith(b"MBR "), "Не удалось прочитать MBR. Проверьте пароль, sudo и Python 3.")
    mbr = header[4:].decode("ascii", "replace")
    require(fingerprints.HEX.fullmatch(mbr), "Некорректный ответ MBR.")

    def exchange(paths):
        channel.sendall(json.dumps(paths).encode() + b"\n")
        return json.loads(line())

    count = match(engine, mbr, candidates, exchange)
    channel.shutdown_write()
    end = time.monotonic() + 10
    while not channel.exit_status_ready():
        require(time.monotonic() < end, "Плата не подтвердила завершение проверки.")
        engine.sleep(0.1)
    require(channel.recv_exit_status() == 0, "Проверка прервана на плате.")
    return count


def verify(engine, options):
    keys = Path(options.keys)
    require(keys.is_absolute() and keys.is_dir(), "Проверьте путь к ключам O1.")
    lan.check_hosts(keys)
    source, index, system = lan.discover(engine, keys)
    require(system == board.GOLDEN, "Заводская плата OEM. Прошивка Golden не обнаружена.")
    engine.set_status("Проверяю загрузку Golden с eMMC", "busy")
    with paramiko.SSHClient() as client:
        client.load_host_keys(str(keys / f"{system}.known_hosts"))
        try:
            lan.connect(engine, client, source, 22, core.USER, options.password)
        except paramiko.AuthenticationException as exc:
            raise core.FlashError("Не удалось войти по SSH. Проверьте пароль мини-ПК.") from exc
        before = board.inspect(engine, client, system)
        engine.log(f"Golden · S/N: {before[0] or 'не определён'} · CID: {before[1]}", "select")
        engine.set_boot_check("emmc", "Golden · eMMC")
        with client.get_transport().open_session(timeout=15) as channel:
            count = read_files(engine, channel, options.password, site.candidates(before[1], engine.log))
        require(lan.adapter() == (source, index) and board.inspect(engine, client, system) == before,
                "Сменился адаптер или мини-ПК. Повторите проверку.")
    return count
