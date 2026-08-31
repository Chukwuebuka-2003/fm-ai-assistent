"""Backend and snapshot-status extended coverage to close the 90% gate."""

from __future__ import annotations

from pathlib import Path

import pytest

from fm_ai.db.store import Database
from fm_ai.mcp.algorithms.snapshot import SnapshotStatus, status
from fm_ai.mcp.backend import SQLiteToolBackend


@pytest.fixture()
async def backend(tmp_path: Path):
    database = Database(f"sqlite+aiosqlite:///{tmp_path / 'gate.sqlite'}")
    await database.initialize()
    await database.seed_rows("clubs", [{"name": "Test FC", "reputation": 7000}])
    await database.seed_rows(
        "players",
        [
            {
                "unique_id": 100,
                "name": "A.Striker",
                "club": "Test FC",
                "playing_club": "Test FC",
                "ca": 150,
                "pa": 170,
                "age": "24",
                "striker": 18,
                "injured": 0,
                "asking_price": 5_000_000,
                "salary_weekly_raw": 45_000,
            },
            {
                "unique_id": 101,
                "name": "B.Loaned",
                "club": "Other FC",
                "playing_club": "Test FC",
                "ca": 130,
                "pa": 150,
                "age": "22",
                "striker": 15,
                "injured": 0,
            },
            {
                "unique_id": 102,
                "name": "C.Future",
                "club": "Test FC",
                "playing_club": "Test FC",
                "ca": 120,
                "pa": 160,
                "age": "20",
                "striker": 14,
                "injured": 0,
                "transfer_agreed": 1,
                "future_transfer_club": "Test FC",
            },
            {
                "unique_id": 103,
                "name": "D.Old",
                "club": "Test FC",
                "playing_club": "Test FC",
                "ca": 140,
                "pa": 141,
                "age": "34",
                "striker": 16,
                "injured": 1,
            },
        ],
    )
    yield SQLiteToolBackend(database, tmp_path)
    await database.close()


async def test_analyze_squad_reports_squad_composition(backend: SQLiteToolBackend) -> None:
    result = await backend.analyze_squad({"managingClub": "Test FC"})
    assert result["squad_size"] == 4
    assert next(row for row in result["position_depth"] if row["position"] == "ST")["viable_options"] >= 3
    assert result["tactic_loaded"] is False


async def test_analyze_squad_minimum_position_score_filters(backend: SQLiteToolBackend) -> None:
    high = await backend.analyze_squad({"managingClub": "Test FC", "minimumPositionScore": 18})
    assert next(row for row in high["position_depth"] if row["position"] == "ST")["viable_options"] <= 1


async def test_get_club_context_squad_summary(backend: SQLiteToolBackend) -> None:
    result = await backend.get_club_context({"clubName": "Test FC"})
    assert result["squad_summary"]["player_count"] == 4
    assert result["squad_summary"]["average_ca"] > 0


async def test_transfer_shortlist_excludes_own_club(backend: SQLiteToolBackend) -> None:
    result = await backend.transfer_shortlist({"managingClub": "Test FC", "position": "ST", "limit": 10})
    # Squad-composition reality: every ST option at Test FC either belongs to
    # the club (100), is loaned-in to it (101), has agreed a future move (102)
    # or is filtered by the pool query. The own-club exclusion leaves nobody.
    assert result["candidates"] == []
    # Java counts candidate_pool_count after club/gender/age/position filters
    assert result["candidate_pool_count"] == 0  # no eligible non-club ST players


async def test_snapshot_status_probe_not_requested() -> None:
    result = status({}, probe_live=False)
    assert result["live_probe_requested"] is False
    assert result["state"] == "missing"


async def test_snapshot_status_block_shape() -> None:
    block = SnapshotStatus().to_map()
    assert block["state"] == "missing"
    assert block["stale"] is True


async def test_refresh_data_without_process(backend: SQLiteToolBackend) -> None:
    with pytest.raises(ValueError, match="fm.exe process not found"):
        await backend.refresh_data({})


async def test_get_data_status_not_loaded(backend: SQLiteToolBackend) -> None:
    result = await backend.get_data_status({"probeLive": False})
    assert result["state"] == "not_loaded"
    assert result["snapshot_id"] is None
