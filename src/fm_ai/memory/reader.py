from __future__ import annotations

from typing import Protocol

from fm_ai.memory.regions import MemoryRegion


class ProcessMemoryReader(Protocol):
    pid: int
    platform: str

    def read_bytes(self, address: int, size: int) -> bytes: ...
    def maps(self) -> list[MemoryRegion]: ...
    def close(self) -> None: ...
