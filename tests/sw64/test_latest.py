"""Exercise the unified release gate with transferred and damaged artifact sets."""

import hashlib
import importlib.util
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/sw64-common"))
SPEC = importlib.util.spec_from_file_location(
    "latest_gate", ROOT / "scripts/sw64-common/verify-latest.py"
)
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)


class Checks(unittest.TestCase):
    def setUp(self):
        self.root = ROOT / ".test-output" / ("latest-" + uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        for line, version in (("mainline", "1.31.10"), ("stable", "1.30.8")):
            folder = self.root / ("nginx-linux-" + line + "-sw64")
            folder.mkdir()
            manifest = []
            for name in (
                "nginx-" + version + "-1.sw_64.rpm",
                "nginx_" + version + "-1_sw64.deb",
                "nginx-" + version + "-linux-sw64.tar.gz",
            ):
                payload = name.encode()
                (folder / name).write_bytes(payload)
                manifest.append(hashlib.sha256(payload).hexdigest() + "  " + name)
            (folder / "SHA256SUMS").write_text("\n".join(manifest) + "\n", encoding="ascii")

    def check(self):
        GATE.verify(self.root, "1.31.10", "1.30.8")

    def test_complete_transferred_assets(self):
        self.check()

    def test_missing_stable_package_stops_release(self):
        (self.root / "nginx-linux-stable-sw64/nginx-1.30.8-1.sw_64.rpm").unlink()
        with self.assertRaisesRegex(ValueError, "asset set"):
            self.check()

    def test_sdk_or_diagnostics_cannot_leak_into_release(self):
        (self.root / "nginx-linux-mainline-sw64/SDK.tar.gz").write_bytes(b"sdk")
        with self.assertRaisesRegex(ValueError, "asset set"):
            self.check()

    def test_transfer_corruption_stops_release(self):
        (self.root / "nginx-linux-mainline-sw64/nginx-1.31.10-1.sw_64.rpm").write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            self.check()

    def test_incomplete_or_duplicate_checksum_manifest(self):
        path = self.root / "nginx-linux-mainline-sw64/SHA256SUMS"
        lines = path.read_text().splitlines()
        path.write_text("\n".join(lines[:-1]) + "\n")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.check()
        path.write_text("\n".join(lines + [lines[0]]) + "\n")
        with self.assertRaisesRegex(ValueError, "Invalid"):
            self.check()


if __name__ == "__main__":
    unittest.main()
