"""Verify locked target RPMs against current official repository metadata."""

import gzip
import hashlib
import lzma
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List

REPOSITORIES = {
    "uos-glibc234": "https://euler-packages.chinauos.com/server-euler/ufu/fuyu/1070-8a/everything/sw_64/",
    "kylin-glibc228": "https://update.cs2c.com.cn/NS/V10/V10SP1/os/adv/lic/base/sw_64/",
}


def download(url: str, destination: Path) -> None:
    """Download metadata over HTTPS without bypassing certificate checks."""
    if not url.startswith("https://"):
        raise ValueError("Repository metadata requires HTTPS")
    request = urllib.request.Request(url, headers={"User-Agent": "sw64-source-verification"})
    with urllib.request.urlopen(request, timeout=120) as response, destination.open("wb") as out:
        total = 0
        while True:
            block = response.read(1024 * 1024)
            if not block:
                break
            total += len(block)
            if total > 512 * 1024 * 1024:
                raise ValueError("Repository metadata exceeds size limit")
            out.write(block)


def digest(path: Path, algorithm: str = "sha256") -> str:
    """Hash metadata incrementally, including repository-specified digests."""
    if algorithm not in ("sha256", "sha512"):
        raise ValueError("Unsupported repository checksum: " + algorithm)
    checksum = hashlib.new(algorithm)
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def primary_info(data: bytes) -> Dict[str, str]:
    """Resolve the primary metadata location and checksum in repomd.xml."""
    root = ET.fromstring(data)
    namespace = "{http://linux.duke.edu/metadata/repo}"
    for entry in root.findall(namespace + "data"):
        if entry.get("type") != "primary":
            continue
        location = entry.find(namespace + "location")
        checksum = entry.find(namespace + "checksum")
        if location is None or checksum is None or (not checksum.text):
            raise ValueError("Incomplete primary metadata record")
        return {
            "href": location.attrib["href"],
            "checksum": checksum.text,
            "algorithm": checksum.attrib["type"],
        }
    raise ValueError("Repository has no primary metadata")


def verify_primary(path: Path, entries: List[Dict[str, Any]]) -> List[str]:
    """Match every locked RPM filename and SHA256 to primary package records."""
    expected = {
        entry["name"]: entry["sha256"] for entry in entries if entry["name"].endswith(".rpm")
    }
    found = set()
    namespace = "{http://linux.duke.edu/metadata/common}"
    opener = (
        gzip.open if path.name.endswith(".gz") else lzma.open if path.name.endswith(".xz") else open
    )
    with opener(path, "rb") as source:
        for _, package in ET.iterparse(source, events=("end",)):
            if package.tag != namespace + "package":
                continue
            location = package.find(namespace + "location")
            checksum = package.find(namespace + "checksum")
            if location is not None:
                name = Path(urllib.parse.urlparse(location.get("href", "")).path).name
                if name in expected:
                    if (
                        checksum is None
                        or checksum.get("type") != "sha256"
                        or checksum.text != expected[name]
                    ):
                        raise ValueError("Locked RPM disagrees with official metadata: " + name)
                    found.add(name)
            package.clear()
    if found != set(expected):
        raise ValueError("Locked RPM missing in official metadata: " + repr(set(expected) - found))
    return sorted(found)


def verify_repository(profile: str, entries: List[Dict[str, Any]], cache: Path) -> Dict[str, Any]:
    """Check the repomd → primary → RPM digest chain and report its limits."""
    base = REPOSITORIES[profile]
    repomd = cache / (profile + "-repomd.xml")
    download(base + "repodata/repomd.xml", repomd)
    info = primary_info(repomd.read_bytes())
    url = urllib.parse.urljoin(base, info["href"])
    if not url.startswith(base):
        raise ValueError("Primary metadata location escapes repository")
    primary = cache / (profile + "-" + Path(info["href"]).name)
    if not primary.is_file() or digest(primary, info["algorithm"]) != info["checksum"]:
        download(url, primary)
    if digest(primary, info["algorithm"]) != info["checksum"]:
        raise ValueError("Primary metadata digest mismatch")
    packages = verify_primary(primary, entries)
    return {
        "repository": base,
        "repomd_sha256": digest(repomd),
        "primary": info,
        "rpm_checksums": "PASS",
        "packages": packages,
        "publisher_gpg_signature": "NOT VERIFIED",
        "scope": "HTTPS and repository digest consistency, not publisher certification",
    }
