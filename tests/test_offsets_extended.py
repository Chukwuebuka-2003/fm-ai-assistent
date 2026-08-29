"""Offsets extended coverage — date RVA, scanning, bounds bisect."""

from __future__ import annotations

import pytest

from fm_ai.linux import offsets as fm_offsets
from fm_ai.linux.offsets import (
    Bounds,
    current_date_rva,
    current_human_manager_rva,
    people_bounds,
    table_bounds,
    table_rva,
)
from tests.fake_reader import FakeReader

_PLUGIN = 0x2000_0000


def test_current_date_rva_build_gating() -> None:
    assert current_date_rva(0x238BDD) is not None
    assert current_date_rva(0x123456) is None


def test_current_human_manager_rva_build_gating() -> None:
    assert current_human_manager_rva(0x238BDD) is not None
    assert current_human_manager_rva(0xDEAD) is None


def test_table_rva_covers_multiple_builds() -> None:
    assert table_rva(0x238BDD) > 0
    assert table_rva(0x222A65) > 0
    with pytest.raises(ValueError, match="unknown build"):
        table_rva(0)


def test_bounds_count_math() -> None:
    assert Bounds(0, 0).count == 0
    assert Bounds(0x10, 0x18).count == 1


def test_populated_table_resolves_people_bounds() -> None:
    reader = FakeReader()
    table_base = _PLUGIN + fm_offsets._BUILD_TO_TABLE_RVA[0x238BDD]
    counts = {
        "CityOffset": 80_000,
        "ClubOffset": 20_000,
        "CompetitionOffset": 5_000,
        "ContinentOffset": 7,
        "NationOffset": 200,
        "CurrencyOffset": 100,
        "PeopleOffset": 60_000,
        "RegionOffset": 28,
        "StadiumOffset": 10_000,
        "TeamOffset": 50_000,
        "AgreementOffset": 50,
    }
    for index, (name, slot) in enumerate(fm_offsets._SLOTS.items()):
        # 1MB-apart blocks prevent neighbouring pointer chains from colliding.
        array_ptr = table_base + 0x1_000_000 + index * 0x100_000
        reader.put_u64(table_base + slot, array_ptr)
        reader.put_u64(array_ptr + 0x80, array_ptr + 0x100)
        reader.put_u64(array_ptr + 0x100, array_ptr + 0x100)
        reader.put_u64(array_ptr + 0x108, array_ptr + 0x100 + 8 * counts[name])

    bounds = people_bounds(reader, 0x238BDD, _PLUGIN)
    assert bounds.count == 60_000
    assert bounds.end > bounds.start


def test_table_bounds_unknown_slot_rejected() -> None:
    reader = FakeReader()
    with pytest.raises(ValueError, match="unknown table slot"):
        table_bounds(reader, 0x238BDD, _PLUGIN, "NotASlot")


def test_table_counts_rejects_inverted_ranges() -> None:
    reader = FakeReader()
    table_base = _PLUGIN + fm_offsets._BUILD_TO_TABLE_RVA[0x238BDD]
    slot = fm_offsets._SLOTS["CityOffset"]
    array_ptr = table_base + slot + 0x100_000
    reader.put_u64(table_base + slot, array_ptr)
    reader.put_u64(array_ptr + 0x80, array_ptr + 0x100)
    reader.put_u64(array_ptr + 0x100, array_ptr + 0x200)
    reader.put_u64(array_ptr + 0x108, array_ptr + 0x100)  # end < start
    assert fm_offsets._table_counts(reader, table_base) == {}


def test_score_helpers() -> None:
    assert fm_offsets._score_exact(7, 7, 10) == 10
    assert fm_offsets._score_exact(8, 7, 10) == 0
    assert fm_offsets._score_exact(None, 7, 10) == 0
    assert fm_offsets._score_range(50, 10, 100, 5) == 5
    assert fm_offsets._score_range(5, 10, 100, 5) == 0
    assert fm_offsets._score_range(None, 10, 100, 5) == 0


def test_is_readable_bisect() -> None:
    from fm_ai.memory.regions import MemoryRegion

    regions = [
        MemoryRegion(start=0x1000, end=0x2000, readable=True),
        MemoryRegion(start=0x5000, end=0x6000, readable=True),
    ]
    assert fm_offsets._is_readable(regions, 0x1000)
    assert fm_offsets._is_readable(regions, 0x1FFF)
    assert not fm_offsets._is_readable(regions, 0x2000)
    assert not fm_offsets._is_readable(regions, 0x3000)
    assert not fm_offsets._is_readable([], 0x1000)
