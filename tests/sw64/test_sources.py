"""Source provenance and optimized-mode validation regression tests."""

import ast
import gzip
import hashlib
import importlib.util
import json
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fixtures import elf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/sw64-toolchain"))
import repository_metadata as metadata


class Checks(unittest.TestCase):
    def setUp(self):
        self.root = ROOT / ".test-output" / ("sources-" + uuid.uuid4().hex)
        self.root.mkdir(parents=True)

    def test_metadata_digest_chain_and_rpm_mismatch(self):
        payload = b"locked rpm bytes"
        sha = hashlib.sha256(payload).hexdigest()
        primary = gzip.compress(
            (
                """<metadata xmlns="http://linux.duke.edu/metadata/common">
<package><location href="Packages/fixture.rpm"/><checksum type="sha256">%s</checksum></package>
</metadata>"""
                % sha
            ).encode()
        )
        checksum = hashlib.sha256(primary).hexdigest()
        repomd = (
            """<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="primary">
<location href="repodata/primary.xml.gz"/><checksum type="sha256">%s</checksum>
</data></repomd>"""
            % checksum
        ).encode()
        entries = [{"name": "fixture.rpm", "sha256": sha}]

        def download(url, destination):
            destination.write_bytes(repomd if url.endswith("repomd.xml") else primary)

        with patch.object(metadata, "download", side_effect=download):
            result = metadata.verify_repository("uos-glibc234", entries, self.root)
            self.assertEqual(result["rpm_checksums"], "PASS")
            self.assertEqual(result["publisher_gpg_signature"], "NOT VERIFIED")
            entries[0]["sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "disagrees"):
                metadata.verify_repository("uos-glibc234", entries, self.root)

    def test_missing_repository_package_and_metadata_corruption(self):
        primary = self.root / "primary.xml.gz"
        primary.write_bytes(
            gzip.compress(b'<metadata xmlns="http://linux.duke.edu/metadata/common"/>')
        )
        with self.assertRaisesRegex(ValueError, "missing"):
            metadata.verify_primary(primary, [{"name": "absent.rpm", "sha256": "0" * 64}])
        with self.assertRaisesRegex(ValueError, "no primary"):
            metadata.primary_info(b'<repomd xmlns="http://linux.duke.edu/metadata/repo"/>')

    def test_source_classification_does_not_claim_uos_verification(self):
        entries = json.loads((ROOT / "scripts/sw64-toolchain/sources.lock.json").read_text())
        for entry in entries:
            provenance = entry["provenance"]
            self.assertEqual(provenance["integrity"], "sha256-pinned")
            if entry["name"].endswith(".rpm"):
                self.assertEqual(provenance["source"], "uos-repository")
                self.assertEqual(provenance["repository_metadata"], "verified")
            else:
                self.assertEqual(provenance["repository_metadata"], "not-applicable")

    def test_python_optimized_mode_keeps_elf_rejection(self):
        binary = self.root / "nginx"
        binary.write_bytes(elf("/lib/ld-linux-sw-64.so.2"))
        command = [
            sys.executable,
            "-O",
            str(ROOT / "scripts/sw64-common/verify-elf.py"),
            str(binary),
        ]
        self.assertEqual(subprocess.run(command, capture_output=True).returncode, 0)
        binary.write_bytes(b"corrupt executable")
        self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)

    def test_no_production_python_assertions_or_untyped_functions(self):
        for directory in (ROOT / "scripts").glob("sw64-*"):
            for path in directory.glob("*.py"):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                self.assertFalse(
                    any(isinstance(node, ast.Assert) for node in ast.walk(tree)), str(path)
                )
                for node in ast.walk(tree):
                    if isinstance(node, ast.FunctionDef):
                        self.assertIsNotNone(node.returns, (path, node.name))
                        self.assertIsNotNone(ast.get_docstring(node), (path, node.name))

    def test_all_command_entry_points_offer_help(self):
        scripts = [
            "sw64-common/verify-elf.py",
            "sw64-common/render-nfpm.py",
            "sw64-common/verify-latest.py",
            "sw64-toolchain/fetch-sources.py",
            "sw64-toolchain/verify-release.py",
            "sw64-runtime-test/fetch-inputs.py",
            "sw64-runtime-test/audit-rpm.py",
            "sw64-runtime-test/patch-nginx-cross.py",
            "sw64-runtime-test/pack-and-verify.py",
            "sw64-runtime-test/check-runtime-deps.py",
            "sw64-runtime-test/prepare-delivery.py",
            "sw64-runtime-test/test-both-profiles.py",
            "sw64-runtime-test/test-rpm-profiles.py",
            "sw64-runtime-test/test-mainline-portable.py",
        ]
        for name in scripts:
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / name), "--help"], capture_output=True
            )
            self.assertEqual(result.returncode, 0, (name, result.stderr.decode(errors="replace")))
            self.assertIn(b"usage:", result.stdout)

    def test_bundle_patch_checksum_rejection(self):
        path = ROOT / "scripts/sw64-toolchain/fetch-sources.py"
        spec = importlib.util.spec_from_file_location("sources", path)
        sources = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sources)
        entry = {"name": "fixture.patch", "sha256": "0" * 64}
        (self.root / "patches").mkdir()
        (self.root / "patches/fixture.patch").write_text("tampered")
        cache = self.root / "cache"
        cache.mkdir()
        with patch.object(sources, "HERE", self.root), patch.object(sources, "DEST", cache):
            with self.assertRaisesRegex(ValueError, "patch mismatch"):
                sources.fetch(entry)

    def test_shared_build_call_sites_resolve(self):
        common = ROOT / "scripts/sw64-common"
        self.assertTrue((common / "verify-elf.py").is_file())
        self.assertTrue((common / "sw64-cc").is_file())
        for directory in (ROOT / "scripts/sw64-toolchain", ROOT / "scripts/sw64-runtime-test"):
            self.assertFalse((directory / "verify-elf.py").exists())
            self.assertFalse((directory / "sw64-cc").exists())
        for directory in (ROOT / "scripts/sw64-toolchain", ROOT / "scripts/sw64-runtime-test"):
            for path in directory.glob("*.sh"):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn('"$WORK_ROOT/verify-elf.py"', text)
                self.assertNotIn("scripts/sw64-runtime-test/verify-elf.py", text)
        text = (ROOT / "scripts/build-nginx.sh").read_text(encoding="utf-8")
        self.assertIn('"$SCRIPT_DIR/sw64-common/verify-elf.py"', text)
        self.assertNotIn('"$SCRIPT_DIR/sw64-runtime-test/verify-elf.py"', text)

    def test_nfpm_architecture_fields_render_before_packaging(self):
        template = ROOT / "packaging/linux/nfpm-nginx-sw64.yaml"
        rendered = self.root / "nfpm.yaml"
        command = [
            sys.executable,
            str(ROOT / "scripts/sw64-common/render-nfpm.py"),
            str(template),
            str(rendered),
        ]
        subprocess.run(command, check=True)
        text = rendered.read_text(encoding="utf-8")
        self.assertIn("deb:\n  arch: sw64", text)
        self.assertIn("rpm:\n  arch: sw_64", text)
        self.assertIn("${VERSION}", text)
        self.assertIn("${PKG_ROOT}", text)
        broken = self.root / "broken.yaml"
        broken.write_text("rpm: {}", encoding="utf-8")
        command[-2] = str(broken)
        self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
        builder = (ROOT / "scripts/build-nginx.sh").read_text(encoding="utf-8")
        self.assertIn('"$SCRIPT_DIR/sw64-common/render-nfpm.py"', builder)


if __name__ == "__main__":
    unittest.main()
