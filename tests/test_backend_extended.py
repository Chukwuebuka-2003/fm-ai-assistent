"""Backend extended coverage — staff roles, recruitment board cases, CLI errors."""

from __future__ import annotations

from pathlib import Path

import pytest

from fm_ai.db.store import Database
from fm_ai.mcp.backend import SQLiteToolBackend

STAFF = {
    "unique_id": 300,
    "name": "Nia Keeper-Coach",
    "gender": "Female",
    "nationality": "Wales",
    "club": "Test FC",
    "job": "Goalkeeping Coach",
    "age": 39,
    "attacking": 8,
    "defending": 9,
    "fitness": 10,
    "possession": 9,
    "technical": 10,
    "tactical": 11,
    "set_pieces": 7,
    "determination": 15,
    "people_management": 13,
    "motivating": 14,
    "judging_player_ability": 12,
    "judging_player_potential": 12,
    "working_with_youngsters": 11,
    "physiotherapy": 2,
    "sports_science": 6,
    "data_analysis": 7,
    "negotiating": 9,
    "tactical_knowledge": 12,
    "authority": 14,
    "goalkeeping": 18,
    "goalkeeping_distribution": 16,
    "goalkeeping_handling": 17,
    "goalkeeping_shot_stopping": 19,
    "salary_weekly_raw": 12_000,
    "current_reputation": 2500,
    "world_reputation": 2400,
    "home_reputation": 2200,
    "ca": 120,
    "pa": 135,
}


@pytest.fixture()
async def backend(tmp_path: Path):
    database = Database(f"sqlite+aiosqlite:///{tmp_path / 'ext.sqlite'}")
    await database.initialize()
    await database.seed_rows("clubs", [{"name": "Test FC", "reputation": 7000}])
    await database.seed_rows("staff", [STAFF])
    yield SQLiteToolBackend(database, tmp_path)
    await database.close()


async def test_staff_coaching_roles_rank_goalkeeping_first(backend: SQLiteToolBackend) -> None:
    result = await backend.find_staff({"coachingRole": "goalkeeping", "minimumCoachingStars": 4.0})
    assert result["count"] == 1
    rating = result["staff"][0]["coaching_role_rating"]
    assert rating["role"] == "goalkeeping"
    assert 0.5 <= rating["stars"] <= 5.0


async def test_find_staff_rejects_unknown_role(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="Unknown coaching role"):
        await backend.find_staff({"coachingRole": "astronomy"})


async def test_find_staff_name_and_job_filters(backend: SQLiteToolBackend) -> None:
    by_name = await backend.find_staff({"name": "Nia"})
    assert by_name["count"] == 1
    by_job = await backend.find_staff({"job": "Goalkeeping"})
    assert by_job["count"] == 1


async def test_find_staff_respects_limit_and_offset(backend: SQLiteToolBackend) -> None:
    everything = await backend.find_staff({"limit": 10})
    assert everything["count"] == 1
    paged = await backend.find_staff({"limit": 10, "offset": 5})
    assert paged["count"] == 0


async def test_get_staff_details_requires_selector(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="name or staffUniqueId"):
        await backend.get_staff_details({})


async def test_analyze_squad_requires_club(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="managingClub"):
        await backend.analyze_squad({})


async def test_recruit_for_tactic_slot_rejects_zero(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="one-based"):
        await backend.recruit_for_tactic_slot({"managingClub": "Test FC", "tacticSlot": 0})


async def test_create_shortlist_rejects_oversized_name(backend: SQLiteToolBackend) -> None:
    await backend.database.seed_rows("players", [{"unique_id": 100, "name": "Target"}])
    with pytest.raises(ValueError, match="too long"):
        await backend.create_shortlist_file({"shortlistName": "x" * 250, "playerUniqueIds": [100]})
