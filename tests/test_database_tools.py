import pytest

from fm_ai.db.store import Database
from fm_ai.mcp.backend import SQLiteToolBackend
from fm_ai.web.state import WebState


@pytest.mark.asyncio
async def test_database_tools_filter_players_and_persist_recruitment_case(tmp_path):
    database = Database(f"sqlite+aiosqlite:///{tmp_path / 'app.sqlite'}")
    await database.initialize()
    await database.seed_rows(
        "clubs",
        [
            {
                "name": "Feyenoord",
                "nation": "Netherlands",
                "competition": "Eredivisie",
                "reputation": 7200,
                "transfer_budget": 20_000_000,
            }
        ],
    )
    await database.seed_rows(
        "players",
        [
            {
                "unique_id": 101,
                "name": "Ada Striker",
                "gender": "female",
                "nationality": "Nigeria",
                "club": "Ajax",
                "playing_club": "Ajax",
                "age": "21",
                "ca": 142,
                "pa": 171,
                "asking_price": 12_000_000,
                "salary_weekly_raw": 18_000,
                "striker": 18,
                "finishing": 16,
                "injured": False,
            },
            {
                "unique_id": 102,
                "name": "Older Forward",
                "gender": "female",
                "nationality": "England",
                "club": "Chelsea",
                "playing_club": "Chelsea",
                "age": "32",
                "ca": 150,
                "pa": 150,
                "asking_price": 25_000_000,
                "salary_weekly_raw": 70_000,
                "striker": 17,
                "finishing": 17,
                "injured": False,
            },
        ],
    )
    await database.seed_rows("load_metadata", [{"meta_key": "game_date", "meta_value": "2026-07-01"}])
    state = WebState(database, tmp_path)
    await state.refresh_managed_club("Feyenoord", "Eredivisie", "Netherlands", "Test Manager", 9001)
    backend = SQLiteToolBackend(database, web_state=state)

    found = await backend.call(
        "fm26_find_players",
        {"ageMax": 25, "position": "ST", "minimumPositionScore": 15, "sortBy": "pa"},
    )
    updated = await backend.call(
        "fm26_update_recruitment_case",
        {"playerUniqueId": 101, "interestStatus": "interested", "dealStage": "monitoring"},
    )
    board = await backend.call("fm26_get_recruitment_board", {})

    assert found["count"] == 1
    assert found["players"][0]["unique_id"] == 101
    assert updated["case"]["interest_status"] == "interested"
    assert board["cases"][0]["player_unique_id"] == 101
