"""Backend gate-closer coverage — role attributes, get_role_attributes filters, edge paths."""

from __future__ import annotations

from pathlib import Path

import pytest

from fm_ai.db.store import Database
from fm_ai.mcp.backend import SQLiteToolBackend

ROLE_ROWS = [
    ("Football Manager 26", "Striker", "Advanced Forward", "In Possession"),
    ("Football Manager 26", "Striker", "Pressing Forward", "Out of Possession"),
]
ATTRIBUTE_NAMES = ["Finishing", "Composure", "Anticipation"]
ROLE_ATTRIBUTE_ROWS = [
    (1, 1, "primary", 1),
    (1, 2, "secondary", 2),
    (2, 3, "primary", 1),
]


@pytest.fixture()
async def backend(tmp_path: Path):
    database = Database(f"sqlite+aiosqlite:///{tmp_path / 'gate2.sqlite'}")
    await database.initialize()
    for game, group, role, phase in ROLE_ROWS:
        await database.seed_rows(
            "fm_role", [{"game": game, "position_group": group, "role_name": role, "phase": phase}]
        )
    for name in ATTRIBUTE_NAMES:
        await database.seed_rows("fm_attribute", [{"attribute_name": name}])
    for role_id, attribute_id, priority, order in ROLE_ATTRIBUTE_ROWS:
        await database.seed_rows(
            "fm_role_attribute",
            [
                {
                    "role_id": role_id,
                    "attribute_id": attribute_id,
                    "attribute_priority": priority,
                    "sort_order": order,
                }
            ],
        )
    await database.seed_rows(
        "clubs",
        [
            {"name": "Test FC", "reputation": 7000, "training_facilities": 14},
        ],
    )
    yield SQLiteToolBackend(database, tmp_path)
    await database.close()


async def test_get_role_attributes_groups_by_role(backend: SQLiteToolBackend) -> None:
    result = await backend.get_role_attributes({})
    assert result["count"] == 2
    roles = {role["role_name"]: role for role in result["roles"]}
    assert roles["Advanced Forward"]["primary_attributes"] == ["Finishing"]
    assert roles["Advanced Forward"]["secondary_attributes"] == ["Composure"]
    assert roles["Pressing Forward"]["primary_attributes"] == ["Anticipation"]


async def test_get_role_attributes_phase_filter(backend: SQLiteToolBackend) -> None:
    result = await backend.get_role_attributes({"phase": "In Possession"})
    assert result["count"] == 1
    assert result["roles"][0]["role_name"] == "Advanced Forward"


async def test_get_role_attributes_position_group_filter(backend: SQLiteToolBackend) -> None:
    result = await backend.get_role_attributes({"positionGroup": "Striker"})
    assert result["count"] == 2


async def test_get_role_attributes_role_name_contains(backend: SQLiteToolBackend) -> None:
    result = await backend.get_role_attributes({"roleName": "Forward"})
    assert result["count"] == 2


async def test_get_role_attributes_limit(backend: SQLiteToolBackend) -> None:
    result = await backend.get_role_attributes({"limit": 1})
    assert result["count"] == 1


async def test_get_role_attributes_unknown_role_yields_empty(backend: SQLiteToolBackend) -> None:
    result = await backend.get_role_attributes({"roleName": "Water Carrier"})
    assert result["count"] == 0
    assert result["roles"] == []


async def test_find_clubs_name_contains(backend: SQLiteToolBackend) -> None:
    result = await backend.find_clubs({"name": "Test"})
    assert result["count"] == 1
    assert result["clubs"][0]["name"] == "Test FC"


async def test_find_clubs_facility_filters(backend: SQLiteToolBackend) -> None:
    await backend.database.seed_rows(
        "clubs",
        [{"name": "Poor FC", "reputation": 3000, "training_facilities": 5}],
    )
    good = await backend.find_clubs({"trainingFacilitiesMin": 10})
    assert [club["name"] for club in good["clubs"]] == ["Test FC"]
