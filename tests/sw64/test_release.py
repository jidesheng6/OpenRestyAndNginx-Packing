"""Test standard package readers and isolated feature validator behavior."""

import importlib.util
import io
import shutil
import tarfile
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from fixtures import rpm_fixture

repo = Path(__file__).resolve().parents[2]


def module(name, path):
    """Load a reviewed script without invoking its command entry point."""
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


verify = module("verify_release", repo / "scripts/sw64-toolchain/verify-release.py")
runtime = module("mainline_runtime", repo / "scripts/sw64-runtime-test/test-mainline-portable.py")
BASE = repo / ".test-output/mainline"
BASE.parent.mkdir(exist_ok=True)
BASE.mkdir(exist_ok=True)


class Checks(unittest.TestCase):
    def setUp(self):
        self.root = BASE / uuid.uuid4().hex
        self.root.mkdir()

    def test_cpio_symlink_semantics(self):
        path = self.root / "fixture.rpm"
        path.write_bytes(rpm_fixture())
        self.assertEqual(
            verify.rpm_entries(path)["usr/sbin/nginx"],
            ("link", "/usr/local/nginx/sbin/nginx", 0o777),
        )

    def test_channel_named_portable_extracted_from_artifact_zip(self):
        filename = "nginx-stable-1.30.8-linux-sw64.tar.gz"
        with zipfile.ZipFile(
            self.root / "nginx-packages-uos-glibc234-stable-run.zip", "w"
        ) as archive:
            archive.writestr(filename, b"archive")
            archive.writestr("SHA256SUMS", "manifest")
        temp = self.root / "temp"
        temp.mkdir()
        folder = runtime.portable.input_folder(
            self.root / "uos-glibc234/nginx",
            "uos-glibc234",
            "nginx",
            temp,
            archive_name=filename,
        )
        self.assertEqual((folder / filename).read_bytes(), b"archive")
        self.assertEqual({p.name for p in folder.iterdir()}, {filename, "SHA256SUMS"})

    def tar(self, content):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz") as t:
            for name, kind, data, mode in content:
                item = tarfile.TarInfo(name)
                item.mode = mode
                if kind == "link":
                    item.type = tarfile.SYMTYPE
                    item.linkname = data
                    t.addfile(item)
                else:
                    item.size = len(data)
                    t.addfile(item, io.BytesIO(data))
        return out.getvalue()

    def test_tar_symlink_payload_permissions_and_traversal(self):
        data = self.tar(
            [
                ("usr/sbin/nginx", "link", "/usr/local/nginx/sbin/nginx", 0o777),
                ("usr/local/nginx/conf/nginx.conf", "file", b"config", 0o644),
            ]
        )
        self.assertEqual(
            verify.tar_entries(data)["usr/sbin/nginx"],
            ("link", "/usr/local/nginx/sbin/nginx", 0o777),
        )
        with self.assertRaisesRegex(ValueError, "path"):
            verify.tar_entries(self.tar([("../escape", "file", b"x", 0o644)]))

    def test_deb_reads_data_payload(self):
        content = self.tar([("./usr/local/nginx/conf/nginx.conf", "file", b"config", 0o644)])

        def member(name, data):
            header = (
                name.ljust(16)
                + "0".ljust(12)
                + "0".ljust(6)
                + "0".ljust(6)
                + "100644".ljust(8)
                + str(len(data)).ljust(10)
                + "`\n"
            ).encode()
            return header + data + (b"\n" if len(data) % 2 else b"")

        path = self.root / "nginx.deb"
        path.write_bytes(
            b"!<arch>\n" + member("debian-binary", b"2.0\n") + member("data.tar.gz", content)
        )
        self.assertEqual(
            verify.deb_entries(path),
            {"usr/local/nginx/conf/nginx.conf": ("file", b"config", 0o644)},
        )

    def test_packaging_mismatch_fails_before_metadata_queries(self):
        build = self.root / "build"
        (build / "pkgroot").mkdir(parents=True)
        (build / "conf").mkdir()
        (build / "portable/nginx").mkdir(parents=True)
        with (
            patch.object(verify, "rpm_entries", return_value={"unexpected": ("file", b"x", 0o644)}),
            patch.object(verify.subprocess, "check_output") as command,
        ):
            with self.assertRaisesRegex(ValueError, "RPM payload"):
                verify.check(self.root, build, "1.31.10", "mainline")
            command.assert_not_called()

    def test_mainline_tar_selection_and_cleanup_on_failure(self):
        created = []
        parent = self.root

        class Temp:
            def __init__(self, **kw):
                self.path = parent / uuid.uuid4().hex
                self.path.mkdir()
                created.append(self.path)

            def __enter__(self):
                return str(self.path)

            def __exit__(self, *exc):
                shutil.rmtree(self.path)

        runner = Mock()
        with (
            patch.object(runtime.tempfile, "TemporaryDirectory", Temp),
            patch.object(runtime.portable, "Runner", return_value=runner),
            patch.object(runtime.portable, "input_folder", return_value=self.root),
            patch.object(
                runtime.portable, "verify_checksum", return_value=self.root / "archive"
            ) as checksum,
            patch.object(runtime.portable, "unpack_selected") as unpack,
            patch.object(runtime.portable, "verify_elf"),
            patch.object(runtime, "features", side_effect=RuntimeError("HTTPS failed")),
        ):
            r = runtime.check(self.root, "uos-glibc234", self.root, "1.31.10")
            self.assertEqual(r["status"], "FAIL")
            self.assertIn("HTTPS failed", r["reason"])
            self.assertEqual(checksum.call_args.args[1], "nginx-mainline-1.31.10-linux-sw64.tar.gz")
            self.assertEqual(unpack.call_args.args[2], {"nginx/sbin/nginx": "nginx"})
            runner.close.assert_called_once()
        self.assertTrue(all(not p.exists() for p in created))


if __name__ == "__main__":
    unittest.main(verbosity=2)
