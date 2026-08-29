from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MemoryRegion:
    start: int
    end: int
    readable: bool
    writable: bool = False
    executable: bool = False
    path: str | None = None

    @property
    def size(self) -> int:
        return max(0, self.end - self.start)

    def contains(self, address: int, size: int = 1) -> bool:
        return size >= 0 and self.start <= address and address + size <= self.end


@dataclass(frozen=True, slots=True)
class ProcessInfo:
    pid: int
    name: str
    cmdline: str = ""
