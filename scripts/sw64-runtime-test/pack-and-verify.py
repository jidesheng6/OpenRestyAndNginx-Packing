"""Package portable archives and compare all RPM/archive bytes with staged files."""

import argparse
import gzip
import json
import stat
import struct
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Tuple


def header(data: bytes, offset: int) -> int:
    """Parse an RPM header and return the following section offset."""
    if data[offset : offset + 3] != b"\x8e\xad\xe8":
        raise ValueError("Invalid RPM header")
    count, size = struct.unpack_from(">II", data, offset + 8)
    start = offset + 16 + 16 * count
    if start + size > len(data):
        raise ValueError("Truncated RPM header")
    return start + size


def rpm_files(path: Path) -> Dict[str, Any]:
    """Read regular files and permissions from a pinned gzip RPM payload."""
    data = path.read_bytes()
    sig_end = header(data, 96)
    payload = header(data, (sig_end + 7) // 8 * 8)
    data = gzip.decompress(data[payload:])
    files = {}
    offset = 0
    while True:
        if data[offset : offset + 6] not in (b"070701", b"070702"):
            raise ValueError("Invalid CPIO")
        fields = [int(data[offset + 6 + i * 8 : offset + 14 + i * 8], 16) for i in range(13)]
        mode, size, nlen = (fields[1], fields[6], fields[11])
        name = data[offset + 110 : offset + 110 + nlen - 1].decode()
        offset = (offset + 110 + nlen + 3) // 4 * 4
        if name == "TRAILER!!!":
            break
        if name.startswith("./"):
            name = name[2:]
        if name in files:
            raise ValueError("Duplicate RPM file: " + name)
        if stat.S_ISREG(mode):
            files[name] = (data[offset : offset + size], stat.S_IMODE(mode))
        elif not stat.S_ISDIR(mode):
            raise ValueError("Unexpected RPM file type: " + name)
        offset = (offset + size + 3) // 4 * 4
    return files


def safe(name: str) -> None:
    """Reject absolute paths, traversal and platform-specific separators."""
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or "\\" in name:
        raise ValueError("Unsafe archive path: " + name)


def verify_tar(path: Path, expected: Dict[str, Tuple[bytes, int]]) -> None:
    """Compare portable tar content and modes against the staged files."""
    found = {}
    with tarfile.open(str(path), "r:gz") as t:
        for m in t:
            safe(m.name)
            if m.isdir():
                continue
            if not m.isfile() or m.name in found:
                raise ValueError("Unexpected tar entry: " + m.name)
            found[m.name] = (t.extractfile(m).read(), m.mode)
    if found != expected:
        raise ValueError("tar payload or permissions differ from stage")


def verify_zip(path: Path, expected: Dict[str, Tuple[bytes, int]]) -> None:
    """Compare ZIP content, permissions and CRC against staged files."""
    found = {}
    with zipfile.ZipFile(str(path)) as z:
        if z.testzip() is not None:
            raise ValueError("ZIP CRC failure")
        for m in z.infolist():
            safe(m.filename)
            if m.is_dir():
                continue
            if m.filename in found:
                raise ValueError("Duplicate ZIP file")
            mode = m.external_attr >> 16 & 4095
            found[m.filename] = (z.read(m), mode)
    if found != expected:
        raise ValueError("ZIP payload or permissions differ from stage")


def run(stage: Path, name: str, rpm: Path, out: Path) -> Dict[str, Any]:
    """Execute the requested package or process operation with error propagation."""
    if name not in ("nginx-sw64-smoke", "sw64-toolchain-smoke"):
        raise ValueError("Unknown package")
    entries = {}
    for p in sorted(stage.rglob("*")):
        if p.is_symlink():
            raise ValueError("Unexpected staged symlink")
        if p.is_file():
            rel = p.relative_to(stage).as_posix()
            safe(rel)
            entries[rel] = (p.read_bytes(), stat.S_IMODE(p.stat().st_mode))
    if not entries:
        raise ValueError("Empty stage")
    expected_rpm = {"opt/" + name + "/" + k: v for k, v in entries.items()}
    if rpm_files(rpm) != expected_rpm:
        raise ValueError("RPM bytes/permissions differ from stage")
    prefix = name + "/" if name == "nginx-sw64-smoke" else ""
    portable = {prefix + k: v for k, v in entries.items()}
    tarpath = out / (name + "-portable.tar.gz")
    zippath = out / (name + "-portable.zip")
    with tarfile.open(str(tarpath), "w:gz") as t:
        for rel in entries:
            t.add(str(stage / rel), arcname=prefix + rel, recursive=False)
    with zipfile.ZipFile(str(zippath), "w", compression=zipfile.ZIP_DEFLATED) as z:
        for rel, (data, mode) in entries.items():
            zi = zipfile.ZipInfo(prefix + rel)
            zi.create_system = 3
            zi.external_attr = (stat.S_IFREG | mode) << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, data)
    verify_tar(tarpath, portable)
    verify_zip(zippath, portable)
    result = {
        "name": name,
        "RPM_tar_ZIP_payload_and_permissions": "PASS",
        "regular_files": len(entries),
        "archive_paths": "PASS",
    }
    (out / (name + "-package-check.json")).write_text(json.dumps(result, indent=2))
    print("PACKAGE ROUNDTRIP PASS:", name, "RPM, tar.gz, ZIP; files =", len(entries))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--rpm", required=True)
    parser.add_argument("--out", required=True)
    a = parser.parse_args()
    run(Path(a.stage), a.name, Path(a.rpm), Path(a.out))
