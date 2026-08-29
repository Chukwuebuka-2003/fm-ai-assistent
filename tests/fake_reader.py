"""Shared FakeReader used across memory-related parity tests."""

import struct

from fm_ai.memory.reader import ProcessMemoryReader
from fm_ai.memory.regions import MemoryRegion


class FakeReader(ProcessMemoryReader):
    """Minimal map-backed implementation of ``ProcessMemoryReader`` for tests.

    The test suite in ``src/test/java/com/github/fmaiassistent/`` uses
    several bespoke fakes (GameDateFinderTest.FakeReader, ManagedClubMemoryReaderTest.FakeMemory).
    They all share the same shape: a sparse byte map keyed by absolute address.
    Consolidating them here keeps the Python parity tests consistent.
    """

    def __init__(self, pid: int = 1, platform: str = "linux") -> None:
        self.pid = pid
        self.platform = platform
        self._memory: dict[int, int] = {}
        self._maps: list[MemoryRegion] = []
        self._closed = False

    # ---------------------------------------------------------------- write

    def put_bytes(self, address: int, data: bytes) -> None:
        for index, byte in enumerate(data):
            self._memory[address + index] = byte

    def put_u8(self, address: int, value: int) -> None:
        self._memory[address] = value & 0xFF

    def put_u16(self, address: int, value: int) -> None:
        self.put_bytes(address, struct.pack("<H", value & 0xFFFF))

    def put_u32(self, address: int, value: int) -> None:
        self.put_bytes(address, struct.pack("<I", value & 0xFFFFFFFF))

    def put_u64(self, address: int, value: int) -> None:
        self.put_bytes(address, struct.pack("<Q", value & 0xFFFFFFFFFFFFFFFF))

    def put_i32(self, address: int, value: int) -> None:
        self.put_bytes(address, struct.pack("<i", value))

    def put_string(self, address: int, text: str) -> None:
        encoded = text.encode("utf-8")
        self.put_i32(address, len(encoded))
        self.put_bytes(address + 4, encoded)

    def put_pointer_to_string(self, reference_address: int, string_address: int, text: str) -> None:
        self.put_u64(reference_address, string_address)
        self.put_string(string_address, text)

    def remove(self, address: int, size: int) -> None:
        for index in range(size):
            self._memory.pop(address + index, None)

    def set_maps(self, regions: list[MemoryRegion]) -> None:
        self._maps = list(regions)

    # ---------------------------------------------------------------- reader

    def read_bytes(self, address: int, size: int) -> bytes:
        if size < 0:
            raise ValueError("size must be non-negative")
        if size == 0:
            return b""
        result = bytearray(size)
        for index in range(size):
            value = self._memory.get(address + index)
            if value is None:
                raise OSError(f"unmapped test address 0x{address + index:x}")
            result[index] = value
        return bytes(result)

    def maps(self) -> list[MemoryRegion]:
        return list(self._maps)

    def close(self) -> None:
        self._closed = True
