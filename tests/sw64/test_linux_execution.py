"""Execute host process and HTTP feature checks without claiming target execution."""

import importlib.util
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@unittest.skipUnless(platform.system() == "Linux", "Actual process execution requires Linux")
class Execution(unittest.TestCase):
    def test_explicit_shell_channel_rejects_missing_or_unknown_values(self):
        helper = ROOT / "scripts/nginx-artifact-names.sh"
        command = [
            "bash",
            "-c",
            'source "$1"; printf "%s" "$NGINX_ARTIFACT_PREFIX"',
            "naming-check",
            str(helper),
        ]
        for channel in ("mainline", "stable"):
            result = subprocess.run(
                command,
                env=dict(os.environ, NGINX_CHANNEL=channel),
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertEqual(result.stdout, "nginx-" + channel)
        for channel in ("", "other"):
            result = subprocess.run(
                command, env=dict(os.environ, NGINX_CHANNEL=channel), capture_output=True
            )
            self.assertNotEqual(result.returncode, 0)

    def test_real_nfpm_mainline_packages_and_metadata(self):
        path = ROOT / "scripts/sw64-toolchain/verify-release.py"
        spec = importlib.util.spec_from_file_location("release_check", path)
        verifier = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(verifier)
        self.assertIsNotNone(shutil.which("nfpm"), "CI must install the pinned nFPM")
        with tempfile.TemporaryDirectory(prefix="sw64-ci-nfpm-") as directory:
            temp = Path(directory)
            build = temp / "build"
            for name in ("pkgroot/etc", "conf", "portable/nginx/sbin"):
                (build / name).mkdir(parents=True)
            service = build / "pkgroot/usr/lib/systemd/system/nginx.service"
            service.parent.mkdir(parents=True)
            service.write_text("[Service]\nExecStart=/usr/local/nginx/sbin/nginx\n")
            (build / "conf/nginx.conf").write_text("events {}\n")
            (build / "portable/nginx/sbin/nginx").write_bytes(b"fixture")
            config = temp / "nfpm.yaml"
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/sw64-common/render-nfpm.py"),
                    str(ROOT / "packaging/linux/nfpm-nginx-sw64.yaml"),
                    str(config),
                ],
                check=True,
            )
            environment = dict(
                os.environ,
                PKG_ROOT=str(build / "pkgroot"),
                CONF_DIR=str(build / "conf"),
                VERSION="1.31.10",
            )
            for packager, name in (
                ("rpm", "nginx-mainline-1.31.10-1.sw_64.rpm"),
                ("deb", "nginx-mainline-1.31.10-1_sw64.deb"),
            ):
                subprocess.run(
                    [
                        "nfpm",
                        "package",
                        "--config",
                        str(config),
                        "--packager",
                        packager,
                        "--target",
                        str(temp / name),
                    ],
                    cwd=ROOT / "packaging/linux",
                    env=environment,
                    check=True,
                )
            arch = subprocess.check_output(
                [
                    "dpkg-deb",
                    "--field",
                    str(temp / "nginx-mainline-1.31.10-1_sw64.deb"),
                    "Architecture",
                ],
                text=True,
            ).strip()
            self.assertEqual(arch, "sw64")
            with tarfile.open(temp / "nginx-mainline-1.31.10-linux-sw64.tar.gz", "w:gz") as archive:
                archive.add(build / "portable/nginx", arcname="nginx")
            verifier.check(temp, build, "1.31.10", "mainline")

    def test_real_rpm_transaction_with_private_database(self):
        path = ROOT / "scripts/sw64-runtime-test/test-rpm-profiles.py"
        spec = importlib.util.spec_from_file_location("rpm_runtime", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory(prefix="sw64-ci-rpm-") as directory:
            temp = Path(directory)
            for name in ("BUILD", "RPMS", "SOURCES", "SPECS", "SRPMS", "BUILDROOT", "db", "files"):
                (temp / name).mkdir()
            recipe = temp / "SPECS/fixture.spec"
            recipe.write_text("""Name: sw64-validator-fixture
Version: 1
Release: 1
Summary: Host-only private database transaction regression
License: MIT
BuildArch: noarch
Prefix: /opt/sw64-validator-fixture
%description
Fixture never installed in the host package database.
%install
mkdir -p %{buildroot}/opt/sw64-validator-fixture
echo fixture > %{buildroot}/opt/sw64-validator-fixture/payload
%files
%defattr(-,%(id -un),%(id -gn),-)
/opt/sw64-validator-fixture/payload
""")
            subprocess.run(
                ["rpmbuild", "--define", "_topdir " + str(temp), "-bb", str(recipe)],
                check=True,
                capture_output=True,
            )
            package = next((temp / "RPMS").rglob("*.rpm"))
            with (temp / "rpm.log").open("w") as log:
                rpm = module.RPM(module.portable.Runner(log, temp))
                database = ["--dbpath", str(temp / "db")]
                rpm.run(database + ["--initdb"], transaction=True)
                install = database + [
                    "-ivh",
                    "--noscripts",
                    "--notriggers",
                    "--relocate",
                    "/opt/sw64-validator-fixture=" + str(temp / "files"),
                    str(package),
                ]
                rpm.run(install + ["--test"], transaction=True)
                self.assertFalse((temp / "files/payload").exists())
                try:
                    rpm.run(install, transaction=True)
                    self.assertEqual((temp / "files/payload").read_text().strip(), "fixture")
                    rpm.run(database + ["-V", "--noscripts", "sw64-validator-fixture"])
                finally:
                    rpm.run(
                        database + ["-e", "--noscripts", "--notriggers", "sw64-validator-fixture"],
                        transaction=True,
                    )
                self.assertFalse((temp / "files/payload").exists())

    def test_native_nginx_feature_validator(self):
        path = ROOT / "scripts/sw64-runtime-test/test-mainline-portable.py"
        spec = importlib.util.spec_from_file_location("feature_test", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        binary = shutil.which("nginx")
        self.assertIsNotNone(binary, "CI must install host nginx for this regression")
        with tempfile.TemporaryDirectory(prefix="sw64-ci-http-") as directory:
            temp = Path(directory)
            with (temp / "run.log").open("w") as log:
                runner = module.portable.Runner(log, temp)
                try:
                    module.features(runner, Path(binary), temp)
                finally:
                    runner.close()
                self.assertTrue(all(child.poll() is not None for child in runner.children))

    def test_host_smoke_program_runs(self):
        source = ROOT / "scripts/sw64-runtime-test"
        with tempfile.TemporaryDirectory(prefix="sw64-ci-smoke-") as directory:
            temp = Path(directory)
            subprocess.run(
                [
                    "gcc",
                    "-O2",
                    "-fPIC",
                    "-shared",
                    str(source / "helper.c"),
                    "-o",
                    str(temp / "libsw64-smoke.so"),
                ],
                check=True,
            )
            subprocess.run(
                [
                    "gcc",
                    "-O2",
                    "-pthread",
                    str(source / "smoke.c"),
                    "-Wl,-rpath,$ORIGIN",
                    "-ldl",
                    "-o",
                    str(temp / "smoke"),
                ],
                check=True,
            )
            result = subprocess.run(
                [str(temp / "smoke")], capture_output=True, text=True, check=True
            )
            self.assertIn("ALL CHECKS PASSED", result.stdout)
