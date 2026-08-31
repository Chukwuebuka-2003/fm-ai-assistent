"""Port of Java ``ProcessMemoryReader`` semantics — primitives + FM strings."""

import struct

import pytest

from fm_ai.memory.reader import ProcessMemoryReader
from fm_ai.memory.regions import MemoryRegion


class FakeReader(ProcessMemoryReader):
    """Memory-backed fake — mirrors Java ``FakeMemory`` from the parity tests."""

    def __init__(self, pid: int = 1, platform: str = "test") -> None:
        self.pid = pid
        self.platform = platform
        self._memory: dict[int, int] = {}
        self._maps: list[MemoryRegion] = []
        self._closed = False

    def put_bytes(self, address: int, data: bytes) -> None:
        for index, byte in enumerate(data):
            self._memory[address + index] = byte

    def put_u8(self, address: int, value: int) -> None:
        self._memory[address] = value & 0xFF

    def put_u16(self, address: int, value: int) -> None:
        self.put_bytes(address, struct.pack("<H", value))

    def put_u32(self, address: int, value: int) -> None:
        self.put_bytes(address, struct.pack("<I", value))

    def put_u64(self, address: int, value: int) -> None:
        self.put_bytes(address, struct.pack("<Q", value))

    def put_i32(self, address: int, value: int) -> None:
        self.put_bytes(address, struct.pack("<i", value))

    def put_string(self, address: int, text: str) -> None:
        encoded = text.encode("utf-8")
        self.put_i32(address, len(encoded))
        self.put_bytes(address + 4, encoded)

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


def test_primitive_readers_use_little_endian_layout() -> None:
    reader = FakeReader()
    reader.put_u8(0x100, 0xAB)
    reader.put_u16(0x200, 0xCAFE)
    reader.put_u32(0x300, 0xDEADBEEF)
    reader.put_u64(0x400, 0x0123456789ABCDEF)

    assert reader.read_u8(0x100) == 0xAB
    assert reader.read_u16(0x200) == 0xCAFE
    assert reader.read_i16(0x200) == -0x3502  # little-endian signed: 0xCAFE -> -0x3502
    assert reader.read_u32(0x300) == 0xDEADBEEF
    assert reader.read_u64(0x400) == 0x0123456789ABCDEF


def test_qword_or_null_returns_none_for_unreadable_or_null_pointers() -> None:
    reader = FakeReader()
    reader.put_u64(0x100, 0xCAFE)
    reader.put_u64(0x200, 0)
    reader.put_u64(0x300, ProcessMemoryReader.MAX_USER_ADDRESS + 1)

    assert reader.qword_or_null(0) is None
    assert reader.qword_or_null(-1) is None
    assert reader.qword_or_null(0x100) == 0xCAFE
    assert reader.qword_or_null(0x200) is None  # null
    assert reader.qword_or_null(0x300) is None  # out of range
    assert reader.qword_or_null(0x1000) is None  # unmapped


def test_qword_or_null_swallows_read_errors() -> None:
    reader = FakeReader()
    # No data at 0x9000 → read_bytes raises OSError
    assert reader.qword_or_null(0x9000) is None


def test_read_fm_len_string_validates_byte_range() -> None:
    reader = FakeReader()
    reader.put_string(0x100, "Jelmer Bouma")
    # 0x00 inside a string body is invalid (control char < 32)
    reader.put_i32(0x200, 4)
    reader.put_bytes(0x204, b"ab\x00d")

    assert reader.read_fm_len_string(0x100, 64) == "Jelmer Bouma"
    assert reader.read_fm_len_string(0x200, 64) is None


def test_read_fm_len_string_returns_none_for_oversized_or_nonpositive() -> None:
    reader = FakeReader()
    reader.put_i32(0x100, 0)
    reader.put_i32(0x200, -1)
    reader.put_i32(0x300, 100_000)

    assert reader.read_fm_len_string(0x100, 64) is None
    assert reader.read_fm_len_string(0x200, 64) is None
    assert reader.read_fm_len_string(0x300, 64) is None


def test_read_fm_string_object_follows_pointer_chain() -> None:
    reader = FakeReader()
    reader.put_u64(0x100, 0xDEAD)  # pointer → string object
    reader.put_string(0xDEAD, "sc Heerenveen")

    assert reader.read_fm_string_object(0x100, 64) == "sc Heerenveen"
    assert reader.read_fm_string_object(0x9000, 64) is None
    assert reader.read_fm_string_object(0x200, 64) is None


def test_unmapped_reads_raise_oserror() -> None:
    reader = FakeReader()
    with pytest.raises(OSError):
        reader.read_u32(0xFFFF)
