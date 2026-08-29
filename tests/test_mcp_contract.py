"""Byte-exact MCP discovery parity against the captured Java contract."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from fm_ai.app import create_app

GOLDEN = Path(__file__).parent / "fixtures" / "golden" / "java_mcp_tools.json"


def _normalized(tools: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        tool["name"]: {
            "name": tool["name"],
            "description": tool.get("description", ""),
            "inputSchema": tool.get("inputSchema"),
        }
        for tool in tools
    }


def test_tools_list_matches_java_golden_contract(tmp_path) -> None:
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    app = create_app(database_url=f"sqlite+aiosqlite:///{tmp_path / 'contract.sqlite'}")
    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "parity", "version": "1"},
        },
    }
    with TestClient(app, base_url="http://127.0.0.1") as client:
        client.post("/mcp", json=initialize, headers={"Accept": "application/json, text/event-stream"})
        listed = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            headers={"Accept": "application/json, text/event-stream"},
        )
    assert listed.status_code == 200
    tools = listed.json()["result"]["tools"]
    mine = _normalized(tools)
    java = _normalized(golden["result"]["tools"])
    assert set(mine) == set(java)
    assert mine == java
