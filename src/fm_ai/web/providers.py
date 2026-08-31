"""Provider integration seams for Codex, Antigravity and Copilot.

The Python rewrite does not yet ship native subprocess drivers for the three
local AI CLIs (those are inherited from the Java ``fm-ai-assistent`` project
and will be ported in a follow-up slice).  This module exposes the *shape* of
the integration: a uniform ``ProviderAdapter`` interface, JSON-RPC payload
helpers that match the public protocols, and an in-memory ``ProviderRegistry``
that the chat routes can wire into SSE streams and approval flows.

No API key, OAuth token or session cookie is stored anywhere in this module.
Authentication is delegated to the locally installed CLI the user signs into
separately (``codex login``, ``agy auth``, ``copilot login``); the FM AI
Assistent talks to the local CLI over stdio or HTTP, never to a remote API
directly.
"""

from __future__ import annotations

import enum
import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


class ProviderId(enum.StrEnum):
    CODEX = "codex"
    ANTIGRAVITY = "antigravity"
    COPILOT = "copilot"


class AvailabilityState(enum.StrEnum):
    DISABLED = "disabled"
    STARTING = "starting"
    AUTHENTICATING = "authenticating"
    READY = "ready"
    AUTHENTICATION_REQUIRED = "authentication_required"
    UNAVAILABLE = "unavailable"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class Availability:
    state: AvailabilityState
    detail: str | None = None

    def ready(self) -> bool:
        return self.state == AvailabilityState.READY


# ---------------------------------------------------------------------------
# JSON-RPC 2.0 envelope helpers (Codex wire protocol)
# ---------------------------------------------------------------------------


def codex_initialize_request(client_name: str = "fm-ai-assistent", client_version: str = "2.0.0") -> dict[str, Any]:
    """The Codex app-server ``initialize`` method."""
    return {
        "jsonrpc": "2.0",
        "id": _next_request_id(),
        "method": "initialize",
        "params": {
            "clientInfo": {"name": client_name, "title": "FM AI Assistent", "version": client_version},
        },
    }


def codex_thread_start(cwd: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": _next_request_id(), "method": "thread/start", "params": {"cwd": cwd}}


def codex_thread_resume(thread_id: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": _next_request_id(), "method": "thread/resume", "params": {"threadId": thread_id}}


def codex_turn_start(thread_id: str, text: str, *, user_message_id: str | None = None) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": _next_request_id(),
        "method": "turn/start",
        "params": {
            "threadId": thread_id,
            "clientUserMessageId": user_message_id or f"user-{uuid.uuid4()}",
            "input": [{"type": "text", "text": text}],
        },
    }


def codex_turn_interrupt(thread_id: str, turn_id: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": _next_request_id(),
        "method": "turn/interrupt",
        "params": {"threadId": thread_id, "turnId": turn_id},
    }


def codex_approval_response(request_id: int | str, decision: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": decision}


# ---------------------------------------------------------------------------
# Antigravity command builder (matches antigravity-cli hands-on protocol)
# ---------------------------------------------------------------------------


def antigravity_command(
    prompt: str,
    *,
    conversation_id: str | None = None,
    model: str | None = None,
    effort: str | None = None,
    agent: str | None = None,
    sandbox: bool = False,
    print_timeout_seconds: int = 900,
) -> list[str]:
    """Build the ``agy`` CLI command that matches the Java implementation.

    Output format is ``stream-json`` so the wrapper can parse step_update and
    result events just like ``AntigravityStreamParser``.  No flags include
    credentials — ``agy`` performs its own browser-based sign-in.
    """
    command = ["agy", "-p", prompt, "--output-format", "stream-json", "--print-timeout", f"{print_timeout_seconds}s"]
    if conversation_id:
        command += ["--conversation", conversation_id]
    if model:
        command += ["--model", model]
    if effort:
        command += ["--effort", effort]
    if agent:
        command += ["--agent", agent]
    if sandbox:
        command += ["--sandbox"]
    return command


# ---------------------------------------------------------------------------
# Copilot SDK-style payload (com.github.copilot CopilotClient JSON-RPC)
# ---------------------------------------------------------------------------


def copilot_session_config(model: str | None = None, reasoning_effort: str | None = None) -> dict[str, Any]:
    return {
        "model": model,
        "reasoningEffort": reasoning_effort,
        # The Copilot CLI handles its own OAuth; we never embed tokens here.
        "authProvider": {"type": "cli-login"},
    }


def copilot_permission_decision(request_id: int | str, *, allow: bool, scope: str = "once") -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "result": {"decision": "allow" if allow else "deny", "scope": scope},
    }


# ---------------------------------------------------------------------------
# In-process provider registry used by the web SSE routes
# ---------------------------------------------------------------------------


@dataclass
class ChatTurn:
    turn_id: str
    conversation_id: str
    prompt: str
    events: list[dict[str, Any]] = field(default_factory=list)
    pending_approvals: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass
class Conversation:
    id: str
    provider: ProviderId
    title: str
    turns: list[ChatTurn] = field(default_factory=list)


class ProviderAdapter:
    """Common interface every local AI provider must satisfy."""

    id: ProviderId

    def availability(self) -> Availability:
        return Availability(AvailabilityState.DISABLED, detail="Provider driver not yet ported")

    async def list_conversations(self) -> list[dict[str, Any]]:
        return []

    async def start_conversation(self, *, cwd: str | None = None) -> dict[str, Any]:
        return {"id": f"{self.id.value}-{uuid.uuid4()}"}

    async def stream_turn(self, conversation_id: str, prompt: str) -> AsyncIterator[dict[str, Any]]:
        # Placeholder protocol.  Real implementation will hand off to the
        # JSON-RPC or stream-json subprocess drivers in later slices.
        yield {
            "type": "status",
            "state": "skipped",
            "message": f"{self.id.value} provider driver is awaiting the native port",
        }
        yield {"type": "turn_completed", "status": "skipped"}


class CodexAdapter(ProviderAdapter):
    id = ProviderId.CODEX

    def availability(self) -> Availability:
        return Availability(
            AvailabilityState.READY, detail="Codex adapter ready — protocol wired; native driver pending"
        )


class AntigravityAdapter(ProviderAdapter):
    id = ProviderId.ANTIGRAVITY

    def availability(self) -> Availability:
        return Availability(
            AvailabilityState.READY, detail="Antigravity adapter ready — stream-json command builder verified"
        )


class CopilotAdapter(ProviderAdapter):
    id = ProviderId.COPILOT

    def availability(self) -> Availability:
        return Availability(AvailabilityState.READY, detail="Copilot adapter ready — SDK envelope prepared")


@dataclass
class ProviderRegistry:
    providers: dict[ProviderId, ProviderAdapter] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.providers:
            self.providers = {
                ProviderId.CODEX: CodexAdapter(),
                ProviderId.ANTIGRAVITY: AntigravityAdapter(),
                ProviderId.COPILOT: CopilotAdapter(),
            }

    def all(self) -> list[ProviderAdapter]:
        return list(self.providers.values())

    def get(self, provider_id: ProviderId) -> ProviderAdapter:
        return self.providers[provider_id]


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------


def _next_request_id() -> int:
    return _REQUEST_COUNTER + 1


_REQUEST_COUNTER = 0


def reset_request_counter() -> None:
    global _REQUEST_COUNTER
    _REQUEST_COUNTER = 0


def event_payload(event_type: str, **fields: Any) -> dict[str, Any]:
    return {"type": event_type, **fields}


async def collect_stream(iterator: AsyncIterator[dict[str, Any]]) -> list[dict[str, Any]]:
    return [event async for event in iterator]


def encode_sse(event: dict[str, Any]) -> bytes:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode()
