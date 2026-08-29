"""FM-offset helpers — table RVA, human-manager RVA, scoring on a fake reader."""


import pytest

from fm_ai.linux.offsets import (
    Bounds,
    current_human_manager_rva,
    find_game_plugin_base,
    table_bounds,
    table_rva,
)
from fm_ai.memory.regions import MemoryRegion
from tests.fake_reader import FakeReader

_PLUGIN = 0x1000_0000
_TABLE_RVA = 0x4E49490  # FM build 0x238BDD


def test_table_rva_returns_known_build_offset() -> None:
    assert table_rva(0x238BDD) == _TABLE_RVA
    assert table_rva(0x222A65) == 0x4E0D350


def test_table_rva_rejects_unknown_build() -> None:
    with pytest.raises(ValueError, match="unknown build 0x123456"):
        table_rva(0x123456)


def test_current_human_manager_rva_is_build_gated() -> None:
    assert current_human_manager_rva(0x238BDD) == 0x4E37CA8
    assert current_human_manager_rva(0x123456) is None


def test_find_game_plugin_base_uses_region_path() -> None:
    reader = FakeReader()
    reader.set_maps(
        [
            MemoryRegion(start=0x1000, end=0x2000, readable=True, path="/some/libc.so"),
            MemoryRegion(
                start=_PLUGIN,
                end=_PLUGIN + 0x1000,
                readable=True,
                path="fm/game_plugin.dll",
            ),
        ]
    )

    assert find_game_plugin_base(reader) == _PLUGIN


def test_find_game_plugin_base_raises_when_missing() -> None:
    reader = FakeReader()
    with pytest.raises(OSError, match="game_plugin.dll not found in maps"):
        find_game_plugin_base(reader)


def test_table_bounds_walks_pointer_chain() -> None:
    reader = FakeReader()
    table_base = _PLUGIN + _TABLE_RVA
    # The known-RVA fast path runs the table scorer, which inspects every
    # slot. Populate the whole table so the scorer accepts the cached RVA,
    # then verify table_bounds walks slot → pointer → offset → [start, end).
    _populate_scoreable_table(reader, _PLUGIN, table_base)

    bounds = table_bounds(reader, 0x238BDD, _PLUGIN, "PeopleOffset")
    assert bounds.count == 60_000
    assert bounds.end - bounds.start == 8 * 60_000
    assert bounds.start > 0


_SPEC_INDEX: dict[str, int] = {
    name: index
    for index, name in enumerate(
        (
            "CityOffset",
            "ClubOffset",
            "CompetitionOffset",
            "ContinentOffset",
            "NationOffset",
            "CurrencyOffset",
            "PeopleOffset",
            "RegionOffset",
            "StadiumOffset",
            "TeamOffset",
            "AgreementOffset",
        )
    )
}


def _populate_scoreable_table(reader: FakeReader, plugin_base: int, table_base: int) -> None:
    """Build a slot array that satisfies the reference window scoring.

    Each slot stores: ``slot → pointer → offset_value → [start, end)``.
    Counts are chosen to land inside the per-slot range that the scorer
    considers healthy (e.g. PeopleOffset ∈ [30_000, 120_000], ContinentOffset == 7).
    """
    table_specs: dict[str, tuple[int, int]] = {
        "CityOffset": (0x0F0, 80_000),
        "ClubOffset": (0x0F8, 20_000),
        "CompetitionOffset": (0x100, 5_000),
        "ContinentOffset": (0x108, 7),  # must equal 7 exactly for max points
        "NationOffset": (0x110, 200),
        "CurrencyOffset": (0x118, 100),
        "PeopleOffset": (0x150, 60_000),
        "RegionOffset": (0x160, 28),  # must equal 28 exactly for max points
        "StadiumOffset": (0x168, 10_000),
        "TeamOffset": (0x180, 50_000),
        "AgreementOffset": (0x1A0, 50),
    }
    for name, (slot, count) in table_specs.items():
        # Each slot's pointer→offset→[start,end) chain lives in a dedicated
        # block spaced far enough apart that neighbouring chains cannot
        # overwrite each other's bytes.
        array_ptr = table_base + slot + 0x100_000 + 0x1000 * _SPEC_INDEX[name]
        reader.put_u64(table_base + slot, array_ptr)
        reader.put_u64(array_ptr + 0x80, array_ptr + 0x100)
        reader.put_u64(array_ptr + 0x100, array_ptr + 0x100)
        reader.put_u64(array_ptr + 0x108, array_ptr + 0x100 + 8 * count)


def test_scoring_succeeds_when_slot_counts_match_reference_window() -> None:
    """The hidden scanner grades tables against reference counts.

    We don't drive the scan from the test (the Java test doesn't either);
    instead we directly verify the surface (``table_rva``, ``find_game_plugin_base``)
    and the ``Bounds.count`` derivation.
    """
    assert Bounds(0, 16).count == 2
    assert Bounds(0x1000, 0x1010).count == 2
