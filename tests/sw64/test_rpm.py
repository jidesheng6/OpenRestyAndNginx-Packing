"""Regression tests for isolated RPM auditing, transactions and cleanup."""

import importlib.util
import io
import shutil
import signal
import stat
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/sw64-runtime-test/test-rpm-profiles.py"
s = importlib.util.spec_from_file_location("rpm_test", SCRIPT)
m = importlib.util.module_from_spec(s)
s.loader.exec_module(m)
BASE = ROOT / ".test-output/rpm"
BASE.parent.mkdir(exist_ok=True)
BASE.mkdir(exist_ok=True)


def identity(kind):
    """Build the exact fixture identity used by transaction assertions."""
    name, version, _ = m.PACKAGES[kind]
    return "|".join((name, version, "1", "sw_64", "fixture-header-" + kind))


class FakeRPM:
    def __init__(self):
        self.state = {}
        self.commands = []
        self.fail = None
        self.interrupt = False

    def installed(self, name):
        return self.state.get(name)

    def run(self, args, **kw):
        self.commands.append(args)
        if args[0] == "-ivh" and "--test" in args:
            if self.fail == "dependency":
                raise RuntimeError("missing dependency")
        elif args[0] == "-ivh":
            self.state[m.PACKAGES["runtime"][0]] = identity("runtime")
            if self.fail == "partial":
                raise RuntimeError("partial transaction")
            self.state[m.PACKAGES["nginx"][0]] = identity("nginx")
            if self.interrupt:
                raise KeyboardInterrupt()
        elif args[0] == "-e":
            if self.fail == "erase":
                raise RuntimeError("erase dependency conflict")
            del self.state[args[-1]]
        return ""


class Checks(unittest.TestCase):
    def setUp(self):
        self.root = BASE / uuid.uuid4().hex
        self.root.mkdir()

    def run_profile(self, fake, runtime_failure=False):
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
        runner.log = io.StringIO()
        if runtime_failure:
            runner.command.side_effect = RuntimeError("runtime failed")

        def unused(rpm):
            if rpm.state:
                raise ValueError("pre-existing test package")

        mocks = [
            patch.object(m, "RPM", return_value=fake),
            patch.object(m, "assert_unused", side_effect=unused),
            patch.object(m, "get_rpm", side_effect=lambda root, p, k, t: parent / (k + ".rpm")),
            patch.object(m, "audit", side_effect=lambda rpm, path, k: identity(k)),
            patch.object(m, "remove_empty_tree"),
            patch.object(m.tempfile, "TemporaryDirectory", Temp),
            patch.object(m.portable, "Runner", return_value=runner),
            patch.object(m.portable, "verify_elf"),
            patch.object(m.portable, "nginx_check"),
            patch.object(m.Path, "is_file", return_value=True),
            patch.object(m.signal, "SIGHUP", 1, create=True),
            patch.object(m.signal, "signal", return_value=signal.SIG_DFL),
        ]
        import contextlib

        with contextlib.ExitStack() as stack:
            for mock in mocks:
                stack.enter_context(mock)
            try:
                return m.test_profile(self.root, "uos-glibc234", self.root), runner
            finally:
                self.assertTrue(all(not p.exists() for p in created))
                if fake.commands:
                    self.assertTrue((self.root / "uos-glibc234-rpm.json").exists())

    def test_install_run_verify_and_uninstall(self):
        fake = FakeRPM()
        result, runner = self.run_profile(fake)
        self.assertEqual(result["status"], "PASS")
        self.assertFalse(fake.state)
        installs = [x for x in fake.commands if x[0] == "-ivh"]
        self.assertEqual(len(installs), 2)
        self.assertIn("--test", installs[0])
        self.assertNotIn("--test", installs[1])
        for args in fake.commands:
            self.assertFalse({"--nodeps", "--force", "--replacefiles", "-U"} & set(args))
            if args[0] in ("-ivh", "-e"):
                self.assertTrue(set(m.SAFE_FLAGS) <= set(args))
        self.assertEqual(
            [x[-1] for x in fake.commands if x[0] == "-e"],
            ["nginx-sw64-smoke", "sw64-toolchain-smoke"],
        )
        runner.close.assert_called_once()

    def test_failed_dependency_has_no_mutation(self):
        fake = FakeRPM()
        fake.fail = "dependency"
        result, _ = self.run_profile(fake)
        self.assertEqual(result["status"], "FAIL")
        self.assertFalse(fake.state)
        self.assertTrue(all("--test" in a for a in fake.commands if a[0] == "-ivh"))
        self.assertFalse(any(a[0] == "-e" for a in fake.commands))

    def test_partial_install_cleanup(self):
        fake = FakeRPM()
        fake.fail = "partial"
        result, _ = self.run_profile(fake)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["uninstall"], "PASS")
        self.assertFalse(fake.state)
        self.assertEqual([a[-1] for a in fake.commands if a[0] == "-e"], ["sw64-toolchain-smoke"])

    def test_runtime_failure_still_uninstalls(self):
        fake = FakeRPM()
        result, _ = self.run_profile(fake, runtime_failure=True)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(result["runtime"].startswith("FAIL"))
        self.assertEqual(result["nginx"], "PASS")
        self.assertEqual(result["uninstall"], "PASS")
        self.assertFalse(fake.state)

    def test_interrupt_after_install_still_uninstalls(self):
        fake = FakeRPM()
        fake.interrupt = True
        with self.assertRaises(KeyboardInterrupt):
            self.run_profile(fake)
        self.assertFalse(fake.state)

    def test_preexisting_test_package_never_removed(self):
        fake = FakeRPM()
        fake.state["nginx-sw64-smoke"] = "existing-header"
        result, _ = self.run_profile(fake)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(fake.state, {"nginx-sw64-smoke": "existing-header"})
        self.assertFalse(fake.commands)

    def test_erase_failure_reported(self):
        fake = FakeRPM()
        fake.fail = "erase"
        result, _ = self.run_profile(fake)
        self.assertTrue(result["uninstall"].startswith("FAIL"))
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(fake.state)

    def test_identity_change_prevents_erasing_other_package(self):
        fake = FakeRPM()
        fake.state["nginx-sw64-smoke"] = "changed-header"
        with (
            patch.object(m, "remove_empty_tree"),
            self.assertRaisesRegex(RuntimeError, "identity changed"),
        ):
            m.cleanup(fake, {k: identity(k) for k in m.PACKAGES})
        self.assertFalse(fake.commands)

    def test_empty_directory_cleanup_never_deletes_files_or_links(self):
        root = self.root / "owned"
        (root / "a").mkdir(parents=True)
        m.remove_empty_tree(root)
        self.assertFalse(root.exists())
        root.mkdir()
        (root / "keep").write_text("retained")
        with self.assertRaisesRegex(RuntimeError, "remaining files"):
            m.remove_empty_tree(root)
        self.assertTrue((root / "keep").is_file())

    def test_query_failure_not_mistaken_for_missing_package(self):
        runner = Mock()
        runner.log = io.StringIO()
        process = Mock()
        process.communicate.return_value = ("", "database corrupted")
        process.returncode = 1
        with (
            patch.object(m.shutil, "which", return_value="/bin/rpm"),
            patch.object(m.subprocess, "Popen", return_value=process),
        ):
            with self.assertRaisesRegex(RuntimeError, "database corrupted"):
                m.RPM(runner).installed("nginx-sw64-smoke")
        process.communicate.return_value = ("", "package nginx-sw64-smoke is not installed\n")
        with (
            patch.object(m.shutil, "which", return_value="/bin/rpm"),
            patch.object(m.subprocess, "Popen", return_value=process),
        ):
            self.assertIsNone(m.RPM(runner).installed("nginx-sw64-smoke"))

    def test_transaction_defers_interrupt_and_has_own_session(self):
        runner = Mock()
        runner.log = io.StringIO()
        process = Mock()
        process.returncode = 0
        active = {signal.SIGINT: signal.SIG_DFL, signal.SIGTERM: signal.SIG_DFL, 1: signal.SIG_DFL}

        def sethandler(sig, handler):
            active[sig] = handler

        def communicate(**kw):
            self.assertIsNone(kw["timeout"])
            active[signal.SIGINT](signal.SIGINT, None)
            return ("installed", "")

        process.communicate.side_effect = communicate
        with (
            patch.object(m.signal, "SIGHUP", 1, create=True),
            patch.object(m.signal, "getsignal", side_effect=lambda sig: active[sig]),
            patch.object(m.signal, "signal", side_effect=sethandler),
            patch.object(m.shutil, "which", return_value="/bin/rpm"),
            patch.object(m.subprocess, "Popen", return_value=process) as popen,
        ):
            with self.assertRaises(KeyboardInterrupt):
                m.RPM(runner).run(["-ivh", "fixture.rpm"], transaction=True)
            self.assertTrue(popen.call_args.kwargs["start_new_session"])
            process.kill.assert_not_called()
            self.assertTrue(all(handler == signal.SIG_DFL for handler in active.values()))

    def test_rpm_audit_rejects_paths_hooks_provides_and_modes(self):
        for unsafe in (None, "path", "hook", "provide", "mode", "link", "caps"):

            def query(args, **kw):
                if "-K" in args:
                    return "digests OK"
                if any(x in args for x in ("--scripts", "--triggers", "--filetriggers")):
                    return "bad script" if unsafe == "hook" and "--filetriggers" in args else ""
                fmt = args[args.index("--qf") + 1]
                if fmt == m.IDENTITY:
                    return identity("runtime")
                if "PROVIDENAME" in fmt:
                    return "nginx" if unsafe == "provide" else "sw64-toolchain-smoke\n"
                if "FILECAPS" in fmt:
                    return "cap_net_bind_service=ep" if unsafe == "caps" else "\n"
                if "FILENAMES" in fmt:
                    return "\n".join(
                        "{}\t{}\troot\troot\t{}".format(
                            "/etc/nginx/nginx.conf"
                            if unsafe == "path"
                            else "/opt/sw64-toolchain-smoke/" + p,
                            stat.S_IFREG | (0o4755 if unsafe == "mode" else 0o755),
                            "target" if unsafe == "link" else "",
                        )
                        for p in m.FILES["runtime"]
                    )
                return ""

            fake = Mock()
            fake.run.side_effect = query
            if unsafe is None:
                self.assertEqual(m.audit(fake, Path("fixture.rpm"), "runtime"), identity("runtime"))
            else:
                with self.assertRaises(ValueError, msg=unsafe):
                    m.audit(fake, Path("fixture.rpm"), "runtime")


if __name__ == "__main__":
    unittest.main(verbosity=2)
