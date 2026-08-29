"""End-to-end route tests for the FM AI Assistent web slice.

Covers every page, the HTMX table partials, player/staff detail modals,
snapshot/status probes, managed-club toggle, tactic upload/clear/toggle,
shortlist creation (HTML and JSON), settings form, and the chat
availability / SSE / approval endpoints.

The tests use FastAPI's :class:`TestClient` (synchronous) against an
in-memory SQLite database seeded with a tiny synthetic FM26 snapshot.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fm_ai.app import create_app
from fm_ai.db.store import Database

FAKE_FMF = bytes((2, 1)) + b"afe." + bytes((8, 0, 0)) + b"\x00" * 60


@pytest.fixture
def seeded_database(tmp_path: Path) -> Iterator[Database]:
    database = Database(f"sqlite+aiosqlite:///{tmp_path / 'app.sqlite'}")

    async def populate() -> None:
        await database.initialize()
        await database.seed_rows(
            "players",
            [
                {
                    "unique_id": 1,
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
                    "goalkeeper": 5,
                    "finishing": 16,
                    "passing": 15,
                    "injured": 0,
                    "transfer_listed": 1,
                    "contract_end_date": "2027-06-30",
                },
                {
                    "unique_id": 2,
                    "name": "Bo Keeper",
                    "gender": "female",
                    "nationality": "Sweden",
                    "club": "Chelsea",
                    "playing_club": "Chelsea",
                    "age": "27",
                    "ca": 150,
                    "pa": 155,
                    "asking_price": 8_000_000,
                    "salary_weekly_raw": 25_000,
                    "goalkeeper": 19,
                    "reflexes": 17,
                    "handling": 16,
                    "injured": 0,
                    "transfer_listed": 0,
                },
            ],
        )
        await database.seed_rows(
            "staff",
            [
                {
                    "unique_id": 10,
                    "name": "Sam Coach",
                    "gender": "male",
                    "nationality": "Netherlands",
                    "club": "Ajax",
                    "job": "Manager",
                    "division": "Eredivisie",
                    "age": 45,
                    "ca": 150,
                    "pa": 160,
                    "salary_weekly_raw": 22_000,
                    "attacking": 15,
                    "defending": 12,
                    "fitness": 16,
                    "possession": 14,
                },
            ],
        )
        await database.seed_rows(
            "clubs",
            [
                {
                    "name": "Ajax",
                    "nation": "Netherlands",
                    "competition": "Eredivisie",
                    "reputation": 7000,
                    "balance": 12_000_000,
                    "transfer_budget": 5_000_000,
                },
                {
                    "name": "Chelsea",
                    "nation": "England",
                    "competition": "Premier League",
                    "reputation": 9000,
                    "balance": 100_000_000,
                    "transfer_budget": 50_000_000,
                },
            ],
        )
        await database.seed_rows(
            "competitions",
            [
                {"name": "Eredivisie", "nation": "Netherlands", "reputation": 7000, "gender": "male"},
                {"name": "Premier League", "nation": "England", "reputation": 9500, "gender": "male"},
            ],
        )
        await database.execute(
            "INSERT INTO load_metadata(meta_key, meta_value) VALUES(:k, :v)",
            {"k": "snapshot_id", "v": "snap-seed"},
        )
        await database.execute(
            "INSERT INTO load_metadata(meta_key, meta_value) VALUES(:k, :v)",
            {"k": "players_count", "v": "2"},
        )

    asyncio.run(populate())
    yield database


@pytest.fixture
def client(tmp_path: Path, seeded_database: Database) -> Iterator[TestClient]:
    app = create_app(
        database_url=str(seeded_database.url),
        data_directory=tmp_path,
    )
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------


def test_all_pages_render(client: TestClient) -> None:
    paths = [
        "/",
        "/players",
        "/staff",
        "/clubs",
        "/competitions",
        "/assistant",
        "/tactic",
        "/managed-club",
        "/shortlist",
        "/settings",
    ]
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, path
        assert "FM AI Assistent" in response.text
    # Every page exposes the navigation links.
    dashboard = client.get("/")
    for path, label in (
        ("/players", "Players"),
        ("/assistant", "AI Assistant"),
        ("/settings", "Settings"),
    ):
        assert f'href="{path}"' in dashboard.text
        assert label in dashboard.text


def test_dashboard_reports_snapshot_status(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "snap-seed" in response.text
    assert "Loaded" in response.text


def test_players_page_renders_filter_form(client: TestClient) -> None:
    response = client.get("/players?position=ST&paMin=160")
    assert response.status_code == 200
    assert "Ada Striker" not in response.text  # table loads via HTMX
    assert "Apply" in response.text


def test_players_page_rejects_unknown_position(client: TestClient) -> None:
    response = client.get("/players?position=ZZ")
    assert response.status_code == 400


# ---------------------------------------------------------------------
# HTMX table partials
# ---------------------------------------------------------------------


def test_players_table_returns_seeded_rows(client: TestClient) -> None:
    response = client.get("/players/table")
    assert response.status_code == 200
    assert "Ada Striker" in response.text
    assert "Bo Keeper" in response.text


def test_players_table_filters_by_pa_min(client: TestClient) -> None:
    response = client.get("/players/table?paMin=160")
    assert response.status_code == 200
    assert "Ada Striker" in response.text
    assert "Bo Keeper" not in response.text


def test_players_table_filters_by_position(client: TestClient) -> None:
    response = client.get("/players/table?position=GK")
    assert response.status_code == 200
    assert "Bo Keeper" in response.text
    assert "Ada Striker" not in response.text


def test_staff_table_returns_seeded_rows(client: TestClient) -> None:
    response = client.get("/staff/table")
    assert response.status_code == 200
    assert "Sam Coach" in response.text


def test_clubs_table_returns_seeded_rows(client: TestClient) -> None:
    response = client.get("/clubs/table")
    assert response.status_code == 200
    assert "Ajax" in response.text
    assert "Chelsea" in response.text


def test_competitions_table_returns_seeded_rows(client: TestClient) -> None:
    response = client.get("/competitions/table")
    assert response.status_code == 200
    assert "Eredivisie" in response.text


# ---------------------------------------------------------------------
# Detail modals
# ---------------------------------------------------------------------


def test_player_detail_renders_modal(client: TestClient) -> None:
    response = client.get("/players/detail/1")
    assert response.status_code == 200
    assert "Ada Striker" in response.text
    assert "ST" in response.text  # formatted position text
    assert "Attributes" in response.text
    assert "Positions" in response.text
    assert "position-cell" in response.text


def test_player_detail_returns_404_for_missing_player(client: TestClient) -> None:
    response = client.get("/players/detail/9999")
    assert response.status_code == 404


def test_staff_detail_renders_coaching_panel(client: TestClient) -> None:
    response = client.get("/staff/detail/10")
    assert response.status_code == 200
    assert "Sam Coach" in response.text
    assert "Coaching roles" in response.text
    assert "Attacking" in response.text


# ---------------------------------------------------------------------
# Snapshot / status
# ---------------------------------------------------------------------


def test_snapshot_status_partial_reports_loaded(client: TestClient) -> None:
    response = client.get("/snapshot/status")
    assert response.status_code == 200
    assert "Loaded" in response.text
    assert "2 players" in response.text


def test_snapshot_refresh_returns_status_partial(client: TestClient) -> None:
    response = client.post("/snapshot/refresh")
    assert response.status_code == 200
    assert "Loaded" in response.text


# ---------------------------------------------------------------------
# Managed club
# ---------------------------------------------------------------------


def test_managed_club_detect_and_toggle(client: TestClient) -> None:
    response = client.post(
        "/managed-club/detect",
        data={"club_name": "Ajax", "competition": "Eredivisie", "nation": "NL", "manager": "John"},
    )
    assert response.status_code == 200
    assert "available" in response.text

    toggle = client.post("/managed-club/toggle", data={"enabled": "false"})
    assert toggle.status_code == 200
    assert "no" in toggle.text  # include_in_chats: no


# ---------------------------------------------------------------------
# Tactic upload / toggle / clear
# ---------------------------------------------------------------------


def test_tactic_upload_accepts_fmf_bytes(client: TestClient, tmp_path: Path) -> None:
    response = client.post(
        "/tactic/upload",
        files={"file": ("my_tactic.fmf", FAKE_FMF, "application/octet-stream")},
        data={"enabled": "true"},
    )
    assert response.status_code == 200
    assert "my_tactic" in response.text
    persisted = tmp_path / "tactic.json"
    assert persisted.exists()
    assert "my_tactic" in persisted.read_text()


def test_tactic_upload_rejects_non_fmf_extension(client: TestClient) -> None:
    response = client.post(
        "/tactic/upload",
        files={"file": ("notes.txt", b"hello", "text/plain")},
        data={"enabled": "true"},
    )
    assert response.status_code == 400
    assert ".fmf" in response.text


def test_tactic_toggle_and_clear(client: TestClient) -> None:
    client.post(
        "/tactic/upload",
        files={"file": ("my_tactic.fmf", FAKE_FMF, "application/octet-stream")},
        data={"enabled": "true"},
    )
    toggled = client.post("/tactic/toggle", data={"enabled": "false"})
    assert toggled.status_code == 200
    cleared = client.post("/tactic/clear")
    assert cleared.status_code == 200
    assert "idle" in cleared.text or "empty" in cleared.text


# ---------------------------------------------------------------------
# Shortlist creation
# ---------------------------------------------------------------------


def test_shortlist_create_returns_json(client: TestClient, tmp_path: Path) -> None:
    response = client.post(
        "/shortlist/create",
        data={"name": "Targets", "player_unique_ids": "100, 200\n300"},
        headers={"accept": "application/json"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["shortlist_name"] == "Targets"
    assert body["player_unique_ids"] == [100, 200, 300]
    assert body["bytes"] > 0
    assert (tmp_path / "shortlists").is_dir()


def test_shortlist_create_returns_html_partial(client: TestClient) -> None:
    response = client.post(
        "/shortlist/create",
        data={"name": "Targets", "player_unique_ids": "1, 2"},
        headers={"accept": "text/html"},
    )
    assert response.status_code == 200
    assert "Shortlist created" in response.text


def test_shortlist_create_rejects_invalid_ids(client: TestClient) -> None:
    response = client.post(
        "/shortlist/create",
        data={"name": "Targets", "player_unique_ids": "abc"},
        headers={"accept": "application/json"},
    )
    assert response.status_code == 400


def test_shortlist_create_rejects_empty_name(client: TestClient) -> None:
    response = client.post(
        "/shortlist/create",
        data={"name": "  ", "player_unique_ids": "1"},
        headers={"accept": "application/json"},
    )
    assert response.status_code == 400


# ---------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------


def test_settings_persists_currency(client: TestClient, tmp_path: Path) -> None:
    response = client.post("/settings", data={"currency": "USD"})
    assert response.status_code == 200
    assert "USD" in response.text

    persisted = tmp_path / "fm-ai-assistent.properties"
    assert persisted.exists()
    assert "USD" in persisted.read_text()


def test_settings_rejects_unknown_currency(client: TestClient) -> None:
    response = client.post(
        "/settings",
        data={"currency": "XYZ"},
        headers={"accept": "application/json"},
    )
    assert response.status_code == 400


# ---------------------------------------------------------------------
# Chat provider endpoints
# ---------------------------------------------------------------------


def test_provider_availability_lists_all_providers(client: TestClient) -> None:
    for provider in ("codex", "antigravity", "copilot"):
        response = client.get(f"/assistant/{provider}/availability")
        assert response.status_code == 200, provider
        payload = response.json()
        assert payload["provider"] == provider
        assert "state" in payload
        assert "ready" in payload


def test_provider_availability_404_for_unknown_provider(client: TestClient) -> None:
    response = client.get("/assistant/unknown/availability")
    assert response.status_code == 404


def test_assistant_stream_emits_sse_events(client: TestClient) -> None:
    with client.stream(
        "GET",
        "/assistant/codex/stream?prompt=hello",
        headers={"accept": "text/event-stream"},
    ) as response:
        assert response.status_code == 200
        chunks: list[str] = []
        for chunk in response.iter_text():
            chunks.append(chunk)
            if len("".join(chunks)) > 256:
                break
    text = "".join(chunks)
    assert text.startswith("data: ")
    assert "assistant_delta" in text or "status" in text
    assert "turn_completed" in text


def test_assistant_approval_records_decision(client: TestClient) -> None:
    response = client.post("/assistant/codex/approval", json={"request_id": 7, "decision": "allow_once"})
    assert response.status_code == 200
    payload = response.json()
    assert payload == {
        "provider": "codex",
        "request_id": 7,
        "decision": "allow_once",
        "applied": True,
    }


def test_assistant_approval_rejects_non_json_body(client: TestClient) -> None:
    response = client.post(
        "/assistant/codex/approval",
        content="not json",
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 400


def test_assistant_conversation_focused_on_player(client: TestClient) -> None:
    response = client.post(
        "/assistant/codex/conversation",
        data={"player_unique_id": 1},
    )
    assert response.status_code == 200
    assert "Ada Striker" in response.text


def test_assistant_conversation_history_returns_placeholder(client: TestClient) -> None:
    response = client.get("/assistant/codex/conversation")
    assert response.status_code == 200
    assert "No history yet" in response.text


# ---------------------------------------------------------------------
# Static assets
# ---------------------------------------------------------------------


def test_static_assets_are_mounted(client: TestClient) -> None:
    response = client.get("/static/app.css")
    assert response.status_code == 200
    assert "--fmai-green" in response.text

    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "htmx:afterRequest" in script.text


# ---------------------------------------------------------------------
# Position level helper
# ---------------------------------------------------------------------


def test_position_level_classifier() -> None:
    from fm_ai.web.routes import _position_level

    assert _position_level(20) == "natural"
    assert _position_level(16) == "natural"
    assert _position_level(15) == "accomplished"
    assert _position_level(14) == "accomplished"
    assert _position_level(10) == "competent"
    assert _position_level(5) == "can"
    assert _position_level(0) == "cannot"
    assert _position_level(None) == "cannot"
