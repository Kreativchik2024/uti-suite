"""File references for O1. A reference never contains firmware bytes or PC paths."""

import base64
import gzip
import hashlib
import io
import json
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import core, image
from .image import require, sha

GOLDEN_FILES = "UNCONFIGURED-IMAGE-DIGEST"
GOLDEN_MBR = "UNCONFIGURED-IMAGE-DIGEST"
GOLDEN_DATA = "UNCONFIGURED-IMAGE-DIGEST"
ROOTS = ("/usr/bin", "/usr/sbin", "/usr/lib", "/usr/libexec", "/usr/local",
         "/etc/systemd/system", "/opt", "/home/orangepi/tracker",
         "/home/orangepi/models_export", "/home/orangepi/cleaner")
HEX = re.compile("[0-9a-f]{64}")
MAX_JSON = 16 << 20


@dataclass(frozen=True)
class Reference:
    name: str
    mbr: str
    compressed: bytes

    @property
    def key(self):
        return sha(self.mbr.encode("ascii") + self.compressed)

    def rows(self):
        require(HEX.fullmatch(self.mbr) and len(self.compressed) <= 5 << 20, "Ошибка формата эталона.")
        with gzip.GzipFile(fileobj=io.BytesIO(self.compressed)) as stream:
            data = stream.read(MAX_JSON + 1)
        require(len(data) <= MAX_JSON, "Слишком большой эталон.")
        rows = json.loads(data)
        require(isinstance(rows, list) and 0 < len(rows) <= 100000, "Ошибка списка файлов.")
        paths = set()
        for path, link, digest in rows:
            require(path.startswith(("/boot/", "/usr/", "/opt/", "/etc/systemd/system/", "/home/orangepi/"))
                    and not set(path.split("/")[1:]).intersection({"", ".", ".."})
                    and not re.search(r"[\x00-\x1f]", path) and len(path.encode()) <= 1024
                    and path not in paths and type(link) is int and link in (0, 1) and HEX.fullmatch(digest),
                    "Ошибка пути или контрольной суммы в эталоне.")
            paths.add(path)
        require("/boot/Image" in paths and "/usr/bin/bash" in paths, "Неполный эталон O1.")
        return rows

    def payload(self):
        return dict(fingerprint=self.key, name=self.name, mbr=self.mbr,
                    checks=base64.b64encode(self.compressed).decode("ascii"))


def decode(item, key):
    ref = Reference(item["name"], item["mbr"], base64.b64decode(item["checks"], validate=True))
    require(ref.key == key, "Контрольная сумма эталона не совпала.")
    return ref


def golden():
    raw = Path(__file__).with_name("golden.json.gz").read_bytes()
    require(sha(raw) == GOLDEN_FILES, "Повреждён встроенный эталон Golden.")
    return Reference("Golden.o1", GOLDEN_MBR, raw)


def for_plan(source, plan):
    if plan.checks:
        raw = (plan.parts[0].parent / "checks.json.gz").read_bytes()
        require(sha(raw) == plan.checks, "Повреждён эталон IMG. Подготовьте IMG заново.")
        return Reference(source.name[:160], sha(plan.sector), raw)
    if plan.digest == GOLDEN_DATA and sha(plan.sector) == GOLDEN_MBR:
        return golden()
    raise core.FlashError("В старом комплекте нет эталона. Нажмите «Подготовить IMG».")


def folder():
    return Path(core.BASE_DIR) / "references"


def save(ref):
    root = folder()
    root.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        file = Path(tmp) / "reference"
        file.write_text(json.dumps(ref.payload()), encoding="utf-8")
        os.replace(file, root / (ref.key + ".json"))


def cached(key):
    require(HEX.fullmatch(key), "Некорректный номер эталона.")
    return decode(json.loads((folder() / (key + ".json")).read_bytes()), key)


def generate(source, root, check, progress):
    """Scan the repaired ext4 copy before deletion and the complete FAT32 partition."""
    from dissect.extfs import ExtFS
    from dissect.fat import FATFS
    from dissect.util.stream import RangeStream

    entries = []

    def add(path, node, link=False):
        check()
        if link:
            digest = sha(node.link.encode())
        else:
            h = hashlib.sha256()
            with node.open() as stream:
                while block := stream.read(image.MIB):
                    check()
                    h.update(block)
            digest = h.hexdigest()
        entries.append((path, int(link), digest))
        if len(entries) % 512 == 0:
            progress(f"Эталон SHA-256 · {len(entries)} файлов", 75 + min(12, len(entries) / 4000))

    def boot(node, prefix):
        for item in node.iterdir():
            if item.name in (".", "..", "System Volume Information"):
                continue
            path = prefix + "/" + item.name
            if item.is_directory():
                boot(item, path)
            else:
                add(path, item)

    def walk(node, path):
        if stat.S_ISDIR(node.filetype):
            check()
            for name, child in node.listdir().items():
                if name not in (".", "..", "__pycache__", ".git", ".cache", "logs", "tmp"):
                    walk(child, path + "/" + name)
        elif stat.S_ISLNK(node.filetype):
            add(path, node, True)
        elif stat.S_ISREG(node.filetype) and not path.endswith(
                (".pyc", ".log", ".lock", ".pid", ".db", ".sqlite", ".key", ".pem")):
            add(path, node)

    progress("Создание эталона IMG", 75)
    with source.open("rb") as src, root.open("rb") as ext:
        boot(FATFS(RangeStream(src, image.BOOT, image.ROOT - image.BOOT)).get("/"), "/boot")
        fs = ExtFS(ext)
        for path in ROOTS:
            check()
            try:
                node = fs.get(path)
            except FileNotFoundError:
                continue
            walk(node, path)
    check()
    return gzip.compress(json.dumps(sorted(entries), separators=(",", ":")).encode(), mtime=0)
