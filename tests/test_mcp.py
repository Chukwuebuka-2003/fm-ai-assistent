from fastapi.testclient import TestClient

from fm_ai.app import create_app
from fm_ai.mcp.server import TOOL_NAMES

EXPECTED_TOOL_NAMES = {
    "fm26_find_clubs",
    "fm26_get_club_context",
    "fm26_find_players",
    "fm26_get_player_details",
    "fm26_find_staff",
    "fm26_get_staff_details",
    "fm26_get_staff_coaching_roles",
    "fm26_create_shortlist_file",
    "fm26_get_role_attributes",
    "fm26_transfer_shortlist",
    "fm26_optimize_lineup",
    "fm26_recruit_for_tactic_slot",
    "fm26_analyze_squad",
    "fm26_compare_players",
    "fm26_find_replacements",
    "fm26_plan_squad_moves",
    "fm26_update_recruitment_case",
    "fm26_get_recruitment_board",
    "fm26_get_data_status",
    "fm26_refresh_data",
}


def test_exactly_twenty_compatible_mcp_tools_are_registered():
    assert set(TOOL_NAMES) == EXPECTED_TOOL_NAMES
    assert len(TOOL_NAMES) == 20


def test_streamable_http_lists_exact_tools_and_typed_schemas(tmp_path):
    app = create_app(database_url=f"sqlite+aiosqlite:///{tmp_path / 'app.sqlite'}")
    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1"},
        },
    }

    with TestClient(app, base_url="http://127.0.0.1") as client:
        initialized = client.post(
            "/mcp",
            json=initialize,
            headers={"Accept": "application/json, text/event-stream"},
        )
        listed = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            headers={"Accept": "application/json, text/event-stream"},
        )

    assert initialized.status_code == 200
    assert listed.status_code == 200
    tools = listed.json()["result"]["tools"]
    assert {tool["name"] for tool in tools} == EXPECTED_TOOL_NAMES
    schemas = {tool["name"]: tool["inputSchema"] for tool in tools}
    assert schemas["fm26_create_shortlist_file"]["required"] == [
        "shortlistName",
        "playerUniqueIds",
    ]
    assert schemas["fm26_get_club_context"]["required"] == ["clubName"]
    assert schemas["fm26_find_staff"]["properties"]["minimumCoachingStars"]["anyOf"][0]["type"] == "number"
    assert schemas["fm26_plan_squad_moves"]["properties"]["quotes"]["anyOf"][0]["type"] == "array"
