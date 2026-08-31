from __future__ import annotations

import struct
from dataclasses import dataclass

from fm_ai.tactic.fixtures import build_fmf_payload, build_tactic_payload
from fm_ai.tactic.fm26_decoder import DecodedTactic, Fm26TacticDecoder

try:  # pragma: no cover - import-time detection of the optional zstd dep
    import zstandard

    _ZSTD: zstandard.ZstdDecompressor | None = zstandard.ZstdDecompressor()
except ImportError:  # pragma: no cover - exercised only when crypto extras are off
    _ZSTD = None


_AFE_MAGIC = bytes((2, 1, ord("a"), ord("f"), ord("e"), ord(".")))
_CATALOG_MAGIC = bytes((2, 1, ord("f"), ord("m"), ord("f"), ord("."), 8, 0, 0))
_ARCHIVE_DATA_OFFSET = 26
_MAX_RESOURCE_SIZE = 32 * 1024 * 1024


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


@dataclass(frozen=True, slots=True)
class _CatalogDirectory:
    name: str
    files: list[_CatalogFile]
    directories: list[_CatalogDirectory]

    def all_files(self) -> list[_CatalogFile]:
        result = list(self.files)
        for child in self.directories:
            result.extend(child.all_files())
        return result


@dataclass(frozen=True, slots=True)
class FmfMetadata:
    internal_name: str
    resources: list[str]
    tactic: DecodedTactic


class FmfTacticParser:
    """Parse an FMF archive containing a single tactic resource."""

    def __init__(self, decoder: Fm26TacticDecoder | None = None) -> None:
        self._decoder = decoder or Fm26TacticDecoder()

    def parse(self, archive: bytes) -> FmfMetadata:
        if len(archive) < _ARCHIVE_DATA_OFFSET or not _matches_at(archive, 0, _AFE_MAGIC):
            raise ValueError("This is not a supported Football Manager FMF archive")

        catalog_offset = self._catalog_offset(archive)
        catalog_payload = archive[catalog_offset + len(_CATALOG_MAGIC) :]
        catalog = self._decompress(catalog_payload, -1, "FMF archive index")
        root = self._parse_catalog(catalog)
        resources = root.all_files()
        tactic_resource = next(
            (file for file in resources if file.extension.lower() == ".tac"),
            None,
        )
        if tactic_resource is None:
            raise ValueError("The FMF archive contains no tactic resource")

        tactic_bytes = self._extract_resource(archive, tactic_resource)
        decoded = self._decoder.decode(tactic_bytes)
        return FmfMetadata(
            internal_name=root.name,
            resources=[resource.file_name for resource in resources],
            tactic=decoded,
        )

    @staticmethod
    def _catalog_offset(archive: bytes) -> int:
        relative = int.from_bytes(archive[9:17], "little", signed=True)
        offset = 9 + relative
        if (
            offset < _ARCHIVE_DATA_OFFSET
            or offset > len(archive) - len(_CATALOG_MAGIC)
            or not _matches_at(archive, offset, _CATALOG_MAGIC)
        ):
            raise ValueError("The FMF archive index could not be found")
        return offset

    @staticmethod
    def _parse_catalog(catalog: bytes) -> _CatalogDirectory:
        try:
            cursor = _CatalogCursor(catalog)
            root_name = cursor.string()
            root = cursor.directory(root_name, "")
            if not root.all_files():
                raise ValueError("The FMF archive index contains no resources")
            return root
        except (IndexError, ValueError, struct.error) as exc:
            raise ValueError("The FMF archive index is damaged or unsupported") from exc

    @staticmethod
    def _extract_resource(archive: bytes, resource: _CatalogFile) -> bytes:
        absolute_offset = _ARCHIVE_DATA_OFFSET + resource.offset
        end = absolute_offset + resource.stored_length
        if (
            resource.stored_length < 8
            or absolute_offset < _ARCHIVE_DATA_OFFSET
            or end > len(archive)
            or resource.raw_length > _MAX_RESOURCE_SIZE
        ):
            raise ValueError("The tactic resource has invalid archive bounds")
        key_length = _int_le(archive, absolute_offset)
        iv_length = _int_le(archive, absolute_offset + 4)
        ciphertext_offset = absolute_offset + 8 + key_length + iv_length
        ciphertext_length = resource.stored_length - (ciphertext_offset - absolute_offset)
        if key_length != 16 or iv_length != 16 or ciphertext_length <= 0:
            raise ValueError("The tactic resource uses an unsupported encryption header")
        key = archive[absolute_offset + 8 : absolute_offset + 8 + key_length]
        iv = archive[absolute_offset + 8 + key_length : absolute_offset + 8 + key_length + iv_length]
        ciphertext = archive[ciphertext_offset : ciphertext_offset + ciphertext_length]
        compressed = _aes_ctr_decrypt(ciphertext, key, iv)
        return FmfTacticParser._decompress(compressed, resource.raw_length, "tactic resource")

    @staticmethod
    def _decompress(payload: bytes, expected_length: int, description: str) -> bytes:
        if _ZSTD is None:  # pragma: no cover - exercised only on minimal installs
            raise RuntimeError("zstandard is required to decode FMF archives")
        try:
            result = _ZSTD.decompress(payload, max_output_size=_MAX_RESOURCE_SIZE)
        except zstandard.ZstdError as exc:
            raise ValueError(f"The {description} is damaged or unsupported") from exc
        if len(result) > _MAX_RESOURCE_SIZE:
            raise ValueError(f"{description} is too large")
        if expected_length >= 0 and len(result) != expected_length:
            raise ValueError(f"{description} has an unexpected uncompressed size")
        return result


def _aes_ctr_decrypt(ciphertext: bytes, key: bytes, iv: bytes) -> bytes:
    from Crypto.Cipher import AES  # local import keeps the parser import-safe

    cipher = AES.new(key, AES.MODE_CTR, nonce=b"", initial_value=int.from_bytes(iv, "big"))
    return cipher.decrypt(ciphertext)


def _int_le(payload: bytes, offset: int) -> int:
    if offset < 0 or offset > len(payload) - 4:
        raise IndexError(offset)
    return int.from_bytes(payload[offset : offset + 4], "little", signed=False)


def _long_le(payload: bytes, offset: int) -> int:
    if offset < 0 or offset > len(payload) - 8:
        raise IndexError(offset)
    return int.from_bytes(payload[offset : offset + 8], "little", signed=True)


def _matches_at(payload: bytes, offset: int, expected: bytes) -> bool:
    if offset < 0 or offset > len(payload) - len(expected):
        return False
    return payload[offset : offset + len(expected)] == expected


class _CatalogCursor:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload
        self.offset = 0

    def directory(self, name: str, path: str) -> _CatalogDirectory:
        file_count = self._count()
        files: list[_CatalogFile] = []
        for _ in range(file_count):
            base_name = self.string()
            extension = self.string()
            data_offset = self.long_value()
            stored_length = self.long_value()
            raw_length = self.long_value()
            self._skip(16)
            files.append(_CatalogFile(path, base_name, extension, data_offset, stored_length, raw_length))
        directory_count = self._count()
        directories: list[_CatalogDirectory] = []
        for _ in range(directory_count):
            child_name = self.string()
            directories.append(self.directory(child_name, f"{path}{child_name}/"))
        return _CatalogDirectory(name, files, directories)

    def _count(self) -> int:
        value = self.integer()
        if value < 0 or value > 10_000:
            raise ValueError("The FMF archive index contains an invalid item count")
        return value

    def string(self) -> str:
        length = self.integer()
        if length < 0 or length > 4096 or self.offset > len(self.payload) - length:
            raise IndexError(self.offset)
        value = self.payload[self.offset : self.offset + length].decode("utf-8")
        self.offset += length
        return value

    def integer(self) -> int:
        value = _int_le(self.payload, self.offset)
        self.offset += 4
        return value

    def long_value(self) -> int:
        value = _long_le(self.payload, self.offset)
        self.offset += 8
        return value

    def _skip(self, length: int) -> None:
        if length < 0 or self.offset > len(self.payload) - length:
            raise IndexError(self.offset)
        self.offset += length


def build_test_fmf(name: str) -> bytes:
    """Build a fixture FMF archive encoding a known tactic payload.

    Used by tests and the round-trip property suite; mirrors the layout
    built by the Java ``FmfTacticParserTest.fmf()`` helper exactly.
    """

    return build_fmf_payload(name, build_tactic_payload(name))
