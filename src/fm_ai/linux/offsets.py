from __future__ import annotations

import bisect
import struct
from dataclasses import dataclass

from fm_ai.memory.reader import ProcessMemoryReader
from fm_ai.memory.regions import MemoryRegion

#: Default FM26 build probed when callers do not know the running build yet.
DEFAULT_BUILD = 0x238BDD
#: Canonical slot name for the people table used by every FM extractor.
PEOPLE_SLOT = "PeopleOffset"

_MAX_SCAN_REGION_SIZE = 80_000_000
_GAME_PLUGIN_SCAN_RANGE = 0x0520_0000
_MIN_VALID_TABLE_SCORE = 35

#: Mapping from FM build hash (u32) to the table-base RVA inside game_plugin.dll.
#: Mirrors the Java constant 1:1 — keep in sync when Sports Interactive ships a
#: new build.
_BUILD_TO_TABLE_RVA: dict[int, int] = {
    0x21EECD: 0x4DF03B0,
    0x21F273: 0x4DF13B0,
    0x21F34C: 0x4D12100,
    0x21F739: 0x4DF23F0,
    0x21FE2E: 0x4DF23F0,
    0x21FF70: 0x4DF23F0,
    0x2202D1: 0x4DF33F0,
    0x2202DA: 0x4DF4420,
    0x2202DB: 0x4D2B270,
    0x220CA2: 0x4DF9330,
    0x220CA3: 0x4D31180,
    0x22191E: 0x4E05340,
    0x22191F: 0x4D3D1D0,
    0x221920: 0x4D250A0,
    0x222A65: 0x4E0D350,
    0x222A9E: 0x4E0D350,
    0x222AD8: 0x4D461F0,
    0x2241D3: 0x4D6B530,
    0x2242F0: 0x4E4B7C0,
    0x2243A4: 0x4E4B7C0,
    0x2243A5: 0x4D84660,
    0x224C5B: 0x4E54940,
    0x224DBF: 0x4E56940,
    0x224DC0: 0x4D8F7A0,
    0x226A5A: 0x4D024C0,
    0x226BA1: 0x4DE1760,
    0x226BA2: 0x4D1A5F0,
    0x228BDB: 0x4D1B4F0,
    0x2291C7: 0x4DFA780,
    0x2291C8: 0x4D33610,
    0x22973C: 0x4DFA780,
    0x22973D: 0x4D34610,
    0x22B6FF: 0x4DFC0C0,
    0x22B700: 0x4D35F70,
    0x22B701: 0x4D1CE40,
    0x22BC1F: 0x4DFC0C0,
    0x22BC20: 0x4D34F70,
    0x22D6E7: 0x4DF9CA0,
    0x22D6E8: 0x4D32B40,
    0x22D6E9: 0x4D19A10,
    0x22E3EF: 0x4DF9CA0,
    0x22E5FD: 0x4D19A10,
    0x235144: 0x4E47490,
    0x235145: 0x4D80320,
    0x235D1D: 0x4D67200,
    0x238BDD: 0x4E49490,
    0x238BDE: 0x4D81320,
    0x238CF5: 0x4D69200,
}

#: RVA of the current in-game date (two u16s: day | year) per build.
_BUILD_TO_CURRENT_DATE_RVA: dict[int, int] = {0x238BDD: 0x4DF3C18}

#: RVA of the current human-manager person record per build. Build-gated
#: because a stale pointer here could silently attach the wrong club context.
_BUILD_TO_CURRENT_HUMAN_MANAGER_RVA: dict[int, int] = {0x238BDD: 0x4E37CA8}

#: Order matters: slot names are exposed externally.
_SLOTS: dict[str, int] = {
    "CityOffset": 0x0F0,
    "ClubOffset": 0x0F8,
    "CompetitionOffset": 0x100,
    "ContinentOffset": 0x108,
    "NationOffset": 0x110,
    "CurrencyOffset": 0x118,
    "PeopleOffset": 0x150,
    "RegionOffset": 0x160,
    "StadiumOffset": 0x168,
    "TeamOffset": 0x180,
    "AgreementOffset": 0x1A0,
}

_DETECTED_TABLE_BASES: dict[tuple[int, int], int] = {}


@dataclass(frozen=True, slots=True)
class Bounds:
    """Start / end of a single FM table region."""

    start: int
    end: int

    @property
    def count(self) -> int:
        return (self.end - self.start) // 8


def table_rva(build: int) -> int:
    """Return the known table RVA for ``build`` or raise ``ValueError``."""
    try:
        return _BUILD_TO_TABLE_RVA[build]
    except KeyError as exc:
        raise ValueError(f"unknown build 0x{build:X}") from exc


def current_date_rva(build: int) -> int | None:
    """Return the date RVA for ``build`` if it is known, else ``None``."""
    return _BUILD_TO_CURRENT_DATE_RVA.get(build)


def current_human_manager_rva(build: int) -> int | None:
    """Return the human-manager RVA for ``build`` if it is known, else ``None``."""
    return _BUILD_TO_CURRENT_HUMAN_MANAGER_RVA.get(build)


def find_game_plugin_base(reader: ProcessMemoryReader) -> int:
    """Return the lowest mapped start address for ``game_plugin.dll``.

    Mirrors the Java behaviour exactly: scans the process maps, picks the
    first region whose path contains ``game_plugin.dll`` and returns its
    start. Raises ``OSError`` if no such region exists.
    """
    for region in reader.maps():
        if region.path and "game_plugin.dll" in region.path:
            return region.start
    raise OSError("game_plugin.dll not found in maps")


def people_bounds(reader: ProcessMemoryReader, build: int, game_plugin_base: int | None) -> Bounds:
    return table_bounds(reader, build, game_plugin_base, PEOPLE_SLOT)


def table_bounds(
    reader: ProcessMemoryReader,
    build: int,
    game_plugin_base: int | None,
    slot_name: str,
) -> Bounds:
    """Resolve a slot's [start, end) bounds inside game_plugin.dll."""
    if slot_name not in _SLOTS:
        raise ValueError(f"unknown table slot: {slot_name}")
    base = find_game_plugin_base(reader) if game_plugin_base is None else game_plugin_base
    table_base = _find_offset_table_base(reader, build, base)
    slot = _SLOTS[slot_name]
    slot_ptr = reader.read_u64(table_base + slot)
    offset_value = reader.read_u64(slot_ptr + 0x80)
    start = reader.read_u64(offset_value)
    end = reader.read_u64(offset_value + 8)
    return Bounds(start, end)


def _find_offset_table_base(reader: ProcessMemoryReader, build: int, game_plugin_base: int) -> int:
    cache_key = (reader.pid, game_plugin_base)
    cached = _DETECTED_TABLE_BASES.get(cache_key)
    if cached is not None and _table_score(reader, cached) >= _MIN_VALID_TABLE_SCORE:
        return cached

    known_rva = _BUILD_TO_TABLE_RVA.get(build)
    if known_rva is not None:
        candidate = game_plugin_base + known_rva
        if _table_score(reader, candidate) >= _MIN_VALID_TABLE_SCORE:
            _DETECTED_TABLE_BASES[cache_key] = candidate
            return candidate

    detected = _scan_offset_table_base(reader, game_plugin_base)
    _DETECTED_TABLE_BASES[cache_key] = detected
    return detected


def _scan_offset_table_base(reader: ProcessMemoryReader, game_plugin_base: int) -> int:
    maps = sorted(
        (region for region in reader.maps() if region.readable),
        key=lambda region: region.start,
    )
    plugin_regions = [
        region
        for region in maps
        if region.start >= game_plugin_base
        and region.start < game_plugin_base + _GAME_PLUGIN_SCAN_RANGE
        and region.size <= _MAX_SCAN_REGION_SIZE
    ]
    plugin_regions.sort(key=lambda region: (not region.writable, region.size))

    max_slot = max(_SLOTS.values())
    best_table = 0
    best_score = 0
    for region in plugin_regions:
        try:
            data = reader.read_bytes(region.start, region.size)
        except (OSError, OverflowError, ValueError):
            continue
        if len(data) < max_slot + 8:
            continue
        try:
            max_offset = len(data) - max_slot - 8
        except TypeError:
            continue
        offset = 0
        while offset <= max_offset:
            continent_ptr = struct.unpack_from("<Q", data, offset + _SLOTS["ContinentOffset"])[0]
            region_ptr = struct.unpack_from("<Q", data, offset + _SLOTS["RegionOffset"])[0]
            people_ptr = struct.unpack_from("<Q", data, offset + _SLOTS["PeopleOffset"])[0]
            if (
                _is_readable(maps, continent_ptr + 0x88)
                and _is_readable(maps, region_ptr + 0x88)
                and _is_readable(maps, people_ptr + 0x88)
            ):
                table = region.start + offset
                score = _table_score(reader, table)
                if score > best_score:
                    best_score = score
                    best_table = table
            offset += 8

    if best_score < _MIN_VALID_TABLE_SCORE:
        raise OSError(f"FM offset table not found for game_plugin.dll base 0x{game_plugin_base:X}")
    return best_table


def _table_score(reader: ProcessMemoryReader, table_base: int) -> int:
    counts = _table_counts(reader, table_base)
    if not counts:
        return 0
    score = 0
    score += _score_exact(counts.get("ContinentOffset"), 7, 10)
    score += _score_exact(counts.get("RegionOffset"), 28, 10)
    score += _score_range(counts.get("PeopleOffset"), 30_000, 120_000, 5)
    score += _score_range(counts.get("TeamOffset"), 30_000, 90_000, 4)
    score += _score_range(counts.get("ClubOffset"), 10_000, 50_000, 4)
    score += _score_range(counts.get("CompetitionOffset"), 1_000, 20_000, 3)
    score += _score_range(counts.get("NationOffset"), 150, 400, 3)
    score += _score_range(counts.get("CurrencyOffset"), 50, 300, 2)
    score += _score_range(counts.get("CityOffset"), 30_000, 120_000, 3)
    score += _score_range(counts.get("StadiumOffset"), 5_000, 50_000, 2)
    score += _score_range(counts.get("AgreementOffset"), 0, 1_000, 1)
    return score


def _table_counts(reader: ProcessMemoryReader, table_base: int) -> dict[str, int]:
    counts: dict[str, int] = {}
    try:
        for name, slot in _SLOTS.items():
            slot_ptr = reader.read_u64(table_base + slot)
            offset_value = reader.read_u64(slot_ptr + 0x80)
            start = reader.read_u64(offset_value)
            end = reader.read_u64(offset_value + 8)
            if end < start or (end - start) % 8 != 0:
                return {}
            count = (end - start) // 8
            if count < 0 or count > 200_000:
                return {}
            counts[name] = count
    except (OSError, struct.error, ValueError, RuntimeError):
        return {}
    return counts


def _score_exact(value: int | None, expected: int, points: int) -> int:
    return points if value is not None and value == expected else 0


def _score_range(value: int | None, minimum: int, maximum: int, points: int) -> int:
    return points if value is not None and minimum <= value <= maximum else 0


def _is_readable(sorted_regions: list[MemoryRegion], address: int) -> bool:
    if not sorted_regions:
        return False
    starts = [region.start for region in sorted_regions]
    index = bisect.bisect_right(starts, address) - 1
    if index < 0:
        return False
    region = sorted_regions[index]
    return region.start <= address < region.end
