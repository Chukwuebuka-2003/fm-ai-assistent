"""Linux reader read-path coverage — process_vm_readv and /proc/<pid>/mem fallback."""

from __future__ import annotations

import struct
import sys
from types import SimpleNamespace

import pytest

from fm_ai.memory import linux as linux_module
from fm_ai.memory.linux import LinuxProcessReader


class _Buffer:
    raw = b"\x10\x20\x30\x40"


def test_read_bytes_uses_process_vm_readv(monkeypatch: pytest.MonkeyPatch) -> None:
    reader = LinuxProcessReader(1)
    created: dict[str, object] = {}

    class FakeLibc:
        def __init__(self, _name: object, use_errno: bool = False) -> None:
            def pvm(pid, _local, _local_count, _remote, _remote_count, _flags) -> int:
                created["pid"] = pid
                return 4  # full read

            self.process_vm_readv = pvm  # no argtypes -> real ctypes skips conversion

    shim = SimpleNamespace(
        **{k: getattr(linux_module.ctypes, k) for k in dir(linux_module.ctypes) if not k.startswith("_")}
    )
    shim.CDLL = FakeLibc
    shim.create_string_buffer = lambda size: _Buffer()
    shim.cast = lambda obj, _typ: obj  # pass buffer through unconverted
    shim.c_void_p = lambda value: value
    shim.POINTER = lambda _typ: object()  # argtypes assignment only
    shim.byref = lambda obj: obj  # fake iovecs are plain objects

    class FakeIOVec:
        def __init__(self, base: object, length: int) -> None:
            self.base = base
            self.length = length

    monkeypatch.setattr(linux_module, "_IOVec", FakeIOVec)
    monkeypatch.setattr(linux_module, "ctypes", shim)

    data = reader.read_bytes(0x5000, 4)
    assert data == b"\x10\x20\x30\x40"
    assert created["pid"] == 1
    reader.close()


def test_read_bytes_falls_back_to_proc_mem(monkeypatch: pytest.MonkeyPatch) -> None:
    reader = LinuxProcessReader(1)
    opened: dict[str, int] = {}

    class FakeLibc:
        def __init__(self, _name: object, use_errno: bool = False) -> None:
            self.process_vm_readv = None  # triggers the /proc/<pid>/mem fallback

    def fake_pread(fd: int, size: int, offset: int) -> bytes:
        opened["fd"] = fd
        opened["offset"] = offset
        return struct.pack("<I", 0xCAFEBABE)[:size]

    fake_os = SimpleNamespace(
        open=lambda _path, _flags: 77,
        pread=fake_pread,
        close=lambda _fd: None,
        O_RDONLY=0,
    )
    monkeypatch.setattr(linux_module.ctypes, "CDLL", FakeLibc)
    monkeypatch.setattr(linux_module, "os", fake_os)

    data = reader.read_bytes(0x6000, 4)
    assert data == b"\xbe\xba\xfe\xca"
    assert opened["offset"] == 0x6000
    assert opened["fd"] == 77
    reader.close()


def test_short_read_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    reader = LinuxProcessReader(1)

    class FakeLibc:
        def __init__(self, _name: object, use_errno: bool = False) -> None:
            self.process_vm_readv = None

    fake_os = SimpleNamespace(
        open=lambda _path, _flags: 77,
        pread=lambda _fd, _size, _offset: b"ab",
        close=lambda _fd: None,
        O_RDONLY=0,
    )
    monkeypatch.setattr(linux_module.ctypes, "CDLL", FakeLibc)
    monkeypatch.setattr(linux_module, "os", fake_os)

    with pytest.raises(OSError, match="short read"):
        reader.read_bytes(0x6000, 4)
    reader.close()


def test_reader_rejects_negative_address() -> None:
    reader = LinuxProcessReader(1)
    with pytest.raises(ValueError, match="non-negative"):
        reader.read_bytes(-1, 4)
    reader.close()


def test_reader_rejects_negative_size() -> None:
    reader = LinuxProcessReader(1)
    with pytest.raises(ValueError, match="non-negative"):
        reader.read_bytes(0x100, -1)
    reader.close()


def test_reader_zero_size_returns_empty() -> None:
    reader = LinuxProcessReader(1)
    assert reader.read_bytes(0x100, 0) == b""
    reader.close()


def test_close_without_mem_fd_is_noop() -> None:
    reader = LinuxProcessReader(1)
    reader.close()
    reader.close()  # idempotent


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="requires the Linux process_vm_readv kernel API")
def test_real_kernel_read_of_self_pid() -> None:
    """Integration: read our own process memory through the real kernel path."""
    import os

    reader = LinuxProcessReader(os.getpid())
    sentinel = b"FMAI-SENTINEL-9F2K"
    address = id(sentinel) + 32  # inside the Python object's char payload
    read = b""
    for offset in (32, 24, 16, 40, 20, 8, 0):
        try:
            read = reader.read_bytes(address - offset + 8, len(sentinel))
        except OSError:
            continue
        if read == sentinel:
            break
    reader.close()
    assert read == sentinel
