"""Check transferred SW64 assets before the unified latest release can run."""

import argparse
import hashlib
import re
from pathlib import Path

from sw64_support import DEB_ARCH, RPM_ARCH, TARGET


def verify(root: Path, mainline: str, stable: str) -> None:
    """Require exactly three standard packages and valid checksums for each line."""
    for line, version in (("mainline", mainline), ("stable", stable)):
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
            raise ValueError("Invalid Nginx version: " + version)
        folder = root / ("nginx-linux-" + line + "-" + TARGET["name"])
        packages = {
            "nginx-" + version + "-1." + RPM_ARCH + ".rpm",
            "nginx_" + version + "-1_" + DEB_ARCH + ".deb",
            "nginx-" + version + "-linux-" + TARGET["name"] + ".tar.gz",
        }
        actual = {entry.name for entry in folder.iterdir()}
        if actual != packages | {"SHA256SUMS"}:
            raise ValueError("Unexpected latest asset set: " + line + " " + repr(sorted(actual)))
        if any(entry.is_symlink() or not entry.is_file() for entry in folder.iterdir()):
            raise ValueError("Latest assets must be regular files")
        recorded = {}
        for entry in (folder / "SHA256SUMS").read_text(encoding="ascii").splitlines():
            match = re.fullmatch(r"([0-9a-f]{64})  ([^/\\]+)", entry)
            if match is None or match[2] not in packages or match[2] in recorded:
                raise ValueError("Invalid latest checksum entry: " + entry)
            recorded[match[2]] = match[1]
        if set(recorded) != packages:
            raise ValueError("Incomplete latest checksums: " + line)
        for name, expected in recorded.items():
            path = folder / name
            if (
                path.stat().st_size == 0
                or hashlib.sha256(path.read_bytes()).hexdigest() != expected
            ):
                raise ValueError("Latest checksum mismatch: " + name)
        print("LATEST ASSETS PASS:", line, version, "uos-glibc234", sorted(packages))


def main() -> None:
    """Validate packages downloaded by the reusable release preparation workflow."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mainline", required=True)
    parser.add_argument("--stable", required=True)
    args = parser.parse_args()
    verify(args.root, args.mainline, args.stable)


if __name__ == "__main__":
    main()
