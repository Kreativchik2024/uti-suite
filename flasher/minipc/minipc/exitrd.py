"""Golden O1: let systemd switch to a temporary root without restarting the CPUs."""

import re
from pathlib import Path

import paramiko

from . import board
from .image import require, sha

READY = b"EXITRD CPU 0-7 EMMC OFFLINE"

# Run at PID 1 before granting the restricted account access, then again on
# every service command. Match block major numbers as well as mount names.
_CHECK = rb'''
test "$($b cat /sys/devices/system/cpu/online)" = 0-7
test "$($b cat /sys/block/mmcblk0/device/cid)" = "$($b cat /etc/target)"
test "$($b cat /sys/block/mmcblk0/dev)" = 179:0
test "$($b cat /sys/block/mmcblk0/size)" = 122224640
test "$($b cat /sys/block/mmcblk0/ro)" = 0
test ! -e /dev/mmcblk1
test "$($b wc -l < /proc/swaps)" -eq 1
$b grep -q '^tmpfs / tmpfs rw,' /proc/mounts
test -s /etc/target
test -r /proc/self/mountinfo
if $b grep -Eq '^[0-9]+ [0-9]+ 179:| /oldroot[/ ]|mmcblk' /proc/self/mountinfo; then exit 2; fi
for node in /sys/block/mmcblk0 /sys/block/mmcblk0/mmcblk0p*; do
    test -d "$node/holders"
    for holder in "$node"/holders/*; do test ! -e "$holder"; done
done
'''

_INIT = rb'''#!/bin/sh
[ "$$" = 1 ] || exit 1
export PATH=/bin:/usr/sbin
b=/bin/busybox
if test "${1:-}" != clean; then
    exec /bin/env --default-signal /bin/sh /init clean
fi
test -r /proc/mounts || $b mount -t proc proc /proc
test -d /sys/devices/system/cpu || $b mount -t sysfs sysfs /sys
test -c /dev/null || $b mount -t devtmpfs devtmpfs /dev
exec </dev/console >/dev/console 2>&1
cd /
for pass in 1 2 3; do
    paths=''
    while read -r dev mp rest; do
        case "$mp" in /oldroot/*) paths="$mp $paths";; esac
    done </proc/mounts
    for mp in $paths; do
        case "$mp" in /oldroot/*) $b umount "$mp";; esac
    done
    test -n "$paths" || break
done
if $b grep -q ' /oldroot ' /proc/mounts; then $b umount /oldroot; fi
(
set -eu
''' + _CHECK + rb'''
test -b /dev/mmcblk0
for info in /proc/[0-9]*/mountinfo; do
    test -r "$info" || continue
    if $b grep -Eq '^[0-9]+ [0-9]+ 179:|mmcblk' "$info"; then exit 2; fi
done
for fd in /proc/[0-9]*/fd/*; do
    if test -b "$fd"; then exit 2; fi
done
$b chmod 600 /dev/mmcblk0
$b chown 1001:1001 /dev/mmcblk0
)
if test "$?" != 0; then
    echo "Exitrd safety checks failed; eMMC not released"
    $b reboot -f
    while :; do $b sleep 30; done
fi
while :; do
    $b ip link set eth1 up
    $b ip addr add 192.0.2.10/24 dev eth1 2>/dev/null
    /usr/sbin/dropbear -F -E -s -w -j -k -r /etc/test_host_key \
        -P /var/run/dropbear.pid -p 192.0.2.10:2222
    $b sleep 1
done
'''

_PREPARE = r'''set -euo pipefail
umask 077
test "$(cat /sys/devices/system/cpu/online)" = 0-7
test "$(findmnt -rn -o FSTYPE -T /run/initramfs)" = tmpfs
test "$(findmnt -rn -o TARGET -T /run/initramfs)" = /run
test ! -e /run/initramfs/shutdown
test ! -L /run/initramfs
test "$(wc -l </proc/swaps)" -eq 1
test "$(cat /proc/1/comm)" = systemd
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -ge 2621440
test -z "$(ss -H -ltn 'sport = :2222')"
kit=$(mktemp -d "$base"/o1-handoff.XXXXXXXX)
cd "$kit"
tar -xf -
bash check.sh | tee result
work=$(sed -n 's/^RAM READY: //p' result)
test -n "$work"
test -f "$work/ram.gz"
mount -t tmpfs -o mode=755,size=2048M,nosuid tmpfs /run/initramfs
trap 'cd /; umount /run/initramfs' ERR
cd /run/initramfs
gzip -dc "$work/ram.gz" | (umask 000; cpio -idmu --quiet)
mkdir -p oldroot run
chmod 755 oldroot run
install -m755 /usr/bin/env bin/env
chroot . /bin/env --default-signal /bin/sh -n /init
test ! -b dev/mmcblk0
test "$(cat etc/target)" = "$(cat /sys/block/mmcblk0/device/cid)"
test "$(cat /sys/block/mmcblk0/dev)" = 179:0
for node in /sys/block/mmcblk0 /sys/block/mmcblk0/mmcblk0p*; do test -d "$node/holders"; done
test ! -e shutdown
cd /
trap - ERR
echo HANDOFF_READY
'''


def extend(files: dict[str, bytes]) -> None:
    """Keep the original kit checks, omitting only the kexec-specific tail."""
    head, sep, _ = files["check.sh"].partition(b'cd "$work"\ncp /sys/firmware/fdt')
    guard = b"$b grep -q '^rootfs / rootfs ' /proc/mounts"
    status = b"        $b cat /etc/target /etc/plan /proc/mounts"
    service = files["service"]
    require(bool(sep) and service.count(guard) == service.count(status) == 1, "Несовместимый комплект Golden.")
    files["check.sh"] = head + b'echo "RAM HOST: $(cat "$kit/host.pub")"\necho "RAM READY: $work"\n'
    files["init"] = _INIT
    files["service"] = service.replace(guard, _CHECK).replace(status, status + b'\n        echo "' + READY + b'"')
    del files["boot.sh"]


def launch(client: paramiko.SSHClient, password: str, payload: bytes, cid: str, pin: Path,
           *, oem: bool = False, large: bool = False) -> None:
    """Pin the new service before requesting systemd shutdown."""
    require(bool(re.fullmatch("[0-9a-f]{32}", cid)), "Некорректный CID.")
    def run(command: str, data: bytes = b"") -> bytes:
        if not oem:
            return board.boot_golden(client, command, data, password)
        stdin, stdout, _ = client.exec_command("set -e; test \"$(id -u)\" = 0; base=/tmp; "
                                              "test \"$(findmnt -rn -o FSTYPE -T /tmp)\" = tmpfs;\n"
                                              + command, timeout=150)
        if data:
            board.send_payload(stdin.channel, data)
        stdin.channel.shutdown_write()
        answer = stdout.read()
        require(stdout.channel.recv_exit_status() == 0, "OEM: не пройдена проверка перехода в RAM.")
        return answer

    setup = _PREPARE
    if large:
        setup = setup.replace("size=2048M", "size=4096M").replace("-ge 2621440", "-ge 5242880")
    out = run(setup, payload)
    pins = re.findall(rb"^RAM HOST: (\[192\.0\.2\.205\]:2222 ssh-ed25519 [A-Za-z0-9+/=]+)$", out, re.M)
    require(len(pins) == 1 and b"HANDOFF_READY" in out
            and re.findall(rb"^NEW EMMC: ([0-9a-f]{32})$", out, re.M) == [cid.encode()],
            "Не удалось подтвердить подготовку RAM Golden.")
    with pin.open("xb") as stream:
        stream.write(pins[0] + b"\n")
    command = f'''test "$(findmnt -rn -o TARGET,FSTYPE -T /run/initramfs)" = "/run/initramfs tmpfs"
test "$(cat /run/initramfs/etc/target)" = "{cid}"
test "$(cat /sys/block/mmcblk0/device/cid)" = "{cid}"
test "$(sha256sum /run/initramfs/init | cut -d' ' -f1)" = "{sha(_INIT)}"
test -x /run/initramfs/init
test "$(cat /sys/devices/system/cpu/online)" = 0-7
sync
ln /run/initramfs/init /run/initramfs/shutdown
trap 'unlink /run/initramfs/shutdown' ERR
systemctl --no-block reboot'''
    run(command)
