"""Offline SW64 portable checks; no RPM installation or service operations."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Optional, Sequence, TextIO

COMMON = Path(__file__).parent / "common"
if not COMMON.is_dir():
    COMMON = Path(__file__).resolve().parents[1] / "sw64-common"
sys.path.insert(0, str(COMMON))
from sw64_support import PROFILES, TARGET, check_elf

RUNTIME = "sw64-toolchain-smoke-portable.tar.gz"
NGINX = "nginx-1.31.10-linux-sw64.tar.gz"
MAX_SIZE = 128 * 1024 * 1024


def input_folder(
    folder: Path, profile: str, kind: str, temp: Path, archive_name: Optional[str] = None
) -> Path:
    """Resolve a prepared profile directory or safely read its Artifact ZIP."""
    if folder.is_dir():
        return folder
    prefix = "runtime-test-packages-" if kind == "runtime" else "nginx-packages-"
    candidates = list(folder.parent.parent.glob(prefix + profile + "-*.zip"))
    if len(candidates) != 1:
        raise ValueError(
            "Expected one {}{}-*.zip, or prepared directory {}".format(prefix, profile, folder)
        )
    dest = temp / "input"
    dest.mkdir()
    wanted = {archive_name or (RUNTIME if kind == "runtime" else NGINX), "SHA256SUMS"}
    found = set()
    with zipfile.ZipFile(str(candidates[0])) as archive:
        if len(archive.infolist()) > 1000:
            raise ValueError("Too many Artifact ZIP entries")
        for member in archive.infolist():
            path = PurePosixPath(member.filename)
            name = str(path)
            if path.is_absolute() or ".." in path.parts or "\\" in name:
                raise ValueError("Unsafe Artifact ZIP entry")
            if name not in wanted:
                continue
            if (
                name in found
                or member.is_dir()
                or member.file_size > (1024 * 1024 if name == "SHA256SUMS" else MAX_SIZE)
            ):
                raise ValueError("Invalid Artifact ZIP entry: " + name)
            with archive.open(member) as source, (dest / name).open("xb") as out:
                shutil.copyfileobj(source, out)
            found.add(name)
    if found != wanted:
        raise ValueError("Missing portable archive/checksum in Artifact ZIP")
    return dest


def verify_checksum(folder: Path, name: str) -> Path:
    """Require exactly one matching checksum and reject corrupted input."""
    path = folder / name
    if path.stat().st_size > MAX_SIZE:
        raise ValueError("Archive exceeds test size limit: " + str(path))
    matches = []
    for line in (folder / "SHA256SUMS").read_text().splitlines():
        fields = line.split(None, 1)
        if len(fields) == 2 and fields[1].lstrip("*") in (name, "./" + name):
            matches.append(fields[0])
    if len(matches) != 1 or not re.fullmatch("[0-9a-fA-F]{64}", matches[0]):
        raise ValueError("Missing or duplicate checksum: " + str(path))
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != matches[0].lower():
        raise ValueError("Checksum mismatch: " + str(path))
    return path


def unpack_selected(archive: Path, destination: Path, wanted: Dict[str, str]) -> None:
    """Read only required regular files; never extract archive paths or links."""
    found = set()
    seen = set()
    total = 0
    with tarfile.open(str(archive), "r:gz") as tar:
        for index, member in enumerate(tar):
            path = PurePosixPath(member.name)
            name = str(path)
            if index >= 1000 or path.is_absolute() or ".." in path.parts or ("\\" in name):
                raise ValueError("Unsafe archive entry: " + member.name)
            if name in seen or not (member.isdir() or member.isfile()):
                raise ValueError("Duplicate or non-regular archive entry: " + name)
            seen.add(name)
            total += member.size
            if member.size < 0 or total > MAX_SIZE:
                raise ValueError("Archive exceeds extracted size limit")
            if name not in wanted:
                continue
            if not member.isfile():
                raise ValueError("Expected regular file: " + name)
            target = destination / wanted[name]
            target.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as source, target.open("xb") as out:
                shutil.copyfileobj(source, out)
            target.chmod(0o700 if target.name != "libsw64-smoke.so" else 0o600)
            found.add(name)
    if found != set(wanted):
        raise ValueError("Missing archive payload: " + str(set(wanted) - found))


def verify_elf(path: Path, loader: Optional[str]) -> None:
    """Validate a target binary with the shared architecture implementation."""
    profile = next((name for name, value in PROFILES.items() if value == loader), None)
    check_elf(path, loader, profile)


class Runner:
    """Manage Runner state for isolated SW64 validation."""

    def __init__(self, log: TextIO, temp: Path) -> None:
        """Initialize owned process state and output destinations."""
        self.log = log
        self.temp = temp
        self.children = []

    def start(self, args: Sequence[Any]) -> subprocess.Popen:
        """Start one owned process session with isolated environment and output."""
        env = {
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "LC_ALL": "C",
            "HOME": str(self.temp),
            "TMPDIR": str(self.temp),
        }
        self.log.write("\n$ " + " ".join(map(str, args)) + "\n")
        self.log.flush()
        process = subprocess.Popen(
            list(map(str, args)),
            cwd=str(self.temp),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=self.log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self.children.append(process)
        return process

    def stop(self, process: subprocess.Popen) -> None:
        """Stop only an owned child process group with bounded escalation."""
        for sig in (signal.SIGQUIT, signal.SIGTERM, signal.SIGKILL):
            if process.poll() is not None:
                return
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=3)
                return
            except subprocess.TimeoutExpired:
                pass
        process.wait(timeout=3)

    def command(self, args: Sequence[Any], timeout: int = 20) -> None:
        """Execute an owned child and reject nonzero exit or timeout."""
        process = self.start(args)
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.stop(process)
            raise RuntimeError("Command timed out: " + str(args[0]))
        if code != 0:
            raise RuntimeError("Command failed (exit {}): {}".format(code, args[0]))

    def close(self) -> None:
        """Reap the process sessions started by this runner."""
        for process in reversed(self.children):
            self.stop(process)


def available_port(requested: int) -> int:
    """Probe a loopback port using Nginx-compatible address reuse semantics."""
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", requested))
        probe.listen(1)
        return probe.getsockname()[1]


def nginx_check(runner: Any, binary: Path, temp: Path, port: int) -> None:
    """Check isolated Nginx startup, local HTTP requests and graceful shutdown."""
    port = available_port(port)
    runner.log.write("Loopback test port: {}\n".format(port))
    runtime = temp / "http"
    runtime.mkdir()
    token = "sw64-isolated-" + temp.name
    (runtime / "index.html").write_text(token + "\n")
    config = runtime / "nginx.conf"
    config.write_text(
        "daemon off;\nmaster_process off;\npid {root}/nginx.pid;\nerror_log stderr notice;\nevents {{ use epoll; worker_connections 64; }}\nhttp {{\n    access_log off;\n    default_type text/plain;\n    client_body_temp_path {root}/client;\n    proxy_temp_path {root}/proxy;\n    fastcgi_temp_path {root}/fastcgi;\n    uwsgi_temp_path {root}/uwsgi;\n    scgi_temp_path {root}/scgi;\n    server {{ listen 127.0.0.1:{port}; root {root}; }}\n}}\n".format(
            root=runtime, port=port
        )
    )
    runner.command([binary, "-V"])
    args = [binary, "-p", str(runtime) + "/", "-c", config]
    runner.command(args + ["-t"])
    process = runner.start(args)
    try:
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for attempt in range(30):
            if process.poll() is not None:
                raise RuntimeError("Test Nginx exited before HTTP check")
            try:
                with client.open("http://127.0.0.1:{}/".format(port), timeout=1) as response:
                    if response.read(4096).decode().strip() == token:
                        break
            except OSError:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError("Nginx HTTP check timed out")
        for attempt in range(10):
            if process.poll() is not None:
                raise RuntimeError("Test Nginx exited during HTTP checks")
            with client.open("http://127.0.0.1:{}/".format(port), timeout=2) as response:
                if response.read(4096).decode().strip() != token:
                    raise RuntimeError("Unexpected HTTP response")
        os.killpg(process.pid, signal.SIGQUIT)
        if process.wait(timeout=10) != 0:
            raise RuntimeError("Nginx graceful shutdown failed")
    finally:
        runner.stop(process)


def check_one(folder: Path, profile: str, kind: str, report: Path, port: int) -> Dict[str, Any]:
    """Validate one profile and clean up owned processes and temporary files."""
    log_path = report / (profile + "-" + kind + ".log")
    result = {"profile": profile, "test": kind, "status": "FAIL", "log": str(log_path)}
    with log_path.open("w") as log:
        with tempfile.TemporaryDirectory(prefix="sw64-check-", dir="/tmp") as name:
            temp = Path(name)
            runner = Runner(log, temp)
            try:
                folder = input_folder(folder, profile, kind, temp)
                archive = verify_checksum(folder, RUNTIME if kind == "runtime" else NGINX)
                wanted = (
                    {"sw64-toolchain-smoke": "runtime", "libsw64-smoke.so": "libsw64-smoke.so"}
                    if kind == "runtime"
                    else {"nginx-sw64-smoke/sbin/nginx": "nginx"}
                )
                unpack_selected(archive, temp, wanted)
                binary = temp / ("runtime" if kind == "runtime" else "nginx")
                verify_elf(binary, PROFILES[profile])
                if kind == "runtime":
                    verify_elf(temp / "libsw64-smoke.so", None)
                if not Path(PROFILES[profile]).is_file():
                    raise RuntimeError("Missing target loader: " + PROFILES[profile])
                if kind == "runtime":
                    runner.command([binary], timeout=30)
                else:
                    nginx_check(runner, binary, temp, port)
                result["status"] = "PASS"
            except (
                OSError,
                ValueError,
                RuntimeError,
                tarfile.TarError,
                zipfile.BadZipFile,
                subprocess.SubprocessError,
                struct.error,
            ) as error:
                result["reason"] = str(error)
                log.write("\nFAIL: " + str(error) + "\n")
            finally:
                runner.close()
    return result


def main() -> Any:
    """Parse command arguments and execute the requested validation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "packages",
        type=Path,
        help="Directory with four Artifact ZIPs, or prepared profile directories",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Loopback test port; default 0 selects a free port per test",
    )
    parser.add_argument("--report-dir", type=Path, help="New directory for retained result logs")
    args = parser.parse_args()
    if platform.system() != "Linux" or platform.machine() not in (
        TARGET["rpm_arch"],
        TARGET["name"],
    ):
        parser.error("Run on the SW64 Linux target; no architecture emulation is performed")
    if args.port != 0 and (not 1024 <= args.port <= 65535):
        parser.error("Port must be 0 (automatic) or 1024..65535")
    os.umask(63)
    import resource

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda signum, frame: sys_exit_signal(signum))
    report = args.report_dir
    if report is None:
        report = Path(tempfile.mkdtemp(prefix="sw64-test-results-", dir=str(Path.cwd())))
    else:
        report = report.resolve()
        report.mkdir(parents=True, exist_ok=False)
    print("Results retained at: " + str(report), flush=True)
    results = []
    interrupted = False
    try:
        for profile in PROFILES:
            for kind in ("runtime", "nginx"):
                result = check_one(
                    args.packages.resolve() / profile / kind, profile, kind, report, args.port
                )
                results.append(result)
                print(
                    "{} / {}: {} {}".format(
                        profile, kind, result["status"], result.get("reason", "")
                    ),
                    flush=True,
                )
    except (KeyboardInterrupt, SystemExit):
        interrupted = True
        print("Interrupted; owned test processes and temporary files cleaned.", flush=True)
    finally:
        (report / "results.json").write_text(
            json.dumps(
                {
                    "host": platform.uname()._asdict(),
                    "interrupted": interrupted,
                    "results": results,
                },
                indent=2,
            )
            + "\n"
        )
    print("Original archives and result logs retained; no RPMs installed.", flush=True)
    return (
        1
        if interrupted or len(results) != 4 or any((r["status"] != "PASS" for r in results))
        else 0
    )


def sys_exit_signal(signum: int) -> None:
    """Convert termination signals into cleanup-aware process exit."""
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    raise SystemExit(main())
