"""Prepare the image while Golden moves into RAM. Bind hashes to a fixed layout."""

import re

from . import delta
from .image import MIB, SIZE, Plan, require

EMPTY = "0" * 64


def layout(index: bytes, sector: bytes, *, full: bool = False) -> Plan:
    """Keep offsets only. A matching fresh plan is mandatory before programming."""
    end = MIB
    size = 0
    rows = bytearray()
    require(len(sector) == 512 and sector[-2:] == b"\x55\xaa", "Неверная MBR профиля.")
    for row in index.splitlines():
        offset, length, _ = row.split()
        start, count = int(offset), int(length)
        require(start >= end and 0 < count <= (128 * MIB if full else delta.BLOCK) and start % 4096 == count % 4096 == 0
                and start + count <= SIZE, "Ошибочная разметка профиля.")
        end = start + count
        size += count
        rows.extend(f"{start} {count} {EMPTY}\n".encode())
    require(size and len(rows) <= 4 * MIB, "Неподдерживаемый размер карты.")
    return Plan(sector, (), bytes(rows), EMPTY, size)


def hashes(template: Plan, plan: Plan, *, full: bool = False) -> bytes:
    require(layout(plan.index, plan.sector, full=full) == template and plan.size == template.size,
            "Разметка IMG изменилась. Запись отменена.")
    values = [plan.digest.encode(), *(row.split()[2] for row in plan.index.splitlines())]
    require(all(re.fullmatch(rb"[0-9a-f]{64}", v) and v != EMPTY.encode() for v in values),
            "Некорректная контрольная сумма IMG.")
    return b"\n".join(values) + b"\n"


_BIND = rb'''
case "${SSH_ORIGINAL_COMMAND:-}" in
    layout)
        test ! -e active
        echo "LAYOUT $($b cat /etc/target) $mbr $(digest < /etc/sparse.map)"
        exit 0
        ;;
    bind)
        test -f /etc/zstd4
        test ! -e active
        test ! -e started
        $b mkdir staging
        $b head -c 4194305 > staging/sums
        test "$($b wc -c < staging/sums)" -le 4194304
        valid_hash() {
            test "${#1}" = 64 || return 1
            case "$1" in *[!0-9a-f]*) return 1;; esac
        }
        exec 4<staging/sums
        read -r new_digest <&4
        valid_hash "$new_digest"
        test "$new_digest" != "$payload"
        while read -r start count unused; do
            read -r expected <&4 || exit 1
            valid_hash "$expected" || exit 1
            echo "$start $count $expected"
        done < /etc/sparse.map > staging/sparse.map
        test "$($b head -c 1 <&4 | $b wc -c)" = 0
        exec 4<&-
        read -r old old_map old_digest total < /etc/sparse.info
        echo "$new_digest $mbr" > staging/plan
        index=$(digest < staging/sparse.map)
        echo "$new_digest $index $new_digest $total" > staging/sparse.info
        $b mv staging active
        echo "BOUND $new_digest $index"
        exit 0
        ;;
esac
read -r payload mbr < active/plan
case "${SSH_ORIGINAL_COMMAND:-}" in
    status|benchmark|commit|"delta new-$($b cat /etc/target) $payload") ;;
    *) exit 64;;
esac
'''


def extend(files: dict[str, bytes]) -> None:
    """Allow only hashes through the setup channel; addresses stay in the archive."""
    head, sep, body = files["service"].partition(b'if test "${SSH_ORIGINAL_COMMAND:-}" = "delta new-')
    require(bool(sep) and b"EXITRD CPU" in body, "Нет службы сравнения Golden.")
    tail = (sep + body).replace(b"/etc/sparse.", b"active/sparse.").replace(b"/etc/chunks", b"active/sparse.map")
    files["service"] = head + _BIND + tail.replace(b"/etc/plan", b"active/plan")


def extend_full(files: dict[str, bytes]) -> None:
    """Keep OEM preflight and the full four-lane write; bind only the new checksums."""
    head, sep, body = files["service"].partition(b"packed_mode=0\n")
    require(bool(sep) and b"EXITRD CPU" in body and b"ZSTD4_READY" in files["fast"],
            "Неверная версия RAM для первичной записи.")
    bind = _BIND.replace(b'"delta new-$($b cat /etc/target) $payload"',
                         b'"zprobe $payload"|"lane $payload "[0123]|"zwrite new-$($b cat /etc/target) $payload"')
    tail = (sep + body).replace(b"/etc/sparse.", b"active/sparse.").replace(b"/etc/chunks", b"active/sparse.map")
    files["service"] = head + bind + tail.replace(b"/etc/plan", b"active/plan")
    files["fast"] = files["fast"].replace(b"/etc/sparse.", b"active/sparse.")
