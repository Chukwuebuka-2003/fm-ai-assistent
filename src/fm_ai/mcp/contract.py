from __future__ import annotations

import json
from importlib.resources import files
from typing import Any, cast

from mcp.server.fastmcp import FastMCP


def load_java_contract() -> list[dict[str, Any]]:
    resource = files("fm_ai.mcp").joinpath("java_contract.json")
    payload = json.loads(resource.read_text(encoding="utf-8"))
    return cast(list[dict[str, Any]], payload["tools"])


def apply_java_contract(server: FastMCP) -> None:
    """Expose the exact Spring AI tool descriptions and input schemas.

    FastMCP keeps runtime validators separately in ``fn_metadata``. Replacing
    these discovery fields therefore preserves Python validation while making
    tools/list byte-for-byte compatible with the retained Java contract.
    """
    registered = cast(dict[str, Any], server._tool_manager._tools)
    contract = load_java_contract()
    expected_names = {tool["name"] for tool in contract}
    if set(registered) != expected_names:
        missing = sorted(expected_names - set(registered))
        extra = sorted(set(registered) - expected_names)
        raise RuntimeError(f"MCP contract mismatch: missing={missing}, extra={extra}")
    for tool in contract:
        registered_tool = registered[tool["name"]]
        registered_tool.description = tool.get("description", "")
        registered_tool.parameters = tool["inputSchema"]
        registered_tool.output_schema = None
