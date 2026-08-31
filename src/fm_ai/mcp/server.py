from collections.abc import Sequence
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ContentBlock

from fm_ai.mcp.tools import ToolBackend, ToolSet

TOOL_NAMES = (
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
)

_NO_ARGUMENT_TOOLS = {
    "fm26_get_recruitment_board",
    "fm26_get_staff_coaching_roles",
    "fm26_refresh_data",
}


class JavaCompatibleFastMCP(FastMCP[None]):
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Sequence[ContentBlock] | dict[str, Any]:
        if name in _NO_ARGUMENT_TOOLS and arguments:
            raise ToolError(f"Unrecognized tool arguments: {sorted(arguments)}")
        try:
            return await super().call_tool(name, arguments)
        except ToolError as exc:
            prefix = f"Error executing tool {name}: "
            message = str(exc)
            if message.startswith(prefix):
                raise ToolError(message.removeprefix(prefix)) from exc
            raise


def create_mcp_server(backend: ToolBackend | None = None) -> FastMCP[None]:
    server: FastMCP[None] = JavaCompatibleFastMCP(
        "fm-ai-assistent",
        instructions="Check fm26_get_data_status before decisions when freshness matters.",
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            allowed_hosts=[
                "127.0.0.1",
                "127.0.0.1:8080",
                "localhost",
                "localhost:8080",
                "testserver",
                "127.0.0.1:*",
                "localhost:*",
            ],
            allowed_origins=["http://127.0.0.1:8080", "http://localhost:8080"],
        ),
    )
    tools = ToolSet(backend)
    for name in TOOL_NAMES:
        server.tool(name=name)(getattr(tools, name))
    return server
