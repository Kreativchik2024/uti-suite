"""Подготовка локального IMG O1. Запись разрешена только во временную папку."""

import hashlib
import re
import shutil
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable, Iterator

from .core import FlashError

MIB = 1 << 20
BOOT = MIB
ROOT = 2091008 * 512
SIZE = 62579015680
BLOCK = 4096
TOOLS_HASH = "UNCONFIGURED-IMAGE-DIGEST"


def require(ok: bool, message: str) -> None:
    if not ok:
        raise FlashError(message, retry=False)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_at(stream: BinaryIO, offset: int, count: int) -> bytes:
    stream.seek(offset)
    data = stream.read(count)
    require(len(data) == count, "Образ обрезан.")
    return data


def sector(src: BinaryIO) -> bytes:
    mbr = bytearray(read_at(src, 0, 512))
    start, count = struct.unpack_from("<II", mbr, 470)
    require(mbr[510:] == b"\x55\xaa" and mbr[446] == 128 and mbr[466] == 131
            and struct.unpack_from("<II", mbr, 454) == (2048, 2088960)
            and mbr[478:510] == bytes(32) and start == ROOT // 512
            and count in (122644480, (SIZE - ROOT) // 512)
            and src.seek(0, 2) >= ROOT + count * 512, "Нужен IMG O1 с проверенной разметкой FAT32 + ext4.")
    struct.pack_into("<I", mbr, 474, (SIZE - ROOT) // 512)
    return bytes(mbr)


def boot_map(src: BinaryIO) -> bytes:
    boot = read_at(src, BOOT, 512)
    require(boot[82:90] == b"FAT32   " and boot[11:17] == b"\x00\x02\x08\x20\x00\x02"
            and struct.unpack_from("<II", boot, 32) == (2088952, 2036), "Неподдерживаемая FAT32.")
    fat = read_at(src, BOOT + 32 * 512, 2036 * 512)
    require(fat == src.read(len(fat)), "Копии FAT расходятся.")
    result = bytearray((ROOT - BOOT) // BLOCK // 8)
    meta = (32 + 2 * 2036) // 8
    for i in range(2088952 // 8):
        if i < meta or struct.unpack_from("<I", fat, (i - meta + 2) * 4)[0] & 0x0FFFFFFF:
            result[i // 8] |= 1 << (i % 8)
    return bytes(result)


def ext_map(src: BinaryIO, base: int, blocks: int) -> bytes:
    sb = read_at(src, base + 1024, 1024)
    require(sb[56:60] == b"\x53\xef\x01\x00" and struct.unpack_from("<III", sb, 92) == (44, 578, 1)
            and struct.unpack_from("<I", sb, 4)[0] == blocks
            and struct.unpack_from("<II", sb, 20) == (0, 2)
            and struct.unpack_from("<I", sb, 32)[0] == 32768, "Нужен чистый раздел ext4 O1 (4 КиБ).")
    groups = (blocks + 32767) // 32768
    table = read_at(src, base + BLOCK, groups * 32)
    bits = bytearray()
    for i in range(groups):
        pos, _, _, free, _, _, flags = struct.unpack_from("<IIIHHHH", table, i * 32)
        require(0 < pos < blocks and not flags & 2, "Некорректная группа ext4.")
        n = min(32768, blocks - i * 32768)
        group = read_at(src, base + pos * BLOCK, n // 8)
        require(int.from_bytes(group, "little").bit_count() == n - free, "Ошибка карты ext4.")
        bits.extend(group)
    require(int.from_bytes(bits, "little").bit_count() == blocks - struct.unpack_from("<I", sb, 12)[0],
            "Неверное количество свободных блоков.")
    return bytes(bits)


def spans(bits: bytes, base: int, limit: int = 128 * MIB) -> Iterator[tuple[int, int]]:
    table = b"".join(f"{i:08b}"[::-1].encode() for i in range(256))
    view = bytearray(len(bits) * 8)
    for i in range(8):
        view[i::8] = bits.translate(table[i::8])
    for run in re.finditer(b"1+", view):
        end = base + run.end() * BLOCK
        for start in range(base + run.start() * BLOCK, end, limit):
            yield start, min(limit, end - start)


def resize(src: BinaryIO, root: Path, tools: Path, check: Callable[[], None],
           progress: Callable[[str, float], None] | None = None) -> None:
    files = sorted([*tools.glob("*.dll"), tools / "e2fsck.exe", tools / "resize2fs.exe"])
    require(sha(b"".join(hashlib.sha256(p.read_bytes()).digest() for p in files)) == TOOLS_HASH,
            "Проверьте версию e2fsprogs в o1-ext.")
    blocks = struct.unpack_from("<I", read_at(src, 470, 8), 4)[0] // 8
    # При незавершённом журнале нельзя доверять старой карте свободных блоков.
    dirty = read_at(src, ROOT + 1024 + 96, 4)[0] & 4
    runs = [(0, blocks * BLOCK)] if dirty else spans(ext_map(src, ROOT, blocks), 0)
    with root.open("xb") as out:
        subprocess.run(["fsutil.exe", "sparse", "setflag", str(root)], check=True,
                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        # Windows _chsize_s при расширении может записать десятки ГиБ нулей.
        out.seek(blocks * BLOCK - 1)
        out.write(b"\0")
        zero = bytes(65536)
        empty = bytes(8 * MIB)
        for offset, length in runs:
            for pos in range(offset, offset + length, 8 * MIB):
                check()
                if progress:
                    progress("Копирование ext4", 25 * pos / (blocks * BLOCK))
                require(shutil.disk_usage(root.parent).free > 1024 * MIB, "Недостаточно места для ext4.")
                data = read_at(src, ROOT + pos, min(8 * MIB, offset + length - pos))
                if dirty:
                    if data == empty:
                        continue
                    for j in range(0, len(data), len(zero)):
                        piece = data[j:j + len(zero)]
                        if piece != zero:
                            out.seek(pos + j)
                            out.write(piece)
                else:
                    out.seek(pos)
                    out.write(data)
    if progress:
        progress("Проверка ext4", 25)
    for command in (["e2fsck.exe", "-pf", root.name], ["e2fsck.exe", "-fn", root.name],
                    ["resize2fs.exe", root.name, str((SIZE - ROOT) // BLOCK)], ["e2fsck.exe", "-fn", root.name]):
        check()
        if command[0] == "resize2fs.exe" and root.stat().st_size == SIZE - ROOT:
            continue
        result = subprocess.run([str(tools / command[0]), *command[1:]], cwd=root.parent,
                                capture_output=True, timeout=600, creationflags=subprocess.CREATE_NO_WINDOW)
        require(result.returncode == 0 or (command[1] == "-pf" and result.returncode == 1),
                f"Ошибка {command[0]} при проверке рабочей копии ext4 ({result.returncode}).")


@dataclass(frozen=True)
class Plan:
    sector: bytes
    parts: tuple[Path, ...]
    index: bytes
    digest: str
    size: int
    compressed: tuple[str, ...] = ()
    checks: str = ""

    def metadata(self) -> dict[str, bytes]:
        return {"plan": f"{self.digest} {sha(self.sector)}\n".encode(),
                "chunks": self.index, "sparse.map": self.index,
                "sparse.info": f"{self.digest} {sha(self.index)} {self.digest} {self.size}\n".encode()}


def prepare(image: Path, work: Path, kit: Path, check: Callable[[], None],
            *, limit: int = 128 * MIB, progress: Callable[[str, float], None] | None = None,
            save_part: Callable[[int, bytes], Path] | None = None, keep_root: bool = False) -> Plan:
    require(image.suffix.lower() == ".img" and image.is_file(), "Выберите локальный файл IMG.")
    root = work / "root.ext4"
    parts, rows = [], []
    digest = hashlib.sha256()
    with image.open("rb") as src:
        before = image.stat()
        mbr = sector(src)
        fat = boot_map(src)
        resize(src, root, kit / "o1-ext", check, progress)
        with root.open("rb") as ext:
            bits = ext_map(ext, 0, (SIZE - ROOT) // BLOCK)
            total = int.from_bytes(fat + bits, "little").bit_count() * BLOCK
            done = 0
            if save_part is None:
                free = shutil.disk_usage(work).free
                require(free > total + 512 * MIB, f"Для частей IMG нужно {total / MIB + 512:.0f} МиБ, "
                        f"доступно {free / MIB:.0f} МиБ.")
            for stream, base, bitmap in ((src, BOOT, fat), (ext, ROOT, bits)):
                for start, count in spans(bitmap, base, limit):
                    check()
                    data = read_at(stream, start if base == BOOT else start - ROOT, count)
                    if save_part is None:
                        part = work / f"{len(parts):05}.part"
                        require(part.write_bytes(data) == count, "Ошибка записи части IMG.")
                    else:
                        part = save_part(len(parts), data)
                    parts.append(part)
                    digest.update(data)
                    rows.append(f"{start} {count} {sha(data)}\n")
                    done += count
                    if progress:
                        progress("Сжатие Zstd" if save_part else "Подготовка частей IMG",
                                 28 + (47 if save_part else 12) * done / total)
        require(before.st_mtime_ns == image.stat().st_mtime_ns, "Во время подготовки IMG изменился.")
    if not keep_root:
        root.unlink()
    return Plan(mbr, tuple(parts), "".join(rows).encode(), digest.hexdigest(), total)
