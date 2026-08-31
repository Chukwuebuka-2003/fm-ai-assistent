"""Player attribute definition tests — FieldDef tables and helper math."""

from __future__ import annotations

from fm_ai.player.attributes import (
    POSITION_FIELDS,
    VISIBLE_FIELDS,
    direct20,
    norm20,
    round_observed_asking_price,
)


def test_position_fields_cover_all_fourteen_fm_positions() -> None:
    names = {field.name for field in POSITION_FIELDS}
    assert len(names) == 14
    assert "Goalkeeper" in names
    assert "Striker" in names
    assert "DefenderCentral" in names
    assert "AttackingMidfielderCentral" in names


def test_visible_fields_include_core_attributes() -> None:
    names = {field.name for field in VISIBLE_FIELDS}
    assert "Finishing" in names
    assert "Tackling" in names
    assert "Passing" in names


def test_direct20_clamps_to_fm_range() -> None:
    assert direct20(20) == 20
    assert direct20(10) == 10
    assert direct20(1) == 1
    assert direct20(0) == 1
    assert direct20(25) == 20


def test_norm20_maps_hundred_scale_to_twenty() -> None:
    assert norm20(100) == 20
    assert norm20(0) == 1
    assert norm20(50) == 10


def test_round_observed_asking_price_snaps_to_buckets() -> None:
    assert round_observed_asking_price(0) == 0
    assert round_observed_asking_price(-5) == 0
    assert round_observed_asking_price(1_000_000) == 1_000_000
