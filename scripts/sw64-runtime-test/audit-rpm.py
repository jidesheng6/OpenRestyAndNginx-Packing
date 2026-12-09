"""SW64 audit rpm build and validation helpers."""

import argparse
import subprocess
import sys
from pathlib import Path

COMMON = Path(__file__).parent / "common"
if not COMMON.is_dir():
    COMMON = Path(__file__).resolve().parents[1] / "sw64-common"
sys.path.insert(0, str(COMMON))
from sw64_support import RPM_ARCH


def main() -> None:
    """Parse command arguments and execute the requested validation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package")
    args = parser.parse_args()

    def query(*flags: str) -> str:
        """Read package metadata without installing or modifying packages."""
        return subprocess.check_output(
            ["rpm", "-qp"] + list(flags) + [args.package], universal_newlines=True
        )

    name = query("--qf", "%{NAME}").strip()
    if name not in ("nginx-sw64-smoke", "sw64-toolchain-smoke"):
        raise ValueError(name)
    if query("--qf", "%{ARCH}").strip() != RPM_ARCH:
        raise ValueError("RPM architecture does not match the target contract")
    allowed = "/opt/" + name
    paths = query("-l").splitlines()
    if not (paths and all((p == allowed or p.startswith(allowed + "/") for p in paths))):
        raise ValueError(paths)
    for flag in ("--scripts", "--triggers"):
        hooks = query(flag).strip()
        if hooks:
            raise ValueError(("Package has transaction scripts/triggers", hooks))
    for tag in ["CONFLICTNAME", "OBSOLETENAME", "PROVIDENAME"]:
        vals = query("--qf", "[%{" + tag + "}\n]").splitlines()
        if tag == "PROVIDENAME":
            if not all((v == name or v.startswith(name + "(") for v in vals)):
                raise ValueError(vals)
        elif not (not vals or vals == ["(none)"]):
            raise ValueError(vals)
    print("RPM ISOLATION PASS:", name, "sw_64;", len(paths), "paths;", allowed)
    print(query("--qf", "%{NAME} %{VERSION}-%{RELEASE} %{ARCH}\n"))


if __name__ == "__main__":
    main()
