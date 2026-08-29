"""Windows reader and factory behavior — platform-guarded, mocked ctypes."""

from __future__ import annotations

import ctypes
import sys
from typing import Any

import pytest

from fm_ai.memory import factory, windows


class _RefTarget:
    def __init__(self, obj: Any) -> None:
        self._obj = obj


class _ShimModule:
    """Lightweight stand-in for the real ctypes module on Windows paths."""

    def __init__(self, win_dll_factory: Any) -> None:
        self.WinDLL = win_dll_factory
        self.sizeof = lambda _t: 8
        self.c_void_p = lambda value: type("VP", (), {"value": value})()
        self.c_size_t = type("CSizeT", (), {"value": 0})
        self.byref = lambda obj: _RefTarget(obj)
        self.create_string_buffer = self._buffer
        self.get_last_error = lambda: 0
        self.set_last_error = lambda value: None
        self.WinError = lambda code=None: OSError(f"WinError {code}")

    @staticmethod
    def _buffer(size: int) -> Any:
        buffer = type("SB", (), {"raw": b""})()
        return buffer

    def __getattr__(self, name: str) -> Any:
        return getattr(ctypes, name)


def _shim_ctypes(win_dll_factory: Any) -> Any:
    return _ShimModule(win_dll_factory)


def test_windows_reader_rejects_non_windows_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(windows.os, "name", "linux")
    with pytest.raises(OSError, match="only on Windows"):
        windows.WindowsProcessReader(1)


def test_windows_reader_rejects_32bit_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(windows.os, "name", "nt")
    monkeypatch.setattr(windows.ctypes, "sizeof", lambda _t: 4)
    with pytest.raises(OSError, match="64-bit"):
        windows.WindowsProcessReader(1)


def test_windows_reader_rejects_zero_handle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(windows.os, "name", "nt")

    class FakeWinDLL:
        def __init__(self, _name: str, use_last_error: bool = False) -> None:
            self.OpenProcess = lambda *a, **k: 0
            self.CloseHandle = lambda _handle: True

    monkeypatch.setattr(windows, "ctypes", _shim_ctypes(FakeWinDLL))
    with pytest.raises(OSError, match="WinError"):
        windows.WindowsProcessReader(1)


def test_windows_reader_reads_memory_via_read_process_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(windows.os, "name", "nt")
    created: dict[str, Any] = {}

    class FakeWinDLL:
        def __init__(self, _name: str, use_last_error: bool = False) -> None:
            self.CloseHandle = lambda _handle: True

            def open_process(_access: int, _inherit: bool, pid: int) -> int:
                return 4242

            def read_process_memory(handle: int, address: Any, buffer: Any, size: int, read_ref: Any) -> int:
                created["handle"] = handle
                created["address"] = getattr(address, "value", address)
                buffer.raw = bytes(range(size))[:size]
                read_ref._obj.value = size
                return 1

            self.OpenProcess = open_process
            self.ReadProcessMemory = read_process_memory

    monkeypatch.setattr(windows, "ctypes", _shim_ctypes(FakeWinDLL))

    reader = windows.WindowsProcessReader(1)
    data = reader.read_bytes(0x1000, 4)
    assert data == b"\x00\x01\x02\x03"
    assert created["handle"] == 4242
    assert created["address"] == 0x1000
    reader.close()


def test_windows_reader_raises_when_partial_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(windows.os, "name", "nt")

    class FakeWinDLL:
        def __init__(self, _name: str, use_last_error: bool = False) -> None:
            self.OpenProcess = lambda *a, **k: 1
            self.CloseHandle = lambda _handle: True

            def read_partial(_handle: int, _address: Any, buffer: Any, size: int, read_ref: Any) -> int:
                buffer.raw = b"\x00" * size
                read_ref._obj.value = size - 1
                return 0

            self.ReadProcessMemory = read_partial

    monkeypatch.setattr(windows, "ctypes", _shim_ctypes(FakeWinDLL))
    reader = windows.WindowsProcessReader(1)
    with pytest.raises(OSError, match="WinError"):
        reader.read_bytes(0x1000, 4)
    reader.close()


def test_windows_reader_zero_size_short_circuits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(windows.os, "name", "nt")

    class FakeWinDLL:
        def __init__(self, _name: str, use_last_error: bool = False) -> None:
            self.OpenProcess = lambda *a, **k: 1
            self.CloseHandle = lambda _handle: True

    monkeypatch.setattr(windows, "ctypes", _shim_ctypes(FakeWinDLL))
    reader = windows.WindowsProcessReader(1)
    assert reader.read_bytes(0x1000, 0) == b""
    with pytest.raises(ValueError, match="non-negative"):
        reader.read_bytes(0x1000, -1)
    reader.close()


def test_windows_reader_maps_is_empty_on_stub(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(windows.os, "name", "nt")

    class FakeWinDLL:
        def __init__(self, _name: str, use_last_error: bool = False) -> None:
            self.OpenProcess = lambda *a, **k: 1
            self.CloseHandle = lambda _handle: True

    monkeypatch.setattr(windows, "ctypes", _shim_ctypes(FakeWinDLL))
    reader = windows.WindowsProcessReader(1)
    assert reader.maps() == []
    reader.close()


def test_factory_returns_linux_reader_on_linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    reader = factory.create_process_reader(1)
    assert reader.platform == "linux"
    reader.close()


def test_factory_rejects_unknown_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "sunos5")
    with pytest.raises(OSError, match="Unsupported platform"):
        factory.create_process_reader(1)
