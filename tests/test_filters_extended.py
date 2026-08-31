"""Filters extended coverage — staff/coaching/competition list helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from fm_ai.db.store import Database
from fm_ai.web.filters import (
    FilterClause,
    build_club_filter,
    build_competition_filter,
    build_player_filter,
    build_staff_filter,
    count_clubs,
    count_competitions,
    count_players,
    count_staff,
    list_competitions,
    position_text,
)


@pytest.fixture()
async def database(tmp_path: Path):
    db = Database(f"sqlite+aiosqlite:///{tmp_path / 'filters.sqlite'}")
    await db.initialize()
    await db.seed_rows(
        "competitions",
        [
            {"name": "Eredivisie", "nation": "Netherlands", "reputation": 8000, "gender": "Male"},
            {"name": "Championship", "nation": "England", "reputation": 6500, "gender": "Male"},
        ],
    )
    await db.seed_rows("clubs", [{"name": "Test FC", "reputation": 7000}])
    await db.seed_rows(
        "players",
        [{"unique_id": 1, "name": "A", "ca": 150, "striker": 18, "club": "Test FC", "injured": 0}],
    )
    await db.seed_rows(
        "staff",
        [{"unique_id": 9, "name": "Coach", "club": "Test FC", "attacking": 15, "tactical": 12}],
    )
    yield db
    await db.close()


def test_position_text_uses_all_natural_positions() -> None:
    striker: dict[str, Any] = {"striker": 18, "goalkeeper": 1}
    assert position_text(striker) == "ST"
    every_position = {
        "goalkeeper": 20,
        "defender_left": 20,
        "defender_central": 20,
        "defender_right": 20,
        "wing_back_left": 20,
        "wing_back_right": 20,
        "defensive_midfielder": 20,
        "midfielder_left": 20,
        "midfielder_central": 20,
        "midfielder_right": 20,
        "attacking_midfielder_left": 20,
        "attacking_midfielder_central": 20,
        "attacking_midfielder_right": 20,
        "striker": 20,
    }
    assert position_text(every_position) == "GK,D(RLC),WB(RL),DM,M/AM (RLC),ST"
    empty: dict[str, Any] = {"striker": 0, "goalkeeper": 0}
    assert position_text(empty) == ""


def test_build_player_filter_numeric_in_clause_values() -> None:
    clauses, _params = build_player_filter({"caMin": 120, "ageMax": 30})
    by_column = {clause.column: clause for clause in clauses}
    assert by_column["ca"].value == 120
    assert by_column["ca"].operator == ">="
    assert "CAST(age AS INTEGER)" in by_column
    assert by_column["CAST(age AS INTEGER)"].value == 30


def test_build_player_filter_boolean_flags_and_name() -> None:
    clauses, _params = build_player_filter({"transferListed": True, "name": "jel"})
    by_column = {clause.column: clause for clause in clauses}
    assert by_column["transferListed"].value == 1  # boolean flags bind as 0/1
    assert by_column["LOWER(name)"].value == "%jel%"


def test_build_staff_filter_maps_columns() -> None:
    clauses, _params = build_staff_filter({"currentReputationMin": 1000, "salaryWeeklyMax": 50_000})
    rendered = " ".join(clause.column for clause in clauses)
    assert "current_reputation" in rendered
    assert "salaryweekly" in rendered  # legacy raw-column naming in the filter layer


def test_build_club_filter_maps_facilities() -> None:
    clauses, _params = build_club_filter({"youthCoachingMin": 12})
    rendered = " ".join(clause.column for clause in clauses)
    assert "youth_coaching" in rendered


def test_build_competition_filter_text() -> None:
    clauses, _params = build_competition_filter({"nation": "Netherlands"})
    assert clauses[0].column == "LOWER(nation)"
    assert clauses[0].value == "netherlands"


async def test_count_helpers(database: Database) -> None:
    assert await count_players(database, clauses=[]) == 1
    assert await count_clubs(database, clauses=[]) == 1
    assert await count_staff(database, clauses=[]) == 1
    assert await count_competitions(database, clauses=[]) == 2


async def test_count_helpers_with_filters(database: Database) -> None:
    assert await count_players(database, clauses=[FilterClause("ca", ">=", 200)]) == 0
    assert await count_players(database, clauses=[FilterClause("ca", ">=", 100)]) == 1


async def test_list_competitions_applies_clause(database: Database) -> None:
    rows = await list_competitions(database, clauses=[FilterClause("LOWER(nation)", "=", "england")])
    assert [row["name"] for row in rows] == ["Championship"]


async def test_list_competitions_returns_all_without_filters(database: Database) -> None:
    rows = await list_competitions(database, clauses=[])
    assert len(rows) == 2


def test_filter_clause_holds_triple() -> None:
    clause = FilterClause("a", "=", 1)
    assert (clause.column, clause.operator, clause.value) == ("a", "=", 1)
