from __future__ import annotations

import struct
from abc import ABC, abstractmethod
from typing import ClassVar

from fm_ai.memory.regions import MemoryRegion


class ProcessMemoryReader(ABC):
    """FM26 process memory reader — primitive and FM-string decoding semantics.

    Java parity: ``read_u8/16/32/64``, ``read_i16/32``, ``qword_or_null``,
    ``read_fm_len_string``, ``read_fm_string_object``, ``MAX_USER_ADDRESS``.

    Subclasses must implement ``read_bytes`` and ``maps`` (and ``close``).
    The primitive helpers and FM string decoders are provided here so every
    consumer — Linux, Windows, and any future host — shares identical
    little-endian / pointer validation logic.
    """

    MAX_USER_ADDRESS: ClassVar[int] = 0x0000_7FFF_FFFF_FFFF

    pid: int
    platform: str

    @abstractmethod
    def read_bytes(self, address: int, size: int) -> bytes: ...

    @abstractmethod
    def maps(self) -> list[MemoryRegion]: ...

    @abstractmethod
    def close(self) -> None: ...

    # ------------------------------------------------------------------ primitives

    def read_u8(self, address: int) -> int:
        return int(self.read_bytes(address, 1)[0]) & 0xFF

    def read_u16(self, address: int) -> int:
        return int(struct.unpack("<H", self.read_bytes(address, 2))[0])

    def read_i16(self, address: int) -> int:
        return int(struct.unpack("<h", self.read_bytes(address, 2))[0])

    def read_u32(self, address: int) -> int:
        return int(struct.unpack("<I", self.read_bytes(address, 4))[0])

    def read_i32(self, address: int) -> int:
        return int(struct.unpack("<i", self.read_bytes(address, 4))[0])

    def read_u64(self, address: int) -> int:
        return int(struct.unpack("<Q", self.read_bytes(address, 8))[0])

    # ------------------------------------------------------------------ pointers

    def qword_or_null(self, address: int) -> int | None:
        """Return a 64-bit pointer if it is a plausible user-space address.

        Returns ``None`` for null / out-of-range / unreadable pointers — this
        mirrors the Java default and is the contract that callers (FM string
        decoder, managed-club reader) rely on for "follow the pointer or
        give up cleanly".
        """
        if address <= 0 or address > self.MAX_USER_ADDRESS:
            return None
        try:
            value = self.read_u64(address)
        except (OSError, struct.error, ValueError, RuntimeError):
            return None
        if value <= 0 or value > self.MAX_USER_ADDRESS:
            return None
        return value

    # ------------------------------------------------------------------ fm strings

    def read_fm_len_string(self, address: int, max_len: int) -> str | None:
        """Read an FM length-prefixed UTF-8 string at ``address``.

        FM stores strings as ``i32 length`` followed by ``length`` bytes of
        UTF-8. Bytes outside [9, 10, 13, 32..0xF4] are rejected because FM
        only emits readable text in this region.
        """
        if address <= 0 or address > self.MAX_USER_ADDRESS:
            return None
        try:
            size = self.read_i32(address)
        except (OSError, struct.error, ValueError, RuntimeError):
            return None
        if size <= 0 or size > max_len:
            return None
        try:
            data = self.read_bytes(address + 4, size)
        except (OSError, struct.error, ValueError, RuntimeError):
            return None
        for byte in data:
            value = byte & 0xFF
            if value not in (9, 10, 13) and (value < 32 or value >= 0xF5):
                return None
        return data.decode("utf-8")

    def read_fm_string_object(self, address: int, max_len: int) -> str | None:
        """Follow a pointer at ``address`` and read an FM length-prefixed string."""
        target = self.qword_or_null(address)
        if target is None:
            return None
        return self.read_fm_len_string(target, max_len)

    # ------------------------------------------------------------------ ctx

    def __enter__(self) -> ProcessMemoryReader:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()
