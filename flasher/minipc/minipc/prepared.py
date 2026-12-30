"""Local, versioned O1 batches. Publish only after a full decompression check."""

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from . import fingerprints, image, packed
from .image import MIB, Plan, require, sha

GOLDEN_SHA = "UNCONFIGURED-IMAGE-DIGEST"


def stamp(source: Path) -> list:
    s = source.stat()
    return [str(source.resolve()).casefold(), s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]


def pointer(work: Path, source: Path) -> Path:
    name = sha(str(source.resolve()).casefold().encode())
    return work / "o1-prepared-v1" / name


def raw(plan: Plan, i: int, length: int) -> bytes:
    if not plan.compressed:
        return plan.parts[i].read_bytes()
    import zstandard
    with zstandard.ZstdDecompressor(max_window_size=32768).stream_reader(
            packed.encoded(plan, i), read_across_frames=True) as reader:
        return reader.read(length + 1)


def verify(plan: Plan, check, progress) -> None:
    digest = hashlib.sha256()
    total, end = 0, MIB
    rows = plan.index.splitlines()
    require(len(rows) == len(plan.parts) == len(plan.compressed) > 0, "Неполный комплект IMG.")
    for i, row in enumerate(rows):
        check()
        offset, length, expected = row.split()
        pos, count = int(offset), int(length)
        require(pos >= end and pos % 4096 == count % 4096 == 0 and
                0 < count <= 128 * MIB and pos + count <= image.SIZE, "Ошибка карты IMG.")
        data = raw(plan, i, count)
        require(len(data) == count and sha(data).encode() == expected, "Ошибка SHA-256 части IMG.")
        digest.update(data)
        del data
        total += count
        end = pos + count
        progress(total / plan.size)
    require(total == plan.size and digest.hexdigest() == plan.digest, "Ошибка SHA-256 комплекта.")


def build(source: Path, work: Path, kit: Path, check, progress) -> Plan:
    require(packed.available(), "Для подготовки нужен модуль zstandard.")
    if source.suffix.lower() == ".o1":
        plan = inspect(source, work)
        require(plan is not None, "Нет комплекта Golden.")
        verify(plan, check, lambda p: progress("Проверка Golden", 99 * p))
        return plan
    import zstandard
    before = stamp(source)
    link = pointer(work, source)
    if link.is_file():
        check()
        try:
            cached = inspect(source, work)
            if cached is not None:
                fingerprints.for_plan(source, cached).rows()
                progress("Проверка готового IMG", 0)
                verify(cached, check, lambda p: progress("Проверка готового IMG", 99 * p))
                require(inspect(source, work) == cached, "Комплект IMG изменился.")
                check()
                return cached
        except (image.FlashError, FileNotFoundError, ValueError, KeyError, zstandard.ZstdError):
            # Keep the existing batch until its replacement passes verification.
            check()
    link.parent.mkdir(exist_ok=True)
    codec = zstandard.ZstdCompressor(level=3, write_checksum=True)
    with tempfile.TemporaryDirectory(dir=work, prefix="o1-build-") as tmp:
        root = Path(tmp)
        progress("Подготовка IMG", 0)
        out = root / "batch"
        out.mkdir()
        hashes = []
        def save_part(i: int, data: bytes) -> Path:
            part = out / f"{i:05}.zst"
            digest = hashlib.sha256()
            with part.open("xb") as dst:
                for pos in range(0, len(data), packed.FRAME):
                    check()
                    frame = codec.compress(memoryview(data)[pos:pos + packed.FRAME])
                    free = shutil.disk_usage(out).free
                    require(free >= len(frame) + 512 * MIB,
                            f"Недостаточно места для Zstd: осталось {free / MIB:.0f} МиБ. "
                            "Выберите рабочую папку на другом диске.")
                    require(dst.write(frame) == len(frame), "Ошибка записи Zstd.")
                    digest.update(frame)
            hashes.append(digest.hexdigest())
            return part

        plan = image.prepare(source, root, kit, check, progress=progress, save_part=save_part, keep_root=True)
        checks = fingerprints.generate(source, root / "root.ext4", check, progress)
        (out / "checks.json.gz").write_bytes(checks)
        manifest = json.dumps(dict(source=before, sector=plan.sector.hex(), index=plan.index.decode(),
                                   size=plan.size, digest=plan.digest, compressed=hashes, checks=sha(checks))).encode()
        (out / "manifest.json").write_bytes(manifest)
        result = unpack(out, manifest)
        fingerprints.for_plan(source, result).rows()
        verify(result, check, lambda p: progress("Проверка SHA-256", 87 + 12 * p))
        require(stamp(source) == before, "Во время подготовки IMG изменился.")
        check()
        dest = link.parent / root.name
        tmp_link = root / "pointer"
        tmp_link.write_text(f"{dest.name} {sha(manifest)}", encoding="ascii")
        out.rename(dest)
        os.replace(tmp_link, link)
        return unpack(dest, manifest)


def unpack(root: Path, manifest: bytes) -> Plan:
    obj = json.loads(manifest)
    hashes = tuple(obj["compressed"])
    paths = tuple(root / f"{i:05}.zst" for i in range(len(hashes)))
    return Plan(bytes.fromhex(obj["sector"]), paths, obj["index"].encode(),
                obj["digest"], obj["size"], hashes, obj.get("checks", ""))


def inspect(source: Path, work: Path) -> Plan | None:
    if source.suffix.lower() == ".o1":
        require(packed.available(), "Для готового комплекта нужен модуль zstandard.")
        manifest = source.read_bytes()
        require(sha(manifest) == GOLDEN_SHA, "Не совпала контрольная сумма карты Golden.")
        plan = unpack(source.parent, manifest)
        require(all(p.is_file() for p in plan.parts), "Отсутствуют части Golden. Распакуйте весь комплект.")
        return plan
    link = pointer(work, source)
    if not link.is_file():
        return None
    require(packed.available(), "Для готового комплекта нужен модуль zstandard.")
    name, expected = link.read_text(encoding="ascii").split()
    require(name.startswith("o1-build-") and Path(name).name == name, "Ошибка пути комплекта.")
    root = link.parent / name
    manifest = (root / "manifest.json").read_bytes()
    require(sha(manifest) == expected, "Карта IMG повреждена. Подготовьте IMG заново.")
    before = stamp(source)
    require(json.loads(manifest)["source"] == before, "IMG изменился. Нажмите «Подготовить IMG».")
    plan = unpack(root, manifest)
    with source.open("rb") as src:
        require(image.sector(src) == plan.sector, "Разметка IMG изменилась.")
    return plan


def load(source: Path, work: Path, check) -> Plan | None:
    plan = inspect(source, work)
    if plan is not None:
        verify(plan, check, lambda _: None)
        require(inspect(source, work) == plan, "IMG изменился во время проверки.")
    return plan
