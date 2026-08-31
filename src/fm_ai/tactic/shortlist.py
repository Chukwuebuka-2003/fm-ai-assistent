from __future__ import annotations

import os
import struct
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import zstandard
from Crypto.Cipher import AES

AFE_MAGIC = bytes((2, 1)) + b"afe." + bytes((8, 0, 0))
CATALOG_MAGIC = bytes((2, 1)) + b"fmf." + bytes((8, 0, 0))
SHORTLIST_MAGIC = bytes((3, 1)) + b"fls."
DETAILS_MAGIC = bytes((3, 1)) + b"moa." + bytes((4, 0))
IMAGE = bytes((1, 0, 0, 0, 0, 0, 0, 0, 0, 0))
DETAILS_SUFFIX = bytes(
    (2, 0, 1, 0, 2, 0xCD, 0xC7, 0xD3, 0x11, 1, 0, 0x10, 1, 0x0B, 0x6D, 7, 0x2E, 1, 0xB6, 0x64, 0x0B, 0x5E)
)
ARCHIVE_DATA_OFFSET = 26
MAX_RESOURCE_SIZE = 32 * 1024 * 1024
MAX_PLAYERS = 10_000
MAX_UNIQUE_ID = 0xFFFF_FFFF
EMPTY_RESOURCE_TIMESTAMP = -62_135_596_800
FM26_DATABASE_VERSION = 0x006281A3


def _i32(value: int) -> bytes:
    return struct.pack("<I", value & 0xFFFF_FFFF)


def _i64(value: int) -> bytes:
    return struct.pack("<q", value)


def _string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return _i32(len(encoded)) + encoded


def _compress(data: bytes) -> bytes:
    return zstandard.ZstdCompressor().compress(data)


def _decompress(data: bytes, expected: int = -1) -> bytes:
    result = zstandard.ZstdDecompressor().decompress(data, max_output_size=MAX_RESOURCE_SIZE)
    if len(result) > MAX_RESOURCE_SIZE or (expected >= 0 and len(result) != expected):
        raise ValueError("FMF resource has an unexpected uncompressed size")
    return result


def _crypt(data: bytes, key: bytes, iv: bytes) -> bytes:
    return AES.new(key, AES.MODE_CTR, nonce=b"", initial_value=int.from_bytes(iv, "big")).encrypt(data)


@dataclass(frozen=True, slots=True)
class Shortlist:
    name: str
    database_version: int
    player_unique_ids: tuple[int, ...]
    resources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Resource:
    directory: str
    base_name: str
    extension: str
    raw_length: int
    stored: bytes
    offset: int = 0

    @property
    def file_name(self) -> str:
        return f"{self.directory}{self.base_name}{self.extension}"


@dataclass(frozen=True, slots=True)
class _CatalogFile:
    directory: str
    base_name: str
    extension: str
    offset: int
    stored_length: int
    raw_length: int

    @property
    def file_name(self) -> str:
        return f"{self.directory}{self.base_name}{self.extension}"


class _Cursor:
    def __init__(self, data: bytes, offset: int = 0) -> None:
        self.data = data
        self.offset = offset

    def take(self, size: int) -> bytes:
        if size < 0 or self.offset + size > len(self.data):
            raise ValueError("FMF archive is damaged")
        result = self.data[self.offset : self.offset + size]
        self.offset += size
        return result

    def integer(self) -> int:
        return int(struct.unpack("<I", self.take(4))[0])

    def signed_integer(self) -> int:
        return int(struct.unpack("<i", self.take(4))[0])

    def long(self) -> int:
        return int(struct.unpack("<q", self.take(8))[0])

    def string(self) -> str:
        length = self.integer()
        if length > 4096:
            raise ValueError("FMF string is too long")
        return self.take(length).decode("utf-8")


class FmfShortlistFile:
    def __init__(self, random_bytes: Callable[[int], bytes] = os.urandom) -> None:
        self.random_bytes = random_bytes

    def write(self, shortlist_name: str, player_unique_ids: Sequence[int]) -> bytes:
        name = self._require_name(shortlist_name)
        unique_ids = self._require_ids(player_unique_ids)
        resources = [
            self._resource("_data/", "details", ".aom", self._details(name)),
            self._resource("", "image", ".img", IMAGE),
            self._resource("", name, ".slf", self._shortlist(name, unique_ids)),
        ]
        positioned: list[_Resource] = []
        offset = 0
        for resource in resources:
            positioned.append(
                _Resource(
                    resource.directory,
                    resource.base_name,
                    resource.extension,
                    resource.raw_length,
                    resource.stored,
                    offset,
                )
            )
            offset += len(resource.stored)
        catalog = _compress(self._catalog(name, positioned))
        catalog_offset = ARCHIVE_DATA_OFFSET + offset
        header = bytearray(ARCHIVE_DATA_OFFSET)
        header[: len(AFE_MAGIC)] = AFE_MAGIC
        header[9:17] = _i64(catalog_offset - 9)
        header[17] = 0x11
        header[25] = 3
        return bytes(header) + b"".join(resource.stored for resource in positioned) + CATALOG_MAGIC + catalog

    def read(self, archive: bytes) -> Shortlist:
        files = self._read_catalog(archive)
        shortlist_file = next((file for file in files if file.extension.lower() == ".slf"), None)
        if shortlist_file is None:
            raise ValueError("The FMF archive contains no player shortlist resource")
        raw = self._extract(archive, shortlist_file)
        if len(raw) < 18 or not raw.startswith(SHORTLIST_MAGIC):
            raise ValueError("The embedded data is not a supported FM26 player shortlist")
        database_version = struct.unpack_from("<I", raw, 9)[0]
        cursor = _Cursor(raw, 13)
        name = cursor.string()
        count = cursor.signed_integer()
        if count < 0 or count > MAX_PLAYERS or len(raw) - cursor.offset < count * 4:
            raise ValueError("The embedded player shortlist is damaged")
        ids = tuple(cursor.integer() for _ in range(count))
        return Shortlist(name, database_version, ids, tuple(file.file_name for file in files))

    def _resource(self, directory: str, base_name: str, extension: str, raw: bytes) -> _Resource:
        key, iv = self.random_bytes(16), self.random_bytes(16)
        if len(key) != 16 or len(iv) != 16:
            raise ValueError("random_bytes must return the requested number of bytes")
        ciphertext = _crypt(_compress(raw), key, iv)
        stored = _i32(16) + _i32(16) + key + iv + ciphertext
        return _Resource(directory, base_name, extension, len(raw), stored)

    @staticmethod
    def _shortlist(name: str, ids: tuple[int, ...]) -> bytes:
        return (
            SHORTLIST_MAGIC
            + bytes((2, 0, 1))
            + _i32(FM26_DATABASE_VERSION)
            + _string(name)
            + _i32(len(ids))
            + b"".join(_i32(value) for value in ids)
            + b"\0"
        )

    @staticmethod
    def _details(name: str) -> bytes:
        data = (
            DETAILS_MAGIC + _string("PLAYER_SHORTLIST_TYPE_HANDLER") + _string(name) + bytes(10) + bytes((0xFF,)) * 16
        )
        return data + _string("FM AI Assistent") + DETAILS_SUFFIX

    @staticmethod
    def _catalog_file(resource: _Resource) -> bytes:
        return (
            _string(resource.base_name)
            + _string(resource.extension)
            + _i64(resource.offset)
            + _i64(len(resource.stored))
            + _i64(resource.raw_length)
            + _i64(EMPTY_RESOURCE_TIMESTAMP) * 2
        )

    def _catalog(self, name: str, resources: list[_Resource]) -> bytes:
        by_name = {resource.file_name: resource for resource in resources}
        return (
            _string(name)
            + _i32(2)
            + self._catalog_file(by_name["image.img"])
            + self._catalog_file(next(resource for resource in resources if resource.extension == ".slf"))
            + _i32(1)
            + _string("_data")
            + _i32(1)
            + self._catalog_file(by_name["_data/details.aom"])
            + _i32(0)
        )

    def _read_catalog(self, archive: bytes) -> list[_CatalogFile]:
        if len(archive) < ARCHIVE_DATA_OFFSET or not archive.startswith(AFE_MAGIC) or archive[25] != 3:
            raise ValueError("This is not a supported Football Manager FMF archive")
        absolute = 9 + struct.unpack_from("<q", archive, 9)[0]
        if (
            absolute < ARCHIVE_DATA_OFFSET
            or absolute + len(CATALOG_MAGIC) > len(archive)
            or archive[absolute : absolute + len(CATALOG_MAGIC)] != CATALOG_MAGIC
        ):
            raise ValueError("The FMF archive index could not be found")
        catalog = _decompress(archive[absolute + len(CATALOG_MAGIC) :])
        cursor = _Cursor(catalog)
        cursor.string()
        return self._read_directory(cursor, "")

    def _read_directory(self, cursor: _Cursor, path: str) -> list[_CatalogFile]:
        count = cursor.signed_integer()
        if count < 0 or count > MAX_PLAYERS:
            raise ValueError("The FMF archive index contains an invalid item count")
        files = []
        for _ in range(count):
            base_name, extension = cursor.string(), cursor.string()
            offset, stored_length, raw_length = cursor.long(), cursor.long(), cursor.long()
            cursor.take(16)
            files.append(_CatalogFile(path, base_name, extension, offset, stored_length, raw_length))
        directory_count = cursor.signed_integer()
        if directory_count < 0 or directory_count > MAX_PLAYERS:
            raise ValueError("The FMF archive index contains an invalid item count")
        for _ in range(directory_count):
            child = cursor.string()
            files.extend(self._read_directory(cursor, f"{path}{child}/"))
        return files

    @staticmethod
    def _extract(archive: bytes, resource: _CatalogFile) -> bytes:
        absolute = ARCHIVE_DATA_OFFSET + resource.offset
        end = absolute + resource.stored_length
        if (
            resource.stored_length < 8
            or absolute < ARCHIVE_DATA_OFFSET
            or end > len(archive)
            or resource.raw_length > MAX_RESOURCE_SIZE
        ):
            raise ValueError("The shortlist resource has invalid archive bounds")
        cursor = _Cursor(archive[absolute:end])
        key_length, iv_length = cursor.integer(), cursor.integer()
        if key_length != 16 or iv_length != 16:
            raise ValueError("The shortlist resource uses an unsupported encryption header")
        key, iv = cursor.take(key_length), cursor.take(iv_length)
        compressed = _crypt(cursor.take(len(cursor.data) - cursor.offset), key, iv)
        return _decompress(compressed, resource.raw_length)

    @staticmethod
    def _require_name(name: str) -> str:
        stripped = name.strip() if name else ""
        if not stripped:
            raise ValueError("shortlistName is required")
        if len(stripped.encode("utf-8")) > 200:
            raise ValueError("shortlistName is too long")
        return stripped

    @staticmethod
    def _require_ids(ids: Sequence[int]) -> tuple[int, ...]:
        if not ids:
            raise ValueError("At least one player unique ID is required")
        unique = tuple(dict.fromkeys(ids))
        if len(unique) > MAX_PLAYERS:
            raise ValueError(f"A shortlist may contain at most {MAX_PLAYERS} players")
        if any(value <= 0 or value > MAX_UNIQUE_ID for value in unique):
            raise ValueError("Player unique IDs must be unsigned 32-bit values")
        return unique


def write_shortlist(path: Path, name: str, ids: Sequence[int]) -> None:
    path.write_bytes(FmfShortlistFile().write(name, ids))
