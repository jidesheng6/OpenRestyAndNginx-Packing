"""SW64 check runtime deps build and validation helpers."""

import argparse
import json
import os
import re
import subprocess
from pathlib import Path


def main() -> None:
    """Parse command arguments and execute the requested validation."""
    p = argparse.ArgumentParser()
    p.add_argument("--sysroot", required=True)
    p.add_argument("--readelf", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("files", nargs="+")
    a = p.parse_args()
    root = Path(a.sysroot).resolve()
    allowed = {
        "libc.so.6": "glibc",
        "libm.so.6": "glibc",
        "libdl.so.2": "glibc",
        "libpthread.so.0": "glibc",
        "librt.so.1": "glibc",
        "libresolv.so.2": "glibc",
        "libgcc_s.so.1": "libgcc",
        "libcrypt.so.1": "libxcrypt",
        "ld-linux-sw-64.so.2": "glibc",
    }
    profile = os.environ.get("TARGET_PROFILE", "uos-glibc234")
    if profile == "kylin-glibc228":
        for old, new in [
            ("libc.so.6", "libc.so.6.1"),
            ("libm.so.6", "libm.so.6.1"),
            ("libdl.so.2", "libdl.so.2.1"),
            ("libresolv.so.2", "libresolv.so.2.1"),
            ("ld-linux-sw-64.so.2", "ld-linux.so.2"),
        ]:
            allowed[new] = allowed.pop(old)
    elif profile != "uos-glibc234":
        raise ValueError("Unknown target profile")
    pending = [Path(f) for f in a.files]
    seen = set()
    report = {}
    while pending:
        f = pending.pop()
        if str(f) in seen:
            continue
        seen.add(str(f))
        output = subprocess.check_output([a.readelf, "-d", str(f)], universal_newlines=True)
        needed = re.findall("\\(NEEDED\\).*?\\[([^\\]]+)\\]", output)
        report[str(f)] = needed
        for name in needed:
            if name not in allowed:
                raise ValueError("Unaccounted runtime dependency: " + name)
            candidates = [
                root / folder / name for folder in ["lib", "lib64", "usr/lib", "usr/lib64"]
            ]
            found = next((c.resolve() for c in candidates if c.is_file()), None)
            if found is None or root not in found.parents:
                raise ValueError("Missing dependency in UOS sysroot: " + name)
            pending.append(found)
    Path(a.out).write_text(json.dumps(report, indent=2))
    print(
        "TARGET RUNTIME DEPENDENCIES PASS: all DT_NEEDED libraries resolved in locked UOS sysroot"
    )


if __name__ == "__main__":
    main()
