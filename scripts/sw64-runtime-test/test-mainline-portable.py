"""Check standard SW64 nginx tarballs without installing RPMs or touching services."""

import argparse
import gzip
import importlib.util
import json
import os
import platform
import re
import shutil
import signal
import socket
import ssl
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

spec = importlib.util.spec_from_file_location(
    "portable", Path(__file__).with_name("test-both-profiles.py")
)
portable = importlib.util.module_from_spec(spec)
spec.loader.exec_module(portable)


def features(runner: Any, binary: Path, temp: Path) -> None:
    """Exercise local HTTP, rewrite, proxy, gzip, HTTPS and HTTP/2 negotiation."""
    if shutil.which("openssl") is None:
        raise RuntimeError(
            "Host openssl command is required for a temporary self-signed certificate"
        )
    runtime = temp / "http"
    runtime.mkdir()
    token = "sw64-release-" + temp.name
    content = (token + "\n") * 100
    (runtime / "index.html").write_text(content)
    runner.command(
        [
            shutil.which("openssl"),
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost",
            "-keyout",
            runtime / "key.pem",
            "-out",
            runtime / "cert.pem",
        ]
    )

    class Backend(BaseHTTPRequestHandler):
        """Manage Backend state for isolated SW64 validation."""

        def do_GET(self) -> None:
            """Return the isolated local backend response for proxy validation."""
            data = ("proxy:" + token).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: Any) -> None:
            """Keep test backend messages out of unrelated process output."""
            pass

    backend = HTTPServer(("127.0.0.1", 0), Backend)
    thread = threading.Thread(target=backend.serve_forever, daemon=True)
    thread.start()
    process = None
    try:
        ports = []
        while len(ports) != 2:
            port = portable.available_port(0)
            if port not in ports and port != backend.server_port:
                ports.append(port)
        http, https = ports
        config = runtime / "nginx.conf"
        config.write_text(
            'daemon off;\nmaster_process off;\npid {root}/nginx.pid;\nerror_log stderr notice;\nevents {{ use epoll; worker_connections 128; }}\nhttp {{\n  access_log off;\n  default_type text/plain;\n  gzip on;\n  gzip_min_length 20;\n  gzip_types text/plain;\n  client_body_temp_path {root}/client;\n  proxy_temp_path {root}/proxy;\n  fastcgi_temp_path {root}/fastcgi;\n  uwsgi_temp_path {root}/uwsgi;\n  scgi_temp_path {root}/scgi;\n  server {{\n    listen 127.0.0.1:{http};\n    listen 127.0.0.1:{https} ssl http2;\n    ssl_certificate {root}/cert.pem;\n    ssl_certificate_key {root}/key.pem;\n    location / {{ root {root}; }}\n    location ~ ^/rewrite/(.*)$ {{ return 200 "regex:$1"; }}\n    location /proxy/ {{ proxy_pass http://127.0.0.1:{backend}; }}\n  }}\n}}\n'.format(
                root=runtime, http=http, https=https, backend=backend.server_port
            )
        )
        runner.log.write(
            "Local HTTP/HTTPS/backend ports: {} / {} / {}\n".format(
                http, https, backend.server_port
            )
        )
        runner.command([binary, "-V"])
        args = [binary, "-p", str(runtime) + "/", "-c", config]
        runner.command(args + ["-t"])
        process = runner.start(args)
        context = ssl.create_default_context(cafile=str(runtime / "cert.pem"))
        client = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context)
        )
        url = "http://127.0.0.1:{}/".format(http)
        for attempt in range(30):
            if process.poll() is not None:
                raise RuntimeError("Test Nginx exited during startup")
            try:
                with client.open(url, timeout=1) as response:
                    if response.read(65536).decode() == content:
                        break
            except OSError:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError("HTTP startup timed out")
        for path, expected in [("rewrite/hello", "regex:hello"), ("proxy/", "proxy:" + token)]:
            with client.open(url + path, timeout=3) as response:
                if response.read(65536).decode() != expected:
                    raise RuntimeError("HTTP feature failed: " + path)
        request = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
        with client.open(request, timeout=3) as response:
            if (
                response.headers.get("Content-Encoding") != "gzip"
                or gzip.decompress(response.read()).decode() != content
            ):
                raise RuntimeError("gzip response failed")
        with client.open("https://localhost:{}/".format(https), timeout=3) as response:
            if response.read(65536).decode() != content:
                raise RuntimeError("HTTPS response failed")
        context.set_alpn_protocols(["h2"])
        with socket.create_connection(("127.0.0.1", https), timeout=3) as raw:
            with context.wrap_socket(raw, server_hostname="localhost") as connection:
                if connection.selected_alpn_protocol() != "h2":
                    raise RuntimeError("HTTP/2 ALPN negotiation failed")
        os.killpg(process.pid, signal.SIGQUIT)
        if process.wait(timeout=10) != 0:
            raise RuntimeError("Nginx graceful shutdown failed")
        runner.log.write(
            "PASS: HTTP, PCRE rewrite, proxy, gzip, HTTPS, HTTP/2 ALPN and graceful shutdown\n"
        )
    finally:
        if process is not None:
            runner.stop(process)
        backend.shutdown()
        backend.server_close()
        thread.join(timeout=3)


def check(root: Path, profile: str, report: Path, version: str, channel: str = "mainline") -> Any:
    """Validate one standard package profile and clean up its owned runtime."""
    result = {"profile": profile, "status": "FAIL"}
    with (report / (profile + ".log")).open("w") as log:
        with tempfile.TemporaryDirectory(prefix="sw64-mainline-check-", dir="/tmp") as name:
            temp = Path(name)
            runner = portable.Runner(log, temp)
            try:
                filename = "nginx-" + channel + "-" + version + "-linux-sw64.tar.gz"
                folder = portable.input_folder(
                    root / profile / "nginx", profile, "nginx", temp, archive_name=filename
                )
                archive = portable.verify_checksum(folder, filename)
                portable.unpack_selected(archive, temp, {"nginx/sbin/nginx": "nginx"})
                binary = temp / "nginx"
                portable.verify_elf(binary, portable.PROFILES[profile])
                features(runner, binary, temp)
                result["status"] = "PASS"
            except Exception as error:
                result["reason"] = str(error)
                log.write("\nFAIL: " + str(error) + "\n")
            finally:
                runner.close()
    return result


def main() -> Any:
    """Parse command arguments and execute the requested validation."""
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("packages", type=Path)
    p.add_argument("--profile", choices=["both"] + list(portable.PROFILES), default="both")
    p.add_argument("--version", default="1.31.10")
    p.add_argument("--channel", choices=["mainline", "stable"], default="mainline")
    a = p.parse_args()
    if platform.system() != "Linux" or platform.machine() not in ("sw64", "sw_64"):
        p.error("Run on SW64 Linux")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", a.version):
        p.error("Invalid Nginx version")
    import resource

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(63)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda number, frame: portable.sys_exit_signal(number))
    report = Path(tempfile.mkdtemp(prefix="sw64-mainline-results-", dir=str(Path.cwd())))
    print("Results retained at: " + str(report), flush=True)
    results = []
    interrupted = False
    try:
        for profile in list(portable.PROFILES) if a.profile == "both" else [a.profile]:
            r = check(a.packages.resolve(), profile, report, a.version, a.channel)
            results.append(r)
            print(profile + ": " + r["status"] + " " + r.get("reason", ""), flush=True)
    except (KeyboardInterrupt, SystemExit):
        interrupted = True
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
    return 1 if interrupted or not results or any((r["status"] != "PASS" for r in results)) else 0


if __name__ == "__main__":
    raise SystemExit(main())
