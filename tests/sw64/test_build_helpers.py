"""Execute delivery preparation, package roundtrips and RPM/dependency audits."""

import hashlib
import importlib.util
import json
import os
import stat
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fixtures import regular_rpm

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    """Load a build helper with no import-time command execution."""
    path = ROOT / "scripts/sw64-runtime-test" / (name + ".py")
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Checks(unittest.TestCase):
    def setUp(self):
        self.root = ROOT / ".test-output" / ("helpers-" + uuid.uuid4().hex)
        self.root.mkdir(parents=True)

    def test_prepare_delivery_and_negative_gates(self):
        module = load("prepare-delivery")
        raw = self.root / "raw"
        raw.mkdir()
        checksums = []
        for names in module.GROUPS.values():
            for name in names:
                data = name.encode()
                (raw / name).write_bytes(data)
                checksums.append(hashlib.sha256(data).hexdigest() + "  " + name + "\n")
        (raw / "VALIDATION-STATUS.txt").write_text("PASS")
        (raw / "SHA256SUMS").write_text("".join(checksums))
        destination = self.root / "delivery"
        module.prepare(raw, destination, "uos-glibc234")
        self.assertEqual(
            {p.name for p in (destination / "nginx").iterdir()},
            {
                "nginx-1.31.10-1.sw_64.rpm",
                "nginx-1.31.10-linux-sw64.tar.gz",
                "nginx-1.31.10-linux-sw64.zip",
                "SHA256SUMS",
            },
        )
        original = raw / module.GROUPS["nginx"][0]
        original.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            module.prepare(raw, self.root / "corrupt", "uos-glibc234")
        self.assertFalse((self.root / "corrupt").exists())
        (raw / "VALIDATION-STATUS.txt").write_text("FAILED")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            module.prepare(raw, self.root / "failed", "uos-glibc234")

    def test_real_portable_archive_roundtrip(self):
        module = load("pack-and-verify")
        stage = self.root / "stage"
        stage.mkdir()
        (stage / "payload").write_bytes(b"contents")
        mode = stat.S_IMODE((stage / "payload").stat().st_mode)
        rpm = self.root / "fixture.rpm"
        rpm.write_bytes(regular_rpm([("opt/sw64-toolchain-smoke/payload", b"contents", mode)]))
        report = module.run(stage, "sw64-toolchain-smoke", rpm, self.root)
        self.assertEqual(report["RPM_tar_ZIP_payload_and_permissions"], "PASS")
        (stage / "payload").write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "RPM bytes"):
            module.run(stage, "sw64-toolchain-smoke", rpm, self.root)

    def test_actual_audit_entry_point(self):
        module = load("audit-rpm")

        def query(args, **kwargs):
            if "-l" in args:
                return "/opt/sw64-toolchain-smoke/payload\n"
            if "--scripts" in args or "--triggers" in args:
                return ""
            fmt = args[args.index("--qf") + 1]
            return {
                "%{NAME}": "sw64-toolchain-smoke",
                "%{ARCH}": "sw_64",
                "[%{PROVIDENAME}\n]": "sw64-toolchain-smoke\n",
            }.get(fmt, "")

        with (
            patch.object(sys, "argv", ["audit", "fixture.rpm"]),
            patch.object(module.subprocess, "check_output", side_effect=query),
        ):
            module.main()
        with (
            patch.object(sys, "argv", ["audit", "fixture.rpm"]),
            patch.object(module.subprocess, "check_output", return_value="nginx"),
        ):
            with self.assertRaises(ValueError):
                module.main()

    def test_dependency_graph_resolution_and_escape(self):
        module = load("check-runtime-deps")
        root = self.root / "sysroot"
        (root / "lib").mkdir(parents=True)
        (root / "lib/libc.so.6").write_bytes(b"library")
        out = self.root / "deps.json"
        args = ["deps", "--sysroot", str(root), "--readelf", "readelf", "--out", str(out), "nginx"]
        with (
            patch.object(sys, "argv", args),
            patch.dict(os.environ, TARGET_PROFILE="uos-glibc234"),
            patch.object(
                module.subprocess, "check_output", side_effect=["(NEEDED) [libc.so.6]", ""]
            ),
        ):
            module.main()
        self.assertEqual(json.loads(out.read_text())["nginx"], ["libc.so.6"])
        with (
            patch.object(sys, "argv", args),
            patch.object(
                module.subprocess, "check_output", return_value="(NEEDED) [libunaccounted.so]"
            ),
        ):
            with self.assertRaisesRegex(ValueError, "Unaccounted"):
                module.main()


if __name__ == "__main__":
    unittest.main()
