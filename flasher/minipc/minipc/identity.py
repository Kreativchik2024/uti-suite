"""Идентификаторы платы и встроенной памяти, доступные через Linux sysfs."""

import re

Identity = tuple[str, str]
COMMAND = r"""
for file in /proc/device-tree/serial-number /sys/devices/soc0/serial_number /sys/class/dmi/id/board_serial; do
    if [ -r "$file" ]; then
        printf 'SN=%s\n' "$(tr -d '\000' < "$file")"
    fi
done
awk -F: '/^Serial[[:space:]]*:/ {print "SN=" $2}' /proc/cpuinfo
for dev in /sys/block/mmcblk[0-9]*; do
    case "${dev##*/}" in *boot*|*rpmb*) continue;; esac
    [ "$(cat "$dev/device/type" 2>/dev/null)" = MMC ] || continue
    [ "$(cat "$dev/removable" 2>/dev/null)" = 0 ] || continue
    printf 'CID=%s\n' "$(cat "$dev/device/cid")"
done
"""


def parse(output: str) -> Identity:
    """Отбросить заглушки прошивки и неоднозначные CID."""
    serial = ""
    cids = set()
    for line in output.splitlines():
        key, _, value = line.partition("=")
        value = value.strip().upper()
        if value in {"UNKNOWN", "NONE", "NULL", "DEFAULT", "NOTSET", "123456789", "0123456789ABCDEF"}:
            continue
        if re.fullmatch(r"(?:0X)?(?:0+|F+)", value):
            continue
        if key == "SN" and not serial and re.fullmatch(r"[A-Z0-9][A-Z0-9._-]{1,119}", value):
            serial = value
        if key == "CID" and re.fullmatch(r"[A-F0-9]{32}", value):
            cids.add(value)
    return serial, cids.pop() if len(cids) == 1 else ""


def confirmed(before: Identity, after: Identity) -> Identity:
    """Вернуть номер и источник только при совпадении хотя бы одного идентификатора."""
    if any(a and b and a != b for a, b in zip(before, after)):
        raise ValueError("После перезагрузки изменился номер платы или CID eMMC.")
    if not any(a and a == b for a, b in zip(before, after)):
        return "", ""
    serial = before[0] or after[0]
    return (serial, "S/N") if serial else (after[1], "CID eMMC")
