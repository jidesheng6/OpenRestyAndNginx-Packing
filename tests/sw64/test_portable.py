"""Behavior tests for checksums, safe extraction and owned process cleanup."""

import hashlib
import importlib.util
import io
import shutil
import signal
import subprocess
import tarfile
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from fixtures import elf

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/sw64-runtime-test/test-both-profiles.py"
spec = importlib.util.spec_from_file_location("dual", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
BASE = ROOT / ".test-output/portable"
BASE.parent.mkdir(exist_ok=True)
BASE.mkdir(exist_ok=True)


class Checks(unittest.TestCase):
    def setUp(self):
        self.root = BASE / ("case-" + uuid.uuid4().hex)
        self.root.mkdir()

    def test_checksum_rejects_modified_and_duplicate(self):
        data = b"fixture"
        (self.root / m.NGINX).write_bytes(data)
        entry = hashlib.sha256(data).hexdigest() + "  " + m.NGINX + "\n"
        (self.root / "SHA256SUMS").write_text(entry)
        self.assertEqual(m.verify_checksum(self.root, m.NGINX), self.root / m.NGINX)
        (self.root / m.NGINX).write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            m.verify_checksum(self.root, m.NGINX)
        (self.root / "SHA256SUMS").write_text(entry + entry)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            m.verify_checksum(self.root, m.NGINX)

    def test_archive_rejects_traversal_links_duplicates_missing(self):
        for i, (name, type_, duplicate) in enumerate(
            [
                ("../escape", tarfile.REGTYPE, False),
                ("link", tarfile.SYMTYPE, False),
                ("file", tarfile.REGTYPE, True),
                ("other", tarfile.REGTYPE, False),
            ]
        ):
            path = self.root / ("bad%d.tar.gz" % i)
            with tarfile.open(path, "w:gz") as t:
                for _ in range(2 if duplicate else 1):
                    info = tarfile.TarInfo(name)
                    info.type = type_
                    info.size = 1 if type_ == tarfile.REGTYPE else 0
                    t.addfile(info, io.BytesIO(b"x") if info.size else None)
            dest = self.root / ("dest%d" % i)
            dest.mkdir()
            with self.assertRaises(ValueError):
                m.unpack_selected(path, dest, {"file": "payload"})
        self.assertFalse((self.root.parent / "escape").exists())

    def test_profile_mismatch(self):
        binary = self.root / "nginx"
        binary.write_bytes(elf(m.PROFILES["uos-glibc234"]))
        m.verify_elf(binary, m.PROFILES["uos-glibc234"])
        with self.assertRaisesRegex(ValueError, "mismatch"):
            m.verify_elf(binary, m.PROFILES["kylin-glibc228"])

    def test_probe_allows_time_wait_but_checks_listening(self):
        probe = Mock()
        probe.getsockname.return_value = ("127.0.0.1", 41827)
        context = Mock()
        context.__enter__ = Mock(return_value=probe)
        context.__exit__ = Mock(return_value=False)
        with patch.object(m.socket, "socket", return_value=context):
            self.assertEqual(m.available_port(0), 41827)
        self.assertEqual(
            probe.method_calls[:3],
            [
                unittest.mock.call.setsockopt(m.socket.SOL_SOCKET, m.socket.SO_REUSEADDR, 1),
                unittest.mock.call.bind(("127.0.0.1", 0)),
                unittest.mock.call.listen(1),
            ],
        )
        probe.listen.side_effect = OSError("Address already in use")
        with (
            patch.object(m.socket, "socket", return_value=context),
            self.assertRaisesRegex(OSError, "already in use"),
        ):
            m.available_port(18081)

    def test_real_automatic_port(self):
        port = m.available_port(0)
        self.assertTrue(1024 <= port <= 65535)

    def test_real_cloud_artifact_zip_input(self):
        raw = self.root / "fixtures"
        raw.mkdir()
        for group, name in [("nginx", m.NGINX), ("toolchain-test", m.RUNTIME)]:
            folder = raw / group
            folder.mkdir()
            (folder / name).write_bytes(b"archive fixture")
            (folder / "SHA256SUMS").write_text(
                hashlib.sha256(b"archive fixture").hexdigest() + "  " + name + "\n"
            )
        for group, kind, prefix, filename in [
            ("nginx", "nginx", "nginx-packages-", m.NGINX),
            ("toolchain-test", "runtime", "runtime-test-packages-", m.RUNTIME),
        ]:
            path = self.root / (prefix + "uos-glibc234-123-1.zip")
            with zipfile.ZipFile(path, "w") as z:
                for p in (raw / group).iterdir():
                    z.write(p, p.name)
            temp = self.root / kind
            temp.mkdir()
            folder = m.input_folder(self.root / "uos-glibc234" / kind, "uos-glibc234", kind, temp)
            archive = m.verify_checksum(folder, filename)
            self.assertEqual(
                hashlib.sha256(archive.read_bytes()).digest(),
                hashlib.sha256((raw / group / filename).read_bytes()).digest(),
            )
            self.assertEqual({p.name for p in folder.iterdir()}, {filename, "SHA256SUMS"})
        shutil.copyfile(path, self.root / "runtime-test-packages-uos-glibc234-124-1.zip")
        with self.assertRaisesRegex(ValueError, "Expected one"):
            m.input_folder(
                self.root / "uos-glibc234" / "runtime", "uos-glibc234", "runtime", self.root
            )

    def test_timeout_kills_only_own_process_group(self):
        process = Mock()
        process.pid = 41021
        process.poll.side_effect = [None, 0]
        process.wait.side_effect = [subprocess.TimeoutExpired("fixture", 1), 0]
        with (
            patch.object(m.subprocess, "Popen", return_value=process) as popen,
            patch.object(m.os, "killpg", create=True) as kill,
            patch.object(m.signal, "SIGQUIT", 3, create=True),
            patch.object(m.signal, "SIGKILL", 9, create=True),
        ):
            r = m.Runner(io.StringIO(), self.root)
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                r.command(["/owned/fixture"], timeout=1)
            kill.assert_called_once_with(41021, 3)
            self.assertTrue(popen.call_args.kwargs["start_new_session"])
            self.assertNotIn("LD_LIBRARY_PATH", popen.call_args.kwargs["env"])
            r.close()
            kill.assert_called_once()

    def test_graceful_timeout_escalates_for_owned_group(self):
        process = Mock()
        process.pid = 41022
        process.poll.return_value = None
        process.wait.side_effect = [
            subprocess.TimeoutExpired("fixture", 3),
            subprocess.TimeoutExpired("fixture", 3),
            0,
        ]
        with (
            patch.object(m.os, "killpg", create=True) as kill,
            patch.object(m.signal, "SIGQUIT", 3, create=True),
            patch.object(m.signal, "SIGKILL", 9, create=True),
        ):
            m.Runner(io.StringIO(), self.root).stop(process)
            self.assertEqual(
                [c.args for c in kill.call_args_list],
                [(41022, 3), (41022, signal.SIGTERM), (41022, 9)],
            )

    def test_cleanup_success_failure_and_interrupt(self):
        # Host regression substitutes process execution; no SW64 runtime claim.
        report = self.root / "report"
        report.mkdir()
        created = []
        closed = []

        class Temporary:
            def __init__(inner, **kw):
                inner.path = self.root / ("temp-" + uuid.uuid4().hex)
                inner.path.mkdir()
                created.append(inner.path)

            def __enter__(inner):
                return str(inner.path)

            def __exit__(inner, *exc):
                shutil.rmtree(inner.path)

        class FakeRunner:
            def __init__(inner, *args):
                pass

            def command(inner, *args, **kwargs):
                if state[0] == "error":
                    raise RuntimeError("incompatible libc")
                if state[0] == "interrupt":
                    raise KeyboardInterrupt()

            def close(inner):
                closed.append(True)

        state = ["success"]
        with (
            patch.object(m.tempfile, "TemporaryDirectory", Temporary),
            patch.object(m, "Runner", FakeRunner),
            patch.object(m, "input_folder", return_value=self.root),
            patch.object(m, "verify_checksum", return_value=self.root / "archive"),
            patch.object(m, "unpack_selected"),
            patch.object(m, "verify_elf"),
            patch.object(m.Path, "is_file", return_value=True),
        ):
            self.assertEqual(
                m.check_one(self.root, "uos-glibc234", "runtime", report, 18081)["status"], "PASS"
            )
            state[0] = "error"
            self.assertEqual(
                m.check_one(self.root, "uos-glibc234", "runtime", report, 18081)["status"], "FAIL"
            )
            state[0] = "interrupt"
            with self.assertRaises(KeyboardInterrupt):
                m.check_one(self.root, "uos-glibc234", "runtime", report, 18081)
        self.assertEqual(len(closed), 3)
        self.assertTrue(all(not p.exists() for p in created))

    def test_continues_other_profiles_after_failure(self):
        report = self.root / "reports"
        results = []

        def check(folder, profile, kind, *args):
            results.append((profile, kind))
            return {
                "profile": profile,
                "test": kind,
                "status": "FAIL" if profile.startswith("kylin") else "PASS",
            }

        import types

        fake_resource = types.SimpleNamespace(RLIMIT_CORE=4, setrlimit=Mock())
        with (
            patch.dict("sys.modules", resource=fake_resource),
            patch("sys.argv", [str(SCRIPT), str(self.root), "--report-dir", str(report)]),
            patch.object(m.platform, "system", return_value="Linux"),
            patch.object(m.platform, "machine", return_value="sw_64"),
            patch.object(m.signal, "SIGHUP", 1, create=True),
            patch.object(m.signal, "signal"),
            patch.object(m.os, "umask"),
            patch.object(m, "check_one", side_effect=check),
        ):
            self.assertEqual(m.main(), 1)
        self.assertEqual(results, [(p, k) for p in m.PROFILES for k in ("runtime", "nginx")])
        self.assertTrue((report / "results.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
