"""Validate target ELF files using the shared SW64 architecture contract."""

import argparse
import os
from pathlib import Path

from sw64_support import PROFILES, check_elf


def main() -> None:
    """Validate all supplied binaries for the selected target profile."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+")
    args = parser.parse_args()
    profile = os.environ.get("TARGET_PROFILE", "uos-glibc234")
    if profile not in PROFILES:
        raise ValueError("Unknown target profile")
    for name in args.files:
        path = Path(name)
        check_elf(path, None if path.suffix == ".so" else PROFILES[profile], profile)
        print("ELF PASS:", path.name, profile)


if __name__ == "__main__":
    main()
