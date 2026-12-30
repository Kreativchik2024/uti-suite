"""Four independent Zstd uploads; only the existing sparse writer touches eMMC."""

import hashlib
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Event, Lock, Thread

import paramiko

from . import board, core
from .image import Plan, require, sha

LANES = 4
FAST_LANES = 8
FAST_CAPABILITY = b"ZSTD8_V3"
FRAME = 8 << 20
CAPABILITY = b"ZSTD4_V2"


def available() -> bool:
    """Keep the original protocol usable on stations without the optional codec."""
    try:
        import zstandard
    except ImportError:
        return False
    return hasattr(zstandard, "ZstdCompressor")


def encoded(plan: Plan, i: int) -> bytes:
    data = plan.parts[i].read_bytes()
    require(sha(data) == plan.compressed[i], "Повреждена сжатая часть IMG.")
    return data


def send_parts(clients: list[paramiko.SSHClient], plan: Plan, engine: core.Engine,
               *, probe: bool = False) -> None:
    """One continuous, checksummed Zstd stream per SSH connection."""
    import zstandard

    rows = [line.split() for line in plan.index.splitlines()]
    lanes = len(clients)
    require((lanes == LANES or (lanes == FAST_LANES and plan.compressed))
            and len(rows) == len(plan.parts), "Неверный план Zstd.")
    stopped = Event()

    def upload(lane: int) -> int:
        codec = zstandard.ZstdCompressor(level=3, write_checksum=True)
        total = 0
        command = f"lane {plan.digest} {lane}"
        stdin, stdout, _ = clients[lane].exec_command(command, timeout=150)
        for i in range(lane, min(8, len(rows)) if probe else len(rows), lanes):
            if stopped.is_set():
                break
            _, length, expected = rows[i]
            if plan.compressed:
                frame = encoded(plan, i)
                board.send_payload(stdin.channel, frame)
                total += len(frame)
                del frame
                continue
            data = plan.parts[i].read_bytes()
            require(len(data) == int(length) and sha(data).encode() == expected, "Часть IMG повреждена.")
            for pos in range(0, len(data), FRAME):
                if stopped.is_set():
                    return total
                frame = codec.compress(memoryview(data)[pos:pos + FRAME])
                board.send_payload(stdin.channel, frame)
                total += len(frame)
            del data
        stdin.channel.shutdown_write()
        require(stdout.read().strip() == f"ACCEPTED {lane}".encode()
                and stdout.channel.recv_exit_status() == 0, f"RAM не приняла поток {lane + 1}.")
        return total

    with ThreadPoolExecutor(max_workers=lanes) as pool:
        jobs = [pool.submit(upload, lane) for lane in range(lanes)]
        try:
            size = sum(job.result() for job in as_completed(jobs))
        finally:
            stopped.set()
            if not probe or any(j.cancelled() or not j.done() or j.exception() for j in jobs):
                for client in clients:
                    client.close()
    engine.log(f"Zstd · отправлено {size / (1 << 30):.2f} ГиБ", "timer")


def rehearse(control: paramiko.SSHClient, clients: list[paramiko.SSHClient],
             plan: Plan, engine: core.Engine) -> None:
    """Run the receivers against RAM only before starting any write."""
    require(len(plan.parts) >= len(clients), "Недостаточно частей для теста Zstd.")
    digest = hashlib.sha256()
    from .prepared import raw
    for i, row in enumerate(plan.index.splitlines()[:2 * LANES]):
        digest.update(raw(plan, i, int(row.split()[1])))
    stdin, stdout, _ = control.exec_command(f"zprobe {plan.digest}", timeout=120)
    stdin.channel.shutdown_write()
    require(stdout.readline().strip() == "PROBE_READY", "RAM не готова к проверке Zstd.")
    send_parts(clients, plan, engine, probe=True)
    require(stdout.read().strip() == digest.hexdigest().encode()
            and stdout.channel.recv_exit_status() == 0, "Ошибка проверки потоков в RAM.")
    engine.log(f"Zstd · потоков в RAM: {len(clients)} · SHA-256 совпадает", "info")


class WriteProgress:
    """Report only acknowledged bytes (sent bytes for the legacy stream)."""

    def __init__(self, engine: core.Engine, plan: Plan, label: str):
        self.engine, self.plan, self.label = engine, plan, label
        self.done = self.count = self.previous = 0
        self.stop = Event()
        self.lock = Lock()
        self.thread = Thread(target=self._report, daemon=True)

    def __enter__(self):
        self.engine.log(f"Начало записи eMMC · {len(self.plan.parts)} частей · {self.plan.size / 2**20:.0f} МиБ", "info")
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()

    def update(self, done: int, count: int) -> None:
        with self.lock:
            self.done, self.count = done, count
            self.engine.set_progress(min(99, 100 * done // self.plan.size))

    def _report(self):
        while not self.stop.wait(10):
            self.report()

    def report(self):
        with self.lock:
            pct = min(99, 100 * self.done // self.plan.size)
            waiting = " · жду подтверждения платы" if self.done == self.previous else ""
            self.previous = self.done
            self.engine.log(f"Запись eMMC · {pct}% · {self.label} {self.done / 2**20:.0f} из "
                            f"{self.plan.size / 2**20:.0f} МиБ · частей {self.count}/{len(self.plan.parts)}"
                            f"{waiting}", "info")


def write(control: paramiko.SSHClient, clients: list[paramiko.SSHClient], cid: str,
          plan: Plan, engine: core.Engine) -> bytes:
    """Read ordered writer acknowledgements concurrently with the senders."""
    digest = hashlib.sha256()
    rows = plan.index.splitlines()
    before = time.monotonic()
    require(len(rows) == len(plan.parts) > 0, "Пустой или неполный план IMG.")
    if plan.compressed:
        # load() already checked the full decoded SHA. Recheck the exact bytes
        # on disk before enabling writes, and again from each upload buffer.
        for i in range(len(rows)):
            engine.check_abort()
            encoded(plan, i)
    else:
        for path in plan.parts:
            digest.update(path.read_bytes())
        require(digest.hexdigest() == plan.digest, "Изменился образ перед записью.")
    engine.log(f"Локальная проверка IMG · {time.monotonic() - before:.2f} с", "timer")
    stdin, stdout, _ = control.exec_command(f"zwrite new-{cid} {plan.digest}", timeout=150)
    stdin.channel.shutdown_write()
    require(stdout.readline().strip() == "ZSTD4_READY", "RAM не подтвердила запуск Zstd.")
    with WriteProgress(engine, plan, "проверено") as progress, ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(send_parts, clients, plan, engine)
        try:
            reply = bytearray()
            verified = count = 0
            stages = {"WRITE": 0.0, "READ": 0.0, "WAIT": 0.0}
            while line := stdout.readline():
                if job.done():
                    job.result()
                reply.extend(line.encode())
                if line.startswith("TIME "):
                    _, stage, begin, end = line.split()
                    stages[stage] += float(end) - float(begin)
                if line.startswith("EXTENT "):
                    require(count < len(rows), "Лишняя часть IMG.")
                    start, length, _ = rows[count].split()
                    require(line.strip().encode() == b"EXTENT " + start + b" " + length,
                            "Нарушена последовательность проверки eMMC.")
                    verified += int(length)
                    count += 1
                    progress.update(verified, count)
            require(stdout.channel.recv_exit_status() == 0 and verified == plan.size,
                    "RAM не подтвердила запись всех частей.")
            job.result(timeout=120)
            engine.log("RAM · " + " · ".join(f"{k} {v:.2f} s" for k, v in stages.items()), "timer")
            return bytes(reply)
        finally:
            for client in clients:
                client.close()


# Insert only into the hash-checked kit. Never accept device paths or offsets from SSH.
_INSTALL = rb'''
        if [[ -x /usr/bin/zstd ]]; then
            install -m755 /usr/bin/zstd bin/zstd
            for lib in libzstd.so.1 liblzma.so.5 liblz4.so.1 libbz2.so.1.0; do
                if [[ -f /lib/aarch64-linux-gnu/$lib ]]; then
                    install -m755 "/lib/aarch64-linux-gnu/$lib" lib/aarch64-linux-gnu/
                fi
            done
            test "$(printf O1 | chroot . /bin/zstd -qc | chroot . /bin/zstd -qdc -M32MB)" = O1
            touch etc/zstd4
            echo 'ZSTD4 ARCHIVE OK'
        fi
'''

_HANDLERS = rb'''
wait_file() {
    local n=0
    while ! test -f "$1"; do
        test "$n" -lt 4500 && test -d writing && test ! -f packed/failed || return 1
        $b sleep 0.02
        n=$((n+1))
    done
}
receive_lane() {
    local i=0 start length checksum n prev
    while read -r start length checksum <&4; do
        if test "$((i % 4))" = "$lane"; then
            test "$length" -gt 0 && test "$length" -le 134217728 || return 1
            prev=$((i-8))
            n=0
            while test -f "packed/$prev.ready"; do
                test "$n" -lt 4500 && test -d writing && test ! -f packed/failed || return 1
                $b sleep 0.02
                n=$((n+1))
            done
            /bin/dd bs=1M iflag=fullblock,count_bytes count="$length" of="packed/$i.tmp" status=none || return 1
            test "$($b wc -c < "packed/$i.tmp")" = "$length" || return 1
            test "$(digest < "packed/$i.tmp")" = "$checksum" || return 1
            $b mv "packed/$i.tmp" "packed/$i.ready" || return 1
        fi
        i=$((i+1))
    done
    test "$($b head -c 1 | $b wc -c)" = 0
}
lanes_done() {
    local lane
    for lane in 0 1 2 3; do wait_file "packed/$lane.ok" || return 1; done
}
probe_parts() {
    local i=0 row
    while read -r row; do
        wait_file "packed/$i.ready" || return 1
        $b cat "packed/$i.ready" || return 1
        $b rm "packed/$i.ready" || return 1
        i=$((i+1))
    done < packed/map
}
packed_mode=0
case "${SSH_ORIGINAL_COMMAND:-}" in
    "zprobe $payload")
        test -f /etc/zstd4
        test ! -e started
        $b mkdir writing
        trap '$b rmdir writing' EXIT
        $b mkdir packed
        $b head -n 8 /etc/sparse.map > packed/map
        echo PROBE_READY
        probe_parts | digest
        lanes_done
        for i in 0 1 2 3; do
            $b rmdir "packed/$i.lock"
            $b rm "packed/$i.ok"
        done
        $b rm packed/map
        $b rmdir packed
        exit 0
        ;;
    "lane $payload "[0123])
        test -f /etc/zstd4 && test -d writing && test -d packed || exit 1
        lane=${SSH_ORIGINAL_COMMAND##* }
        $b mkdir "packed/$lane.lock"
        trap ': > packed/failed' EXIT
        /bin/zstd -qdc -M32MB | receive_lane 4<packed/map
        trap - EXIT
        : > "packed/$lane.ok"
        echo "ACCEPTED $lane"
        exit 0
        ;;
    "zwrite new-$($b cat /etc/target) $payload")
        test -f /etc/zstd4
        test -f /etc/reference
        test ! -e started
        packed_mode=1
        SSH_ORIGINAL_COMMAND="sparse new-$($b cat /etc/target) $payload"
        ;;
esac
'''

_WRITE = rb'''        if test "${packed_mode:-0}" = 1; then
            $b mkdir packed
            $b cat /etc/sparse.map > packed/map
            echo ZSTD4_READY
            write_sparse 3</etc/sparse.map
            lanes_done
        else
            write_sparse 3</etc/sparse.map
        fi'''


_GROUPED = rb'''
write_grouped() {
    local next=1048576 done_bytes=0 part=0 prev='' start count sum
    local first='' length hash second bytes waiting writing_at written
    sparse=1
    direct="$direct,skip_bytes,count_bytes"
    while read -r start count sum <&3; do
        test "$start" -ge "$next" && test "$((start % 4096))" = 0 || return 1
        test "$count" -gt 0 && test "$count" -le 134217728 && test "$((count % 4096))" = 0 || return 1
        next=$((start + count))
        done_bytes=$((done_bytes + count))
        test "$next" -le 62579015680 && test "$done_bytes" -le "$total" || return 1
        if test -z "$first"; then
            first=$start length=$count hash=$sum
            if test "$done_bytes" -lt "$total"; then continue; fi
            start=''
        fi
        read -r waiting rest < /proc/uptime
        wait_file "packed/$part.ready" || return 1
        second=$((part+1))
        # Only pair contiguous extents already available; never pad a gap.
        if test "$start" = "$((first+length))" && test -f "packed/$second.ready"; then
            bytes=$((length+count))
            read -r writing_at rest < /proc/uptime
            $b cat "packed/$part.ready" "packed/$second.ready" |
                "$dd" of="$d" bs=1M iflag=fullblock,count_bytes oflag=seek_bytes \
                    count="$bytes" seek="$first" conv=notrunc,fdatasync status=none || return 1
            read -r written rest < /proc/uptime
            $b rm "packed/$part.ready" "packed/$second.ready" || return 1
            part=$((part+2))
        else
            bytes=$length
            read -r writing_at rest < /proc/uptime
            "$dd" if="packed/$part.ready" of="$d" bs=1M iflag=fullblock,count_bytes oflag=seek_bytes \
                count="$length" seek="$first" conv=notrunc,fdatasync status=none || return 1
            read -r written rest < /proc/uptime
            $b rm "packed/$part.ready" || return 1
            part=$((part+1))
        fi
        echo "TIME WAIT $waiting $writing_at"
        echo "TIME WRITE $writing_at $written"
        if test -n "$prev"; then wait "$prev" || return 1; fi
        (
            check_part "$first" "$length" "$hash" || exit 1
            if test "$bytes" -gt "$length"; then check_part "$start" "$count" "$sum" || exit 1; fi
        ) </dev/null &
        prev=$!
        if test "$bytes" -gt "$length"; then
            first=''
        else
            first=$start length=$count hash=$sum
        fi
    done
    test "$done_bytes" = "$total" && test -n "$prev" || return 1
    if test -n "$first"; then
        read -r waiting rest < /proc/uptime
        wait_file "packed/$part.ready" || return 1
        read -r writing_at rest < /proc/uptime
        "$dd" if="packed/$part.ready" of="$d" bs=1M iflag=fullblock,count_bytes oflag=seek_bytes \
            count="$length" seek="$first" conv=notrunc,fdatasync status=none || return 1
        read -r written rest < /proc/uptime
        echo "TIME WAIT $waiting $writing_at"
        echo "TIME WRITE $writing_at $written"
        $b rm "packed/$part.ready" || return 1
    fi
    echo LAST_DATA_WRITTEN
    wait "$prev" || return 1
    if test -n "$first"; then check_part "$first" "$length" "$hash" || return 1; fi
    test "$("$dd" bs=1 count=1 status=none | $b wc -c)" = 0
}
'''


def extend(files: dict[str, bytes], *, fast: bool = False) -> None:
    """Extend the RAM archive in memory; keep the original kit on disk intact."""
    def insert(name: str, old: bytes, new: bytes) -> None:
        require(files[name].count(old) == 1, "Несовместимый сценарий Zstd.")
        files[name] = files[name].replace(old, new)

    marker = b"find . -print0 | cpio --null -o -H newc --quiet"
    insert("check.sh", marker, _INSTALL + b"\n" + marker)
    marker = b'case "${SSH_ORIGINAL_COMMAND:-}" in'
    handlers = _HANDLERS
    writer = _WRITE
    if fast:
        handlers = (handlers.replace(b"i % 4", b"i % 8").replace(b"i-8", b"i-24")
                    .replace(b"0 1 2 3;", b"0 1 2 3 4 5 6 7;").replace(b"[0123]", b"[01234567]"))
        writer = writer.replace(b"write_sparse", b"write_grouped", 1)
    insert("service", marker, handlers + marker)
    marker = b"        $b cat /etc/target /etc/plan /proc/mounts"
    capability = FAST_CAPABILITY if fast else CAPABILITY
    insert("service", marker, marker + b"\n        if test -f /etc/zstd4; then echo " + capability + b"; fi")
    insert("fast", b"        write_sparse 3</etc/sparse.map", writer)
    marker = b'        "$dd" of="$d" bs=1M iflag=fullblock,count_bytes oflag=seek_bytes \\\n            count="$count" seek="$start" conv=notrunc,fdatasync status=none || return 1'
    insert("fast", marker, rb'''        if test "${packed_mode:-0}" = 1; then
            read -r waiting rest < /proc/uptime
            wait_file "packed/$part.ready" || return 1
            read -r writing_at rest < /proc/uptime
            "$dd" if="packed/$part.ready" of="$d" bs=1M iflag=fullblock,count_bytes oflag=seek_bytes \
                count="$count" seek="$start" conv=notrunc,fdatasync status=none || return 1
            read -r written rest < /proc/uptime
            echo "TIME WAIT $waiting $writing_at"
            echo "TIME WRITE $writing_at $written"
            $b rm "packed/$part.ready" || return 1
            part=$((part+1))
        else
''' + marker + b"\n        fi")
    insert("fast", b"    sparse=1", b"    sparse=1\n    local part=0")
    if fast:
        insert("fast", b"write_sparse() {", _GROUPED + b"\nwrite_sparse() {")
    marker = b'    got=$(readback "$1" "$2") || return 1'
    insert("fast", marker, b'    if test "${packed_mode:-0}" = 1; then read -r reading rest < /proc/uptime; fi\n'
           + marker + b'\n    if test "${packed_mode:-0}" = 1; then read -r done_at rest < /proc/uptime; echo "TIME READ $reading $done_at"; fi')
