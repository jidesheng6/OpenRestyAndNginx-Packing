"""Shared SW64 identifiers and ELF validation for build and target tools."""

import json
import re
import struct
from pathlib import Path
from typing import Optional

TARGET = json.loads(Path(__file__).with_name("target.json").read_text(encoding="utf-8"))
RPM_ARCH = TARGET["rpm_arch"]
DEB_ARCH = TARGET["deb_arch"]
TRIPLET = TARGET["triplet"]
PROFILES = {name: entry["loader"] for name, entry in TARGET["profiles"].items()}


def nginx_packages(version: str, channel: str) -> dict:
    """Return distinct release file names for an explicitly selected product line."""
    if channel not in ("mainline", "stable"):
        raise ValueError("NGINX_CHANNEL must be mainline or stable")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid Nginx version: " + version)
    prefix = "nginx-" + channel + "-" + version
    return {
        "rpm": prefix + "-1." + RPM_ARCH + ".rpm",
        "deb": prefix + "-1_" + DEB_ARCH + ".deb",
        "tar": prefix + "-linux-" + TARGET["name"] + ".tar.gz",
    }


def check_elf(path: Path, loader: Optional[str], profile: Optional[str] = None) -> None:
    """Reject wrong architectures, interpreters and excessive symbol versions."""
    data = path.read_bytes()
    if len(data) < 64 or data[:6] != b"\x7fELF\x02\x01":
        raise ValueError("Expected ELF64 little-endian: " + str(path))
    if struct.unpack_from("<H", data, 18)[0] != TARGET["elf_machine"]:
        raise ValueError("Expected SW64 ELF: " + str(path))
    offset = struct.unpack_from("<Q", data, 32)[0]
    size, count = struct.unpack_from("<HH", data, 54)
    if size < 56 or offset + size * count > len(data):
        raise ValueError("Invalid ELF program headers")
    loaders = []
    for index in range(count):
        header = struct.unpack_from("<IIQQQQQQ", data, offset + index * size)
        if header[0] == 3:
            start, length = (header[2], header[5])
            if start + length > len(data):
                raise ValueError("Invalid ELF interpreter range")
            loaders.append(data[start : start + length].rstrip(b"\x00"))
    expected = [] if loader is None else [loader.encode()]
    if loaders != expected:
        raise ValueError("Profile/loader mismatch: " + repr(loaders))
    if profile is not None:
        maximum = tuple(TARGET["profiles"][profile]["glibc"])
        versions = [
            tuple(map(int, value.split(b".")))
            for value in re.findall(b"GLIBC_([0-9]+\\.[0-9]+(?:\\.[0-9]+)?)", data)
        ]
        if any((version > maximum for version in versions)):
            raise ValueError("GLIBC symbol version exceeds profile: " + repr(versions))


def shell_values() -> str:
    """Return fixed, shell-safe architecture values for build recipes."""
    return "\n".join(
        (
            "export {}='{}'".format(key, value)
            for key, value in {
                "SW64_NAME": TARGET["name"],
                "SW64_RPM_ARCH": RPM_ARCH,
                "SW64_DEB_ARCH": DEB_ARCH,
                "SW64_TARGET": TRIPLET,
            }.items()
        )
    )


if __name__ == "__main__":
    print(shell_values())
