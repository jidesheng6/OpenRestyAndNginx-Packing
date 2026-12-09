"""Install, test and remove only the two isolated SW64 smoke RPMs, offline."""

import argparse
import contextlib
import importlib.util
import json
import os
import platform
import shutil
import signal
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Optional, Sequence

spec = importlib.util.spec_from_file_location(
    "sw64_portable", Path(__file__).with_name("test-both-profiles.py")
)
portable = importlib.util.module_from_spec(spec)
spec.loader.exec_module(portable)
PACKAGES = {
    "runtime": ("sw64-toolchain-smoke", "0.1.0", "sw64-toolchain-smoke-0.1.0-1.sw_64.rpm"),
    "nginx": ("nginx-sw64-smoke", "1.31.10", "nginx-1.31.10-1.sw_64.rpm"),
}
FILES = {
    "runtime": {"sw64-toolchain-smoke", "libsw64-smoke.so"},
    "nginx": {"LICENSE", "conf/nginx.conf", "html/index.html", "sbin/nginx", "test-nginx.sh"},
}
SAFE_FLAGS = ["--noscripts", "--notriggers"]
IDENTITY = "%{NAME}|%{VERSION}|%{RELEASE}|%{ARCH}|%{SHA1HEADER}"


class RPM:
    """Manage RPM state for isolated SW64 validation."""

    def __init__(self, runner: Any) -> None:
        """Initialize owned process state and output destinations."""
        self.runner = runner
        self.path = shutil.which("rpm")

    def run(
        self, args: Sequence[Any], allow_missing: bool = False, transaction: bool = False
    ) -> Any:
        """Execute the requested package or process operation with error propagation."""
        interrupted = []
        handlers = {}
        if transaction:
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                handler = signal.getsignal(sig)
                if handler == signal.SIG_IGN:
                    continue
                handlers[sig] = handler
                signal.signal(sig, lambda number, frame: interrupted.append(number))
        try:
            cmd = [self.path] + list(map(str, args))
            self.runner.log.write("\n$ " + " ".join(cmd) + "\n")
            self.runner.log.flush()
            process = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                start_new_session=True,
                env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
            )
            try:
                out, err = process.communicate(timeout=None if transaction else 30)
            except BaseException:
                process.kill()
                process.communicate()
                raise
            self.runner.log.write(out + err)
            self.runner.log.flush()
            if process.returncode != 0:
                message = (out + err).strip()
                if (
                    allow_missing
                    and process.returncode == 1
                    and (message == "package {} is not installed".format(args[-1]))
                ):
                    return None
                raise RuntimeError(
                    "rpm failed ({}): {}\n{}".format(
                        process.returncode, " ".join(map(str, args)), err or out
                    )
                )
            return out
        finally:
            for sig, handler in handlers.items():
                signal.signal(sig, handler)
            if interrupted:
                raise KeyboardInterrupt()

    def installed(self, name: str) -> Optional[str]:
        """Query the exact installed package identity without masking database errors."""
        return self.run(["-q", "--qf", IDENTITY, name], allow_missing=True)


def get_rpm(root: Path, profile: str, kind: str, temp: Path) -> Path:
    """Copy and checksum the requested RPM into a private transaction directory."""
    name = PACKAGES[kind][2]
    folder = root / profile / kind
    if folder.is_dir():
        dest = temp / kind
        dest.mkdir()
        shutil.copyfile(str(folder / name), str(dest / name))
        shutil.copyfile(str(folder / "SHA256SUMS"), str(dest / "SHA256SUMS"))
    else:
        prefix = "runtime-test-packages-" if kind == "runtime" else "nginx-packages-"
        candidates = list(root.glob(prefix + profile + "-*.zip"))
        if len(candidates) != 1:
            raise ValueError("Expected one {}{}-*.zip".format(prefix, profile))
        dest = temp / kind
        dest.mkdir()
        found = set()
        with zipfile.ZipFile(str(candidates[0])) as archive:
            if len(archive.infolist()) > 1000:
                raise ValueError("Too many ZIP entries")
            for entry in archive.infolist():
                if entry.filename not in (name, "SHA256SUMS"):
                    continue
                if entry.filename in found or entry.is_dir() or entry.file_size > portable.MAX_SIZE:
                    raise ValueError("Invalid or duplicate ZIP entry")
                with archive.open(entry) as source, (dest / entry.filename).open("xb") as out:
                    shutil.copyfileobj(source, out)
                found.add(entry.filename)
            if found != {name, "SHA256SUMS"}:
                raise ValueError("Artifact is missing RPM or SHA256SUMS")
    return portable.verify_checksum(dest, name)


def audit(rpm: Any, path: Path, kind: str) -> str:
    """Reject package identities, payload paths, modes or hooks outside isolation."""
    name, version, filename = PACKAGES[kind]
    identity = rpm.run(["-qp", "--qf", IDENTITY, path]).strip()
    fields = identity.split("|")
    if (
        len(fields) != 5
        or fields[:4] != [name, version, "1", portable.TARGET["rpm_arch"]]
        or (not fields[4])
        or (fields[4] == "(none)")
    ):
        raise ValueError("Unexpected RPM identity: " + identity)
    for flag in ("--scripts", "--triggers", "--filetriggers"):
        if rpm.run(["-qp", flag, path]).strip():
            raise ValueError("RPM has scripts/triggers: " + filename)
    for tag in ("CONFLICTNAME", "OBSOLETENAME", "PREFIXES"):
        values = rpm.run(["-qp", "--qf", "[%{" + tag + "}\n]", path]).splitlines()
        if any((v and v != "(none)" for v in values)):
            raise ValueError("Unexpected " + tag + ": " + repr(values))
    provides = rpm.run(["-qp", "--qf", "[%{PROVIDENAME}\n]", path]).splitlines()
    if not provides or any((v != name and (not v.startswith(name + "(")) for v in provides)):
        raise ValueError("RPM provides a capability outside its test package")
    rows = rpm.run(
        [
            "-qp",
            "--qf",
            "[%{FILENAMES}\t%{FILEMODES}\t%{FILEUSERNAME}\t%{FILEGROUPNAME}\t%{FILELINKTOS}\n]",
            path,
        ]
    ).splitlines()
    base = "/opt/" + name
    files = set()
    seen = set()
    for row in rows:
        filename, mode, user, group, link = row.split("\t")
        parts = PurePosixPath(filename)
        if str(parts) != filename or ".." in parts.parts or "\\" in filename or (filename in seen):
            raise ValueError("Noncanonical or duplicate RPM path")
        seen.add(filename)
        if filename != base and (not filename.startswith(base + "/")):
            raise ValueError("RPM path outside isolation: " + filename)
        mode = int(mode)
        if user != "root" or group != "root" or link not in ("", "(none)") or mode & 3602:
            raise ValueError("Unsafe RPM ownership/mode/link: " + filename)
        if stat.S_ISREG(mode):
            files.add(filename[len(base) + 1 :])
        elif not stat.S_ISDIR(mode):
            raise ValueError("RPM includes non-regular file: " + filename)
    if files != FILES[kind]:
        raise ValueError("Unexpected RPM file set: " + repr(files))
    caps = rpm.run(["-qp", "--qf", "[%{FILECAPS}\n]", path]).splitlines()
    if any((v and v != "(none)" for v in caps)):
        raise ValueError("RPM includes file capabilities")
    rpm.run(["-K", path])
    return identity


def assert_unused(rpm: Any) -> None:
    """Refuse any pre-existing smoke package or installation directory."""
    if Path("/opt").is_symlink() or not Path("/opt").is_dir():
        raise ValueError("/opt must be an existing real directory")
    for name, version, filename in PACKAGES.values():
        if rpm.installed(name) is not None or os.path.lexists("/opt/" + name):
            raise ValueError("Pre-existing test package/directory; refusing to replace: " + name)


def remove_empty_tree(root: Path) -> None:
    """Remove only empty test directories and retain unexpected files."""
    if not os.path.lexists(str(root)):
        return
    if root.is_symlink() or not root.is_dir():
        raise RuntimeError("Unexpected cleanup path; retained: " + str(root))
    for current, dirs, files in os.walk(str(root), topdown=False, followlinks=False):
        if files or any((Path(current, d).is_symlink() for d in dirs)):
            raise RuntimeError("Unexpected remaining files; retained: " + current)
        Path(current).rmdir()


def cleanup(rpm: Any, expected: Any) -> None:
    """Remove only matching test packages installed by this transaction."""
    errors = []
    for kind in ("nginx", "runtime"):
        name = PACKAGES[kind][0]
        try:
            installed = rpm.installed(name)
            if installed is not None:
                if installed.strip() != expected[kind]:
                    raise RuntimeError("Package identity changed; refusing to erase " + name)
                rpm.run(["-e"] + SAFE_FLAGS + [name], transaction=True)
                if rpm.installed(name) is not None:
                    raise RuntimeError("Test package still installed: " + name)
            remove_empty_tree(Path("/opt") / name)
        except Exception as error:
            errors.append(str(error))
    if errors:
        raise RuntimeError("Cleanup incomplete: " + "; ".join(errors))


def test_profile(root: Path, profile: str, report: Path) -> Dict[str, Any]:
    """Audit, install, test and remove one isolated RPM profile."""
    result = {
        "profile": profile,
        "status": "FAIL",
        "install": "NOT RUN",
        "runtime": "NOT RUN",
        "nginx": "NOT RUN",
        "uninstall": "NOT RUN",
    }
    with (report / (profile + "-rpm.log")).open("w") as log:
        with tempfile.TemporaryDirectory(prefix="sw64-rpm-check-", dir="/tmp") as directory:
            temp = Path(directory)
            runner = portable.Runner(log, temp)
            rpm = RPM(runner)
            attempted = False
            expected = {}
            try:
                assert_unused(rpm)
                paths = {kind: get_rpm(root, profile, kind, temp) for kind in PACKAGES}
                expected = {kind: audit(rpm, paths[kind], kind) for kind in PACKAGES}
                rpm.run(["-ivh", "--test"] + SAFE_FLAGS + list(paths.values()), transaction=True)
                result["simulation"] = "PASS"
                assert_unused(rpm)
                attempted = True
                rpm.run(["-ivh"] + SAFE_FLAGS + list(paths.values()), transaction=True)
                result["install"] = "PASS"
                for kind in PACKAGES:
                    if rpm.installed(PACKAGES[kind][0]).strip() != expected[kind]:
                        raise RuntimeError("Installed identity mismatch")
                    if rpm.run(["-V", "--noscripts", PACKAGES[kind][0]]).strip():
                        raise RuntimeError("Installed RPM verification reported changes")
                runtime = Path("/opt/sw64-toolchain-smoke/sw64-toolchain-smoke")
                nginx = Path("/opt/nginx-sw64-smoke/sbin/nginx")
                portable.verify_elf(runtime, portable.PROFILES[profile])
                portable.verify_elf(runtime.with_name("libsw64-smoke.so"), None)
                portable.verify_elf(nginx, portable.PROFILES[profile])
                if not Path(portable.PROFILES[profile]).is_file():
                    raise RuntimeError("Missing profile loader")
                for kind in ("runtime", "nginx"):
                    try:
                        if kind == "runtime":
                            runner.command([runtime], timeout=30)
                        else:
                            portable.nginx_check(runner, nginx, temp, 0)
                        result[kind] = "PASS"
                    except Exception as error:
                        result[kind] = "FAIL: " + str(error)
                        log.write("\n" + result[kind] + "\n")
            except Exception as error:
                result["reason"] = str(error)
                log.write("\nFAIL: " + str(error) + "\n")
            finally:
                handlers = {
                    sig: signal.signal(sig, signal.SIG_IGN)
                    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
                }
                try:
                    try:
                        runner.close()
                    except Exception as error:
                        result["reason"] = "Process cleanup: " + str(error)
                        result["process_cleanup"] = "FAIL"
                    if attempted:
                        cleanup(rpm, expected)
                        result["uninstall"] = "PASS"
                except Exception as error:
                    result["uninstall"] = "FAIL: " + str(error)
                    log.write("\n" + result["uninstall"] + "\n")
                finally:
                    for sig, handler in handlers.items():
                        signal.signal(sig, handler)
                    if result.get("process_cleanup") != "FAIL" and all(
                        (
                            result[key] == "PASS"
                            for key in ("install", "runtime", "nginx", "uninstall")
                        )
                    ):
                        result["status"] = "PASS"
                    (report / (profile + "-rpm.json")).write_text(
                        json.dumps(result, indent=2) + "\n"
                    )
    return result


def main() -> Any:
    """Parse command arguments and execute the requested validation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "packages", type=Path, help="Same four original Artifact ZIPs used for portable validation"
    )
    parser.add_argument("--profile", choices=["both"] + list(portable.PROFILES), default="both")
    args = parser.parse_args()
    if (
        platform.system() != "Linux"
        or platform.machine() not in ("sw64", "sw_64")
        or os.geteuid() != 0
    ):
        parser.error("Run as root on the SW64 Linux target")
    if not shutil.which("rpm"):
        parser.error("rpm is required")
    import resource

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(63)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda number, frame: portable.sys_exit_signal(number))
    import fcntl

    fd = os.open("/opt", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    with contextlib.ExitStack() as stack:
        stack.callback(os.close, fd)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Another isolated RPM validator is running")
        report = Path(tempfile.mkdtemp(prefix="sw64-rpm-results-", dir=str(Path.cwd())))
        print("Results retained at: " + str(report), flush=True)
        results = []
        interrupted = False
        nginx_before = None
        nginx_after = None
        unchanged = False
        try:
            with (report / "system-package-check.log").open("w") as log:
                rpm = RPM(portable.Runner(log, report))
                nginx_before = rpm.installed("nginx")
            for profile in list(portable.PROFILES) if args.profile == "both" else [args.profile]:
                result = test_profile(args.packages.resolve(), profile, report)
                results.append(result)
                print(
                    "{}: install={}, runtime={}, nginx={}, uninstall={}".format(
                        profile,
                        result["install"],
                        result["runtime"],
                        result["nginx"],
                        result["uninstall"],
                    ),
                    flush=True,
                )
                if result.get("reason"):
                    print(result["reason"], flush=True)
                if result["uninstall"].startswith("FAIL"):
                    break
        except (KeyboardInterrupt, SystemExit):
            interrupted = True
            print("Interrupted; see per-profile report for cleanup status.", flush=True)
        finally:
            try:
                with (report / "system-package-check.log").open("a") as log:
                    rpm = RPM(portable.Runner(log, report))
                    nginx_after = rpm.installed("nginx")
                    unchanged = nginx_before == nginx_after
                print("Existing nginx package unchanged: " + str(unchanged), flush=True)
            except Exception as error:
                print("Could not verify existing nginx package: " + str(error), flush=True)
            (report / "results.json").write_text(
                json.dumps(
                    {
                        "host": platform.uname()._asdict(),
                        "interrupted": interrupted,
                        "existing_nginx_before": nginx_before,
                        "existing_nginx_after": nginx_after,
                        "existing_nginx_unchanged": unchanged,
                        "results": results,
                    },
                    indent=2,
                )
                + "\n"
            )
        return (
            1
            if interrupted
            or not unchanged
            or (not results)
            or any((r["status"] != "PASS" for r in results))
            else 0
        )


if __name__ == "__main__":
    raise SystemExit(main())
