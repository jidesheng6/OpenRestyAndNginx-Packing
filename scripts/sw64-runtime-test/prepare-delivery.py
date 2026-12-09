"""Create explicit, separate download bundles after all build checks succeed."""

import argparse
import hashlib
import shutil
from pathlib import Path
from typing import Any

PROFILES = {"uos-glibc234", "kylin-glibc228"}
GROUPS = {
    "nginx": [
        "nginx-sw64-smoke-1.31.10-1.sw_64.rpm",
        "nginx-sw64-smoke-portable.tar.gz",
        "nginx-sw64-smoke-portable.zip",
    ],
    "toolchain-test": [
        "sw64-toolchain-smoke-0.1.0-1.sw_64.rpm",
        "sw64-toolchain-smoke-portable.tar.gz",
        "sw64-toolchain-smoke-portable.zip",
    ],
    "sdk": ["sw64-public-gcc12-linux-x86_64.tar.gz"],
    "sources": ["sw64-toolchain-source-inputs.tar.gz"],
    "diagnostics": [
        "build.log",
        "host-smoke.txt",
        "nginx-auto-config.h",
        "nginx-autoconf.log",
        "nginx-readelf.txt",
        "nginx-runtime-deps.json",
        "toolchain-runtime-deps.json",
        "toolchain-smoke-readelf.txt",
        "nginx-sw64-smoke-package-check.json",
        "sw64-toolchain-smoke-package-check.json",
        "BUILD-MANIFEST.json",
        "SOURCE-MANIFEST.json",
        "SOURCE-VERIFICATION.json",
        "TARGET-PROFILE.txt",
        "VALIDATION-STATUS.txt",
    ],
}
DELIVERY_NAMES = {
    "nginx-sw64-smoke-1.31.10-1.sw_64.rpm": "nginx-1.31.10-1.sw_64.rpm",
    "nginx-sw64-smoke-portable.tar.gz": "nginx-1.31.10-linux-sw64.tar.gz",
    "nginx-sw64-smoke-portable.zip": "nginx-1.31.10-linux-sw64.zip",
}


def digest(p: Any) -> str:
    """Compute a SHA256 digest without altering the source file."""
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def prepare(raw: Any, destination: Path, profile: str) -> Any:
    """Validate all inputs before producing separated delivery bundles."""
    if profile not in PROFILES:
        raise ValueError("Unknown profile")
    if destination.exists():
        raise ValueError("Delivery directory must be fresh: " + str(destination))
    status = (raw / "VALIDATION-STATUS.txt").read_text()
    if "PASS" not in status or "FAILED" in status or "IN PROGRESS" in status:
        raise ValueError("Incomplete build cannot produce delivery bundles")
    checks = {}
    for line in (raw / "SHA256SUMS").read_text().splitlines():
        sha, name = line.split(None, 1)
        name = name.lstrip("*")
        if name.startswith("./"):
            name = name[2:]
        if Path(name).name != name:
            raise ValueError("Unexpected checksum path")
        checks[name] = sha
    for group, names in GROUPS.items():
        delivered = [DELIVERY_NAMES.get(name, name) for name in names]
        if len(set(delivered)) != len(delivered) or any(
            (Path(name).name != name for name in delivered)
        ):
            raise ValueError("Unsafe or duplicate delivery filename: " + group)
        for name in names:
            p = raw / name
            if not p.is_file():
                raise ValueError("Missing required build result: " + name)
            if group != "diagnostics" and (name not in checks or digest(p) != checks[name]):
                raise ValueError("Missing/invalid build checksum: " + name)
    for group, names in GROUPS.items():
        folder = destination / group
        folder.mkdir(parents=True)
        for name in names:
            shutil.copyfile(raw / name, folder / DELIVERY_NAMES.get(name, name))
        items = sorted((p for p in folder.iterdir() if p.is_file()))
        (folder / "SHA256SUMS").write_text(
            "".join((digest(p) + "  " + p.name + "\n" for p in items))
        )
    print(
        "DELIVERY PASS:", profile, "separate nginx / toolchain-test / sdk / sources / diagnostics"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--raw", required=True)
    p.add_argument("--destination", required=True)
    p.add_argument("--profile", required=True)
    a = p.parse_args()
    prepare(Path(a.raw), Path(a.destination), a.profile)
