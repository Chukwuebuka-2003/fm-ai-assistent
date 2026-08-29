from __future__ import annotations

import ctypes
import os
from typing import Any, cast

from fm_ai.memory.reader import ProcessMemoryReader
from fm_ai.memory.regions import MemoryRegion

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010


class WindowsProcessReader(ProcessMemoryReader):
    platform = "windows"

    def __init__(self, pid: int) -> None:
        if os.name != "nt":
            raise OSError("WindowsProcessReader is available only on Windows")
        if ctypes.sizeof(ctypes.c_void_p) != 8:
            raise OSError("A 64-bit Python runtime is required to read FM26")
        self.pid = pid
        win_dll = cast(Any, ctypes.__dict__["WinDLL"])
        self._kernel32 = win_dll("kernel32", use_last_error=True)
        self._handle = self._kernel32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
        if not self._handle:
            self._raise_last_error()

    def read_bytes(self, address: int, size: int) -> bytes:
        if size < 0:
            raise ValueError("size must be non-negative")
        if size == 0:
            return b""
        buffer = ctypes.create_string_buffer(size)
        read = ctypes.c_size_t()
        success = self._kernel32.ReadProcessMemory(
            self._handle, ctypes.c_void_p(address), buffer, size, ctypes.byref(read)
        )
        if not success or read.value != size:
            self._raise_last_error()
        return buffer.raw

    def maps(self) -> list[MemoryRegion]:
        return []

    def close(self) -> None:
        if self._handle:
            if not self._kernel32.CloseHandle(self._handle):
                self._raise_last_error()
            self._handle = None

    def __enter__(self) -> WindowsProcessReader:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    @staticmethod
    def _raise_last_error() -> None:
        get_last_error = cast(Any, ctypes.__dict__["get_last_error"])
        win_error = cast(Any, ctypes.__dict__["WinError"])
        raise win_error(get_last_error())
