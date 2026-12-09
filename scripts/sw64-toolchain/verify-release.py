"""Verify shared-builder RPM/DEB/tar payloads against the actual staged trees."""

import argparse
import gzip
import io
import os
import stat
import struct
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Any, Dict

COMMON = Path(__file__).resolve().parents[1] / "sw64-common"
sys.path.insert(0, str(COMMON))
from sw64_support import DEB_ARCH, RPM_ARCH, nginx_packages


def tree(root: Path) -> Dict[str, Any]:
    """Record staged regular files and symlink targets with permissions."""
    result = {}
    for p in root.rglob("*"):
        name = p.relative_to(root).as_posix()
        if p.is_symlink():
            result[name] = ("link", os.readlink(str(p)), 0o777)
        elif p.is_file():
            result[name] = ("file", p.read_bytes(), stat.S_IMODE(p.stat().st_mode))
        elif not p.is_dir():
            raise ValueError("Unexpected stage entry: " + name)
    return result


def tar_entries(data: bytes) -> Dict[str, Any]:
    """Parse safe tar payload entries and preserve target link semantics."""
    found = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tar:
        for m in tar:
            name = m.name[2:] if m.name.startswith("./") else m.name
            if m.isdir():
                continue
            if name.startswith("/") or ".." in Path(name).parts or name in found:
                raise ValueError("Unexpected tar path: " + name)
            if m.isfile():
                found[name] = ("file", tar.extractfile(m).read(), m.mode)
            elif m.issym():
                found[name] = ("link", m.linkname, 0o777)
            else:
                raise ValueError("Unexpected tar type")
    return found


def rpm_entries(path: Path) -> Dict[str, Any]:
    """Parse RPM CPIO payloads without invoking a package installation."""
    data = path.read_bytes()

    def header(offset: int) -> int:
        """Parse an RPM header and return the following section offset."""
        if data[offset : offset + 3] != b"\x8e\xad\xe8":
            raise ValueError("Invalid RPM header")
        count, length = struct.unpack_from(">II", data, offset + 8)
        return offset + 16 + 16 * count + length

    end = header(96)
    offset = header((end + 7) // 8 * 8)
    raw = gzip.decompress(data[offset:])
    offset = 0
    found = {}
    while True:
        if raw[offset : offset + 6] != b"070701":
            raise ValueError("Invalid RPM CPIO")
        fields = [int(raw[offset + 6 + i * 8 : offset + 14 + i * 8], 16) for i in range(13)]
        mode, size, length = (fields[1], fields[6], fields[11])
        name = raw[offset + 110 : offset + 110 + length - 1].decode()
        offset = (offset + 110 + length + 3) // 4 * 4
        if name == "TRAILER!!!":
            break
        name = name[2:] if name.startswith("./") else name
        payload = raw[offset : offset + size]
        if stat.S_ISREG(mode):
            found[name] = ("file", payload, stat.S_IMODE(mode))
        elif stat.S_ISLNK(mode):
            found[name] = ("link", payload.decode(), 0o777)
        elif not stat.S_ISDIR(mode):
            raise ValueError("Unexpected RPM CPIO type")
        offset = (offset + size + 3) // 4 * 4
    return found


def deb_entries(path: Path, section: str = "data.tar") -> Dict[str, Any]:
    """Read a data or control archive from a Debian package."""
    raw = path.read_bytes()
    if raw[:8] != b"!<arch>\n":
        raise ValueError("Invalid DEB archive")
    offset = 8
    while offset < len(raw):
        header = raw[offset : offset + 60]
        size = int(header[48:58])
        offset += 60
        if header[:16].decode().strip().rstrip("/").startswith(section):
            return tar_entries(raw[offset : offset + size])
        offset += size + size % 2
    raise ValueError("DEB archive missing: " + section)


def check(dist: Path, build: Path, version: str, channel: str) -> None:
    """Validate one standard package profile and clean up its owned runtime."""
    names = nginx_packages(version, channel)
    rpm, deb, portable = (dist / names[kind] for kind in ("rpm", "deb", "tar"))
    expected = tree(build / "pkgroot")
    expected.update({"usr/local/nginx/conf/" + k: v for k, v in tree(build / "conf").items()})

    def compare(label: str, actual: Dict[str, Any]) -> None:
        """Reject differences in package paths, content, link targets or permissions."""
        if actual != expected:
            print(label, "missing:", sorted(set(expected) - set(actual)))
            print(label, "extra:", sorted(set(actual) - set(expected)))
            for name in sorted(set(actual) & set(expected)):
                if actual[name] != expected[name]:
                    a, e = (actual[name], expected[name])
                    print(
                        label,
                        name,
                        "actual type/mode/size:",
                        a[0],
                        oct(a[2]),
                        len(a[1]),
                        "expected:",
                        e[0],
                        oct(e[2]),
                        len(e[1]),
                    )
            raise ValueError(label + " payload/permissions differ from stage")

    compare("RPM", rpm_entries(rpm))
    compare("DEB", deb_entries(deb))
    if not tar_entries(portable.read_bytes()) == {
        "nginx/" + k: v for k, v in tree(build / "portable/nginx").items()
    }:
        raise ValueError("Portable payload differs from stage")

    def query(fmt: str) -> str:
        """Read package metadata without installing or modifying packages."""
        return subprocess.check_output(
            ["rpm", "-qp", "--qf", fmt, str(rpm)], universal_newlines=True
        )

    identity = query("%{NAME}|%{VERSION}|%{RELEASE}|%{ARCH}")
    expected_identity = "nginx|" + version + "|1|" + RPM_ARCH
    if identity != expected_identity:
        raise ValueError(
            "RPM identity mismatch: " + repr(identity) + "; expected " + expected_identity
        )
    control = deb_entries(deb, "control.tar")["control"][1].decode()
    architecture = [line for line in control.splitlines() if line.startswith("Architecture:")]
    if architecture != ["Architecture: " + DEB_ARCH]:
        raise ValueError("DEB architecture mismatch: " + repr(architecture))
    config = dict(
        (line.split("\t") for line in query("[%{FILENAMES}\t%{FILEFLAGS}\n]").splitlines())
    )
    if not int(config["/usr/local/nginx/conf/nginx.conf"]) & 17 == 17:
        raise ValueError("Config preservation flags missing")
    if not any((x.startswith("/usr/lib/systemd/system/nginx.service") for x in config)):
        raise ValueError("Validation failed")
    print(
        "RELEASE PASS: shared mainline RPM/DEB/tar bytes, permissions, metadata and config preservation"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dist", required=True)
    p.add_argument("--build", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--channel", choices=["mainline", "stable"], required=True)
    a = p.parse_args()
    check(Path(a.dist), Path(a.build), a.version, a.channel)
