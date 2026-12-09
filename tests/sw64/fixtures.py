"""Small deterministic ABI and package fixtures, independent of a cloud run."""

import gzip
import struct


def elf(loader: str) -> bytes:
    """Return a minimal SW64 ELF header with a requested interpreter."""
    data = bytearray(120)
    data[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<H", data, 18, 0x9916)
    struct.pack_into("<Q", data, 32, 64)
    struct.pack_into("<HH", data, 54, 56, 1)
    interpreter = loader.encode() + b"\0"
    struct.pack_into("<IIQQQQQQ", data, 64, 3, 0, 120, 0, 0, len(interpreter), 0, 1)
    return bytes(data) + interpreter


def rpm_fixture() -> bytes:
    """Return a minimal gzip CPIO RPM with one symlink and empty headers."""
    header = b"\x8e\xad\xe8\x01" + b"\0" * 12
    payload = bytearray()
    for name, content, mode in [
        ("./usr/sbin/nginx", b"/usr/local/nginx/sbin/nginx", 0o120000),
        ("TRAILER!!!", b"", 0),
    ]:
        encoded = name.encode() + b"\0"
        fields = [0, mode, 0, 0, 1, 0, len(content), 0, 0, 0, 0, len(encoded), 0]
        payload += b"070701" + "".join("{:08x}".format(v) for v in fields).encode() + encoded
        payload += b"\0" * (-len(payload) % 4)
        payload += content
        payload += b"\0" * (-len(payload) % 4)
    return b"\0" * 96 + header + header + gzip.compress(bytes(payload))


def regular_rpm(files):
    """Build a minimal regular-file payload for package roundtrip regressions."""
    header = b"\x8e\xad\xe8\x01" + b"\0" * 12
    payload = bytearray()
    for name, content, mode in list(files) + [("TRAILER!!!", b"", 0)]:
        encoded = name.encode() + b"\0"
        fields = [
            0,
            0o100000 | mode if mode else 0,
            0,
            0,
            1,
            0,
            len(content),
            0,
            0,
            0,
            0,
            len(encoded),
            0,
        ]
        payload += b"070701" + "".join("{:08x}".format(v) for v in fields).encode() + encoded
        payload += b"\0" * (-len(payload) % 4)
        payload += content
        payload += b"\0" * (-len(payload) % 4)
    return b"\0" * 96 + header + header + gzip.compress(bytes(payload))
