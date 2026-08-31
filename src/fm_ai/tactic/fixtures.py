from __future__ import annotations

import zstandard
from Crypto.Cipher import AES

# The shared tactic-fixture builder is used by tests and by FmfTacticParser's
# convenience helper. Centralising it keeps the layout identical between the
# Java-side ``FmfTacticParserTest`` builder and the Python-side equivalent.


def _compress(data: bytes) -> bytes:
    return zstandard.ZstdCompressor().compress(data)


def _encrypt(data: bytes, key: bytes, iv: bytes) -> bytes:
    cipher = AES.new(key, AES.MODE_CTR, nonce=b"", initial_value=int.from_bytes(iv, "big"))
    return cipher.encrypt(data)


def _string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return len(encoded).to_bytes(4, "little") + encoded


def _int(value: int) -> bytes:
    return value.to_bytes(4, "little", signed=False)


def _long(value: int) -> bytes:
    return value.to_bytes(8, "little", signed=True)


def _role(position: int, selection: int) -> bytes:
    return bytes((ord("B"), 0, 2)) + _int(position) + bytes((0xFF, 0, 1, 1)) + _int(0) + _int(0) + _long(selection)


def build_tactic_payload(name: str) -> bytes:
    """Construct a deterministic tactic payload (mirrors Java fixture)."""
    buf = bytearray()
    buf += bytes((3, 1, ord("c"), ord("a"), ord("t"), ord("."), 0x22, 0, 0x22))
    buf += bytes((ord("B"), 0, 0x1A, 3, 0, 1, 2))
    buf += _string(name)
    buf += bytes(12)
    buf += bytes((4, 2, 5, 6, 2, 3))
    buf += bytes(12)
    buf += bytes((0xFF,))
    buf += _string("Custom Wing Play")
    buf += b"GNIW"
    buf += _role(1, 4096 | 0x400000)
    buf += _role(1, 2 | 0x800000)
    return bytes(buf)


def build_fmf_payload(name: str, tactic_bytes: bytes | None = None) -> bytes:
    """Wrap a tactic payload into a valid FMF archive (mirrors Java fixture)."""
    if tactic_bytes is None:
        tactic_bytes = build_tactic_payload(name)
    compressed_tactic = _compress(tactic_bytes)
    key = bytes(range(1, 17))
    iv = bytes(range(16, 0, -1))
    ciphertext = _encrypt(compressed_tactic, key, iv)
    resource = _int(len(key)) + _int(len(iv)) + key + iv + ciphertext

    catalog = bytearray()
    catalog += _string(name)
    catalog += _int(1)
    catalog += _string(name)
    catalog += _string(".tac")
    catalog += _long(0)
    catalog += _long(len(resource))
    catalog += _long(len(tactic_bytes))
    catalog += bytes(16)
    catalog += _int(0)
    compressed_catalog = _compress(bytes(catalog))

    catalog_offset = 26 + len(resource)
    header = bytearray(26)
    header[:9] = bytes((2, 1, ord("a"), ord("f"), ord("e"), ord("."), 8, 0, 0))
    header[9:17] = (catalog_offset - 9).to_bytes(8, "little", signed=True)
    return (
        bytes(header) + resource + bytes((2, 1, ord("f"), ord("m"), ord("f"), ord("."), 8, 0, 0)) + compressed_catalog
    )
