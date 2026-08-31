"""Backend service tests — direct SQLiteToolBackend coverage.

Exercises search, detail, recruitment, lineup, squad, shortlist, and
status tools against a seeded SQLite database. Response-shape assertions
mirror the Java service contracts (result()/withSnapshot(), criteria/
exclusions/guidance keys on decision tools).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from fm_ai.db.store import Database
from fm_ai.mcp.backend import SQLiteToolBackend
from fm_ai.web.state import WebState

PLAYERS = [
    {
        "unique_id": 100,
        "player_index": "p100",
        "name": "Jelmer Bouma",
        "gender": "Male",
        "nationality": "Netherlands",
        "club": "Test FC",
        "club_id": 1,
        "playing_club": "Test FC",
        "playing_club_id": 1,
        "ca": 150,
        "pa": 170,
        "age": "24",
        "age_as_of": "2026-07-01",
        "asking_price": 5_000_000,
        "salary_weekly_raw": 45_000,
        "world_reputation": 5000,
        "transfer_listed": 0,
        "listed_for_loan": 0,
        "transfer_agreed": 0,
        "injured": 0,
        "striker": 18,
        "midfielder_central": 12,
        "goalkeeper": 1,
        "joined_club_date": "2024-01-01",
        "current_reputation": 4000,
        "home_reputation": 3000,
    },
    {
        "unique_id": 101,
        "player_index": "p101",
        "name": "Daan Visser",
        "gender": "Male",
        "nationality": "Netherlands",
        "club": "Rival FC",
        "club_id": 2,
        "playing_club": "Rival FC",
        "playing_club_id": 2,
        "ca": 120,
        "pa": 140,
        "age": "30",
        "age_as_of": "2026-07-01",
        "asking_price": 2_000_000,
        "salary_weekly_raw": 30_000,
        "world_reputation": 3000,
        "transfer_listed": 1,
        "listed_for_loan": 0,
        "transfer_agreed": 0,
        "injured": 1,
        "striker": 10,
        "midfielder_central": 16,
        "goalkeeper": 1,
        "joined_club_date": "2020-01-01",
        "current_reputation": 3000,
        "home_reputation": 2500,
    },
]
STAFF = [
    {
        "unique_id": 200,
        "staff_index": 1,
        "name": "Erik Coach",
        "gender": "Male",
        "nationality": "Netherlands",
        "club": "Test FC",
        "club_id": 1,
        "job": "Head Coach",
        "age": 45,
        "attacking": 16,
        "defending": 12,
        "fitness": 15,
        "possession": 14,
        "technical": 13,
        "tactical": 17,
        "set_pieces": 10,
        "determination": 18,
        "people_management": 15,
        "motivating": 16,
        "judging_player_ability": 14,
        "judging_player_potential": 15,
        "working_with_youngsters": 13,
        "physiotherapy": 1,
        "sports_science": 8,
        "data_analysis": 9,
        "negotiating": 11,
        "tactical_knowledge": 17,
        "authority": 12,
        "goalkeeping": 1,
        "goalkeeping_distribution": 1,
        "goalkeeping_handling": 1,
        "goalkeeping_shot_stopping": 1,
        "salary_weekly_raw": 20_000,
        "current_reputation": 3500,
        "world_reputation": 3200,
        "home_reputation": 3000,
        "ca": 140,
        "pa": 155,
    }
]
CLUBS = [
    {
        "name": "Test FC",
        "competition": "Eredivisie",
        "reputation": 7000,
        "nation": "Netherlands",
        "balance": 10_000_000,
        "transfer_budget": 15_000_000,
        "payroll_budget": 5_000_000,
        "training_facilities": 14,
        "youth_facilities": 13,
        "youth_coaching": 14,
        "youth_recruitment": 12,
        "corporate_facilities": 11,
    },
    {
        "name": "Rival FC",
        "competition": "Eredivisie",
        "reputation": 6000,
        "nation": "Netherlands",
        "balance": 4_000_000,
        "transfer_budget": 5_000_000,
        "payroll_budget": 2_000_000,
        "training_facilities": 10,
        "youth_facilities": 9,
        "youth_coaching": 10,
        "youth_recruitment": 9,
        "corporate_facilities": 8,
    },
]
COMPETITIONS = [
    {"name": "Eredivisie", "nation": "Netherlands", "reputation": 8000, "gender": "Male"},
]


@pytest.fixture()
async def backend(tmp_path: Path):
    database = Database(f"sqlite+aiosqlite:///{tmp_path / 'backend.sqlite'}")
    await database.initialize()
    await database.seed_rows("competitions", COMPETITIONS)
    await database.seed_rows("clubs", CLUBS)
    await database.seed_rows("players", PLAYERS)
    await database.seed_rows("staff", STAFF)
    yield SQLiteToolBackend(database, tmp_path)
    await database.close()


# --------------------------------------------------------------------- search & detail


async def test_find_players_filters_by_name(backend: SQLiteToolBackend) -> None:
    result = await backend.find_players({"name": "Jelmer"})
    assert result["count"] == 1
    assert result["total_matches"] == 1
    assert result["detail_level"] == "compact"
    assert result["players"][0]["unique_id"] == 100
    assert "snapshot" in result


async def test_find_players_filters_by_club_and_sorts(backend: SQLiteToolBackend) -> None:
    only_test = await backend.find_players({"club": "Test FC", "sortBy": "ca", "sortDirection": "desc"})
    assert only_test["count"] == 1
    ascending = await backend.find_players({"sortBy": "ca", "sortDirection": "asc"})
    assert ascending["players"][0]["unique_id"] == 101


async def test_find_players_filters_boolean_flags(backend: SQLiteToolBackend) -> None:
    listed = await backend.find_players({"transferListed": True})
    assert [player["unique_id"] for player in listed["players"]] == [101]
    injured = await backend.find_players({"injured": True})
    assert [player["unique_id"] for player in injured["players"]] == [101]


async def test_find_players_full_detail_level(backend: SQLiteToolBackend) -> None:
    result = await backend.find_players({"detailLevel": "full"})
    assert result["detail_level"] == "full"


async def test_get_player_details_by_unique_id(backend: SQLiteToolBackend) -> None:
    result = await backend.get_player_details({"playerUniqueId": 100})
    assert result["count"] == 1
    assert result["players"][0]["NAME"] == "Jelmer Bouma"


async def test_get_player_details_missing_returns_empty(backend: SQLiteToolBackend) -> None:
    result = await backend.get_player_details({"playerUniqueId": 999})
    assert result["players"] == []


async def test_get_player_details_requires_selector(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="name or playerUniqueId"):
        await backend.get_player_details({})


async def test_find_clubs_by_reputation(backend: SQLiteToolBackend) -> None:
    result = await backend.find_clubs({"reputationMin": 6500})
    assert result["count"] == 1
    assert result["clubs"][0]["NAME"] == "Test FC"


async def test_find_staff_by_coaching_role_stars(backend: SQLiteToolBackend) -> None:
    result = await backend.find_staff({"coachingRole": "attacking_tactical", "minimumCoachingStars": 3.0})
    assert result["count"] == 1
    assert result["staff"][0]["staff_unique_id"] == 200


async def test_get_staff_details_by_unique_id(backend: SQLiteToolBackend) -> None:
    result = await backend.get_staff_details({"staffUniqueId": 200})
    assert result["count"] == 1
    assert result["staff"][0]["name"] == "Erik Coach"


async def test_get_staff_coaching_roles_lists_nine_roles(backend: SQLiteToolBackend) -> None:
    result = await backend.get_staff_coaching_roles({})
    assert len(result["roles"]) == 9


async def test_get_club_context_includes_squad(backend: SQLiteToolBackend) -> None:
    result = await backend.get_club_context({"clubName": "Test FC"})
    assert result["club"]["NAME"] == "Test FC"
    assert result["squad_summary"]["player_count"] == 1
    assert result["squad"][0]["unique_id"] == 100


async def test_get_club_context_unknown_club_raises(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="club not found"):
        await backend.get_club_context({"clubName": "Nowhere FC"})


# --------------------------------------------------------------------- recruitment board


async def test_update_and_board_roundtrip(backend: SQLiteToolBackend, tmp_path: Path) -> None:
    await backend.database.execute("INSERT INTO load_metadata(meta_key,meta_value) VALUES('game_date','2026-07-01')")
    state = WebState(backend.database, tmp_path)
    await state.refresh_managed_club("Test FC", "Eredivisie", "Netherlands", "Test Manager", 9001)
    backend.web_state = state
    update = await backend.update_recruitment_case(
        {
            "playerUniqueId": 100,
            "interestStatus": "interested",
            "dealStage": "contract_negotiation",
            "quotedFee": 4_500_000,
            "note": "Watch in round 2",
        }
    )
    assert update["case"]["interest_status"] == "interested"
    assert update["case"]["effective"] is True
    board = await backend.get_recruitment_board({})
    assert board["count"] == 1
    assert board["cases"][0]["deal_stage"] == "contract_negotiation"
    assert board["cases"][0]["name"] == "Jelmer Bouma"


async def test_update_recruitment_case_requires_existing_player(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="player not found"):
        await backend.update_recruitment_case({"playerUniqueId": 999, "interestStatus": "interested"})


# --------------------------------------------------------------------- compare & replacements


async def test_compare_players_returns_pair(backend: SQLiteToolBackend) -> None:
    result = await backend.compare_players({"playerUniqueIds": [100, 101], "managingClub": "Test FC"})
    assert len(result["players"]) == 2
    assert {player["player_unique_id"] for player in result["players"]} == {100, 101}


async def test_compare_players_requires_two_to_eight(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="between 2 and 8"):
        await backend.compare_players({"playerUniqueIds": [100]})


async def test_find_replacements_requires_single_selector(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="supply exactly one"):
        await backend.find_replacements({"referencePlayerUniqueId": 100, "managingClub": "Test FC"})
    with pytest.raises(ValueError, match="supply exactly one"):
        await backend.find_replacements(
            {"referencePlayerUniqueId": 100, "managingClub": "Test FC", "actualPosition": "ST", "tacticSlot": 1}
        )


async def test_find_replacements_by_position(backend: SQLiteToolBackend) -> None:
    result = await backend.find_replacements(
        {
            "referencePlayerUniqueId": 100,
            "managingClub": "Test FC",
            "actualPosition": "ST",
            "maxAskingPrice": 50_000_000,
            "minimumPositionScore": 10,
        }
    )
    assert result["actual_position"] == "ST"
    assert result["reference"]["player_unique_id"] == 100
    ids = {candidate["player_unique_id"] for candidate in result["candidates"]}
    assert 101 in ids  # Rival FC striker, not Test FC's own player
    assert 100 not in ids  # reference player excluded
    assert "criteria" in result


# --------------------------------------------------------------------- shortlist


async def test_create_shortlist_file_writes_fmf(backend: SQLiteToolBackend, tmp_path: Path) -> None:
    result = await backend.create_shortlist_file({"shortlistName": "Targets", "playerUniqueIds": [100, 101]})
    assert result["player_unique_ids"] == [100, 101]
    assert result["file_size"] > 0
    path = Path(result["file_path"])
    assert path.is_file() and path.stat().st_size == result["file_size"]
    assert result["players"] == ["Jelmer Bouma", "Daan Visser"]


async def test_create_shortlist_file_sanitizes_filename(backend: SQLiteToolBackend) -> None:
    result = await backend.create_shortlist_file({"shortlistName": "///", "playerUniqueIds": [100]})
    assert Path(result["file_path"]).name == "___.fmf"


# --------------------------------------------------------------------- data status


async def test_get_data_status_reports_snapshot_state(backend: SQLiteToolBackend) -> None:
    status = await backend.get_data_status({"probeLive": False})
    assert status["state"] == "not_loaded"
    assert status["freshness"] == "unverified"
    assert status["live_probe"] == "not_requested"


async def test_refresh_data_runs_without_live_process(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="fm.exe process not found"):
        await backend.refresh_data({})


# --------------------------------------------------------------------- squad & lineup


async def test_analyze_squad_groups_positions(backend: SQLiteToolBackend) -> None:
    result = await backend.analyze_squad({"managingClub": "Test FC"})
    assert result["club"] == "Test FC"
    assert result["squad_size"] == 1
    assert next(row for row in result["position_depth"] if row["position"] == "ST")["viable_options"] == 1
    assert result["tactic_loaded"] is False
    assert result["limitations"]


async def test_optimize_lineup_without_tactic_reports_error(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="tactic"):
        await backend.optimize_lineup({"managingClub": "Test FC"})


async def test_transfer_shortlist_applies_gates(backend: SQLiteToolBackend) -> None:
    result = await backend.transfer_shortlist(
        {
            "managingClub": "Test FC",
            "position": "MC",
            "maxAskingPrice": 50_000_000,
            "limit": 10,
        }
    )
    ids = {candidate["player_unique_id"] for candidate in result["candidates"]}
    assert 101 in ids  # Rival FC midfielder
    assert 100 not in ids  # belongs to the managing club
    assert result["criteria"]["max_asking_price"] == 50_000_000
    assert result["exclusions"]["over_price_ceiling"] == 0
    assert result["guidance"].startswith("Ranked estimates")


async def test_recruit_for_tactic_slot_returns_slot_info(backend: SQLiteToolBackend, tmp_path: Path) -> None:
    from fm_ai.web.state import TacticContext, WebState

    state = WebState(backend.database, tmp_path)
    state.tactic = TacticContext(
        title="4-2-4-press",
        fingerprint="abc123",
        file_name="test.fmf",
        version=1,
        definition={
            "name": "4-2-4-press",
            "slots": [
                {
                    "slot": 1,
                    "in_possession": {"position": "GK", "role": "Goalkeeper", "duty": "Defend"},
                    "out_of_possession": {"position": "GK", "role": "Goalkeeper", "duty": "Defend"},
                },
            ],
        },
    )
    backend.web_state = state
    result = await backend.recruit_for_tactic_slot(
        {"managingClub": "Rival FC", "tacticSlot": 1, "limit": 5, "minimumPositionScore": 1}
    )
    assert result["slot"]["tactic_slot"] == 1
    assert result["candidates"]
