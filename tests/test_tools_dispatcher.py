"""Tool dispatcher coverage — ToolSet argument forwarding and validation."""

from __future__ import annotations

from typing import Any

from fm_ai.mcp.schema import LockedAssignment, PlayerQuote
from fm_ai.mcp.tools import ToolBackend, ToolSet
from fm_ai.mcp.tools import _drop_none as drop_none


class RecordingBackend(ToolBackend):
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, arguments))
        return {"echo": name, "arguments": arguments}


def test_drop_none_removes_only_none_values() -> None:
    assert drop_none({"a": 1, "b": None, "c": "", "d": 0}) == {"a": 1, "c": "", "d": 0}
    assert drop_none({}) == {}


def test_default_backend_reports_no_snapshot() -> None:
    import asyncio

    response = asyncio.run(ToolBackend().call("fm26_find_clubs", {}))
    assert response["status"] == "no_snapshot_loaded"


def test_find_clubs_forwards_arguments_and_drops_none() -> None:
    import asyncio

    backend = RecordingBackend()
    toolset = ToolSet(backend)
    asyncio.run(toolset.fm26_find_clubs(name="Feyenoord", limit=5))
    name, arguments = backend.calls[0]
    assert name == "fm26_find_clubs"
    assert arguments == {"name": "Feyenoord", "limit": 5}


def test_find_players_forwards_position_filters() -> None:
    import asyncio

    backend = RecordingBackend()
    toolset = ToolSet(backend)
    asyncio.run(
        toolset.fm26_find_players(
            position="ST",
            minimumPositionScore=16,
            transferListed=True,
            injured=False,
            minimumAttributes={"PASSING": 10},
        )
    )
    _, arguments = backend.calls[0]
    assert arguments["position"] == "ST"
    assert arguments["minimumPositionScore"] == 16
    assert arguments["transferListed"] is True
    assert arguments["injured"] is False
    assert arguments["minimumAttributes"] == {"PASSING": 10}


def test_find_staff_forwards_coaching_role() -> None:
    import asyncio

    backend = RecordingBackend()
    toolset = ToolSet(backend)
    asyncio.run(toolset.fm26_find_staff(coachingRole="attacking", minimumCoachingStars=3.5))
    _, arguments = backend.calls[0]
    assert arguments["coachingRole"] == "attacking"
    assert arguments["minimumCoachingStars"] == 3.5


def test_update_recruitment_case_forwards_enum_fields() -> None:
    import asyncio

    backend = RecordingBackend()
    toolset = ToolSet(backend)
    asyncio.run(
        toolset.fm26_update_recruitment_case(
            playerUniqueId=100,
            interestStatus="interested",
            dealStage="negotiating",
            quotedFee=1_000_000,
        )
    )
    _, arguments = backend.calls[0]
    assert arguments["playerUniqueId"] == 100
    assert arguments["interestStatus"] == "interested"
    assert arguments["quotedFee"] == 1_000_000


def test_optimize_lineup_forwards_locks_and_exclusions() -> None:
    import asyncio

    backend = RecordingBackend()
    toolset = ToolSet(backend)
    asyncio.run(
        toolset.fm26_optimize_lineup(
            managingClub="Test FC",
            lockedAssignments=[LockedAssignment(tacticSlot=1, playerUniqueId=5)],
            unavailablePlayerUniqueIds=[9, 10],
            alternativeLimit=2,
        )
    )
    _, arguments = backend.calls[0]
    assert arguments["lockedAssignments"][0] == {"tacticSlot": 1, "playerUniqueId": 5}
    assert arguments["unavailablePlayerUniqueIds"] == [9, 10]


def test_transfer_shortlist_forwards_role_with_position() -> None:
    import asyncio

    backend = RecordingBackend()
    toolset = ToolSet(backend)
    asyncio.run(toolset.fm26_transfer_shortlist(managingClub="Test FC", position="DMC", roleName="Volante"))
    _, arguments = backend.calls[0]
    assert arguments["roleName"] == "Volante"
    assert arguments["position"] == "DMC"


def test_plan_squad_moves_forwards_quotes() -> None:
    import asyncio

    backend = RecordingBackend()
    toolset = ToolSet(backend)
    asyncio.run(
        toolset.fm26_plan_squad_moves(
            incomingPlayerUniqueIds=[1, 2],
            outgoingPlayerUniqueIds=[3],
            quotes=[PlayerQuote(playerUniqueId=1, fee=5_000_000, weeklyWage=50_000)],
        )
    )
    _, arguments = backend.calls[0]
    assert arguments["incomingPlayerUniqueIds"] == [1, 2]
    assert arguments["quotes"][0]["fee"] == 5_000_000  # model_dump at dispatch


def test_find_replacements_forwards_xor_selector() -> None:
    import asyncio

    backend = RecordingBackend()
    toolset = ToolSet(backend)
    asyncio.run(toolset.fm26_find_replacements(managingClub="Test FC", referencePlayerUniqueId=42, actualPosition="ST"))
    _, arguments = backend.calls[0]
    assert arguments["actualPosition"] == "ST"
    assert arguments["referencePlayerUniqueId"] == 42
    assert "tacticSlot" not in arguments


def test_all_twenty_tools_exist_on_toolset() -> None:
    toolset = ToolSet()
    expected = [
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
    ]
    for tool_name in expected:
        assert callable(getattr(toolset, tool_name)), f"missing {tool_name}"
