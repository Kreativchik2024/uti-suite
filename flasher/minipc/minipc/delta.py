"""Golden reflash: compare immutable offline eMMC extents before requesting data."""

import hashlib
import time

import paramiko

from . import board, core
from .image import MIB, SIZE, Plan, require, sha

BLOCK = 8 * MIB
CAPABILITY = b"DELTA_V1"

# Only the map shipped inside the verified archive determines offsets and
# lengths. The client can return a Zstd frame, never a device or write offset.
_COMPARE = rb'''
if test "${SSH_ORIGINAL_COMMAND:-}" = "delta new-$($b cat /etc/target) $payload"; then
    test -f /etc/reference
    test -f /etc/zstd4
    test ! -e started
    test ! -e completed
    test "$($b cat benchmark-ok)" = "$payload"
    read -r image index stream total < /etc/sparse.info
    test "$image" = "$payload"
    test "$stream" = "$payload"
    test "$index" = "$(digest < /etc/sparse.map)"
    $b mkdir writing
    trap '$b rmdir writing' EXIT
    echo started > started
    next=1048576
    done_bytes=0
    direct_hash() {
        /bin/dd if="$d" bs=1M iflag=direct,fullblock,skip_bytes,count_bytes \
            skip="$start" count="$count" status=none | digest
    }
    echo DELTA_READY
    while read -r start count sum <&3; do
        test "$start" -ge "$next"
        test "$((start % 4096))" = 0
        test "$count" -gt 0
        test "$count" -le 8388608
        test "$((count % 4096))" = 0
        next=$((start+count))
        done_bytes=$((done_bytes+count))
        test "$next" -le 62579015680
        test "$done_bytes" -le "$total"
        current=$(direct_hash)
        if test "$current" != "$sum"; then
            echo "NEED $start $count"
            read -r n
            case "$n" in ''|*[!0-9]*) exit 1;; esac
            test "${#n}" -le 7
            test "$n" -gt 0
            test "$n" -le 9000000
            /bin/dd bs=1M iflag=fullblock,count_bytes count="$n" status=none of=writing/frame
            test "$($b wc -c < writing/frame)" = "$n"
            /bin/zstd -qdc -M32MB < writing/frame | $b head -c "$((count+1))" > writing/new
            test "$($b wc -c < writing/new)" = "$count"
            test "$(digest < writing/new)" = "$sum"
            /bin/dd if=writing/new of="$d" bs=1M oflag=seek_bytes seek="$start" \
                conv=notrunc,fdatasync status=none
            test "$(direct_hash)" = "$sum"
            $b rm writing/frame writing/new
        fi
        echo "EXTENT $start $count"
    done 3</etc/sparse.map
    test "$done_bytes" = "$total"
    echo LAST_DATA_WRITTEN
    test "$($b head -c 1 | $b wc -c)" = 0
    $b sync
    echo "$payload" > completed
    echo 'ALL CHUNKS VERIFIED'
    exit 0
fi
'''


def extend(files: dict[str, bytes]) -> None:
    """Enable comparison only in the eight-core Golden service."""
    service = files["service"]
    marker = b"packed_mode=0\n"
    status = b'echo "EXITRD CPU 0-7 EMMC OFFLINE"'
    require(service.count(marker) == service.count(status) == 1, "Неверная версия RAM Golden.")
    files["service"] = service.replace(marker, _COMPARE + marker).replace(
        status, status + b'\n        if test -f /etc/zstd4; then echo DELTA_V1; fi')


def verify(plan: Plan) -> None:
    """Check all part lengths, hashes, offsets and concatenated payload before writing."""
    digest = hashlib.sha256()
    end = MIB
    total = 0
    for path, row in zip(plan.parts, plan.index.splitlines(), strict=True):
        start, length, expected = row.split()
        pos, count = int(start), int(length)
        require(pos >= end and pos % 4096 == count % 4096 == 0
                and 0 < count <= BLOCK and pos + count <= SIZE, "Ошибка карты IMG.")
        end = pos + count
        data = path.read_bytes()
        require(len(data) == count and sha(data).encode() == expected, "Ошибка части IMG.")
        digest.update(data)
        total += count
    require(total == plan.size > 0 and digest.hexdigest() == plan.digest, "Ошибка SHA-256 образа.")


def write(client: paramiko.SSHClient, cid: str, plan: Plan, engine: core.Engine) -> list[bytes]:
    """Send only mismatches and reject skipped, repeated or out-of-order replies."""
    import zstandard

    codec = zstandard.ZstdCompressor(level=3, write_checksum=True)
    stdin, stdout, _ = client.exec_command(f"delta new-{cid} {plan.digest}", timeout=120)
    require(stdout.readline().strip() == "DELTA_READY", "RAM не готова к сравнению.")
    result = []
    checked = changed = transferred = 0
    change_time = 0.0
    change_count = 0
    start = time.monotonic()
    for path, row in zip(plan.parts, plan.index.splitlines(), strict=True):
        offset, length, expected = row.split()
        suffix = offset + b" " + length
        line = stdout.readline().strip().encode()
        if line == b"NEED " + suffix:
            requested = time.monotonic()
            data = path.read_bytes()
            require(len(data) == int(length) and sha(data).encode() == expected, "Часть IMG изменилась.")
            frame = codec.compress(data)
            board.send_payload(stdin.channel, f"{len(frame)}\n".encode())
            board.send_payload(stdin.channel, frame)
            transferred += len(frame)
            changed += len(data)
            line = stdout.readline().strip().encode()
            change_time += time.monotonic() - requested
            change_count += 1
        require(line == b"EXTENT " + suffix, "Нет подтверждения сверки eMMC. Не отключайте питание.")
        result.append(line)
        checked += int(length)
        engine.set_progress(98 * checked / plan.size)
    stdin.channel.shutdown_write()
    tail = stdout.read().splitlines()
    require(checked == plan.size and tail == [b"LAST_DATA_WRITTEN", b"ALL CHUNKS VERIFIED"]
            and stdout.channel.recv_exit_status() == 0, "Проверка eMMC не завершена.")
    engine.log(f"Сверено {checked / MIB:.1f} МиБ · запись {changed / MIB:.1f} МиБ · "
               f"LAN {transferred / MIB:.1f} МиБ · {time.monotonic() - start:.1f} с", "timer")
    engine.log(f"Изменено участков: {change_count} · передача, запись и проверка: {change_time:.2f} с", "timer")
    return result + tail
