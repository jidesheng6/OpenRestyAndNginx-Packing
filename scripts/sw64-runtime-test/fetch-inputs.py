"""SW64 fetch inputs build and validation helpers."""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path


def main() -> None:
    """Parse command arguments and execute the requested validation."""
    argparse.ArgumentParser(description=__doc__).parse_args()
    root = Path(__file__).resolve().parent
    dest = root / "input"
    dest.mkdir(exist_ok=True)
    entries = [
        {
            "name": "nginx-1.31.10.tar.gz",
            "url": "https://nginx.org/download/nginx-1.31.10.tar.gz",
            "sha256": "a9b690957fca84abdae8a9b52d66b1bb459282d7f01fe4b94b498ed8e977bdb3",
        },
        {
            "name": "nfpm_2.49.0_Linux_x86_64.tar.gz",
            "url": "https://github.com/goreleaser/nfpm/releases/download/v2.49.0/nfpm_2.49.0_Linux_x86_64.tar.gz",
            "sha256": "2afaa5ffb5e3493402e31e7c67a5a1fb42133e3f66fc315ca0051934125561c7",
        },
    ]
    for e in entries:
        p = dest / e["name"]
        if p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() == e["sha256"]:
            print("Verified cache:", e["name"])
            continue
        request = urllib.request.Request(e["url"], headers={"User-Agent": "SW64-local-build"})
        with urllib.request.urlopen(request, timeout=120) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != e["sha256"]:
            raise ValueError("SHA256 mismatch: " + e["name"])
        p.write_bytes(data)
        print("Downloaded and verified:", e["name"])
    (dest / "SOURCE-MANIFEST.json").write_text(json.dumps(entries, indent=2), encoding="utf8")
    (dest / "SHA256SUMS").write_bytes(
        "".join((e["sha256"] + "  " + e["name"] + "\n" for e in entries)).encode("ascii")
    )


if __name__ == "__main__":
    main()
