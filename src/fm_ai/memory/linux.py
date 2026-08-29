from __future__ import annotations

import ctypes
import os
from collections.abc import Callable
from pathlib import Path
from typing import cast

from fm_ai.memory.reader import ProcessMemoryReader
from fm_ai.memory.regions import MemoryRegion, ProcessInfo


class _IOVec(ctypes.Structure):
    _fields_ = [("iov_base", ctypes.c_void_p), ("iov_len", ctypes.c_size_t)]


def parse_maps(content: str) -> list[MemoryRegion]:
    regions = []
    for line in content.splitlines():
        parts = line.split(maxsplit=5)
        if len(parts) < 5:
            continue
        start_text, end_text = parts[0].split("-", 1)
        permissions = parts[1]
        regions.append(
            MemoryRegion(
                start=int(start_text, 16),
                end=int(end_text, 16),
                readable=permissions.startswith("r"),
                writable=len(permissions) > 1 and permissions[1] == "w",
                executable=len(permissions) > 2 and permissions[2] == "x",
                path=parts[5] if len(parts) == 6 else "",
            )
        )
    return regions


class LinuxProcessReader(ProcessMemoryReader):
    platform = "linux"

    def __init__(self, pid: int) -> None:
        if pid <= 0:
            raise ValueError("pid must be positive")
        self.pid = pid
        self._mem_fd: int | None = None

    @staticmethod
    def find_processes(query: str) -> list[ProcessInfo]:
        needle = query.casefold()
        matches: list[ProcessInfo] = []
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                name = (entry / "comm").read_text().strip()
                command = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
            except (OSError, UnicodeError):
                continue
            if needle in f"{name} {command}".casefold():
                matches.append(ProcessInfo(int(entry.name), name, command))
        return sorted(matches, key=lambda process: process.pid)

    def read_bytes(self, address: int, size: int) -> bytes:
        if address < 0:
            raise ValueError("address must be non-negative")
        if size < 0:
            raise ValueError("size must be non-negative")
        if size == 0:
            return b""
        buffer = ctypes.create_string_buffer(size)
        local = _IOVec(ctypes.cast(buffer, ctypes.c_void_p), size)
        remote = _IOVec(ctypes.c_void_p(address), size)
        libc = ctypes.CDLL(None, use_errno=True)
        process_vm_readv = getattr(libc, "process_vm_readv", None)
        if process_vm_readv is not None:
            process_vm_readv.argtypes = [
                ctypes.c_int,
                ctypes.POINTER(_IOVec),
                ctypes.c_ulong,
                ctypes.POINTER(_IOVec),
                ctypes.c_ulong,
                ctypes.c_ulong,
            ]
            process_vm_readv.restype = ctypes.c_ssize_t
            read = process_vm_readv(self.pid, ctypes.byref(local), 1, ctypes.byref(remote), 1, 0)
            if read == size:
                return buffer.raw
        if self._mem_fd is None:
            self._mem_fd = os.open(f"/proc/{self.pid}/mem", os.O_RDONLY)
        pread = cast(Callable[[int, int, int], bytes], os.__dict__["pread"])
        data = pread(self._mem_fd, size, address)
        if len(data) != size:
            raise OSError(f"short read at 0x{address:x}: requested {size}, read {len(data)}")
        return data

    def maps(self) -> list[MemoryRegion]:
        return parse_maps(Path(f"/proc/{self.pid}/maps").read_text())

    def close(self) -> None:
        if self._mem_fd is not None:
            os.close(self._mem_fd)
            self._mem_fd = None
