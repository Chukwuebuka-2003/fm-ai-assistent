"""Provider adapter coverage — Codex, Antigravity, Copilot seams."""

from __future__ import annotations

import json

from fm_ai.web.providers import (
    AvailabilityState,
    CopilotAdapter,
    ProviderId,
    ProviderRegistry,
    antigravity_command,
    codex_approval_response,
    codex_initialize_request,
    codex_thread_start,
    codex_turn_interrupt,
    codex_turn_start,
    copilot_permission_decision,
    copilot_session_config,
    encode_sse,
    event_payload,
)


def test_provider_registry_lists_three_providers() -> None:
    registry = ProviderRegistry()
    providers = registry.all()
    assert {provider.id for provider in providers} == {
        ProviderId.CODEX,
        ProviderId.ANTIGRAVITY,
        ProviderId.COPILOT,
    }


def test_codex_adapter_reports_ready() -> None:
    registry = ProviderRegistry()
    adapter = registry.get(ProviderId.CODEX)
    availability = adapter.availability()
    assert availability.state == AvailabilityState.READY
    assert availability.ready() is True


def test_antigravity_adapter_reports_ready() -> None:
    registry = ProviderRegistry()
    adapter = registry.get(ProviderId.ANTIGRAVITY)
    assert adapter.availability().state == AvailabilityState.READY


def test_copilot_adapter_reports_ready() -> None:
    adapter = CopilotAdapter()
    assert adapter.availability().state == AvailabilityState.READY


def test_codex_initialize_request_envelope() -> None:
    request = codex_initialize_request("pytest", "1.2.3")
    assert request["jsonrpc"] == "2.0"
    params = request["params"]
    assert params["clientInfo"]["name"] == "pytest"
    assert params["clientInfo"]["version"] == "1.2.3"


def test_codex_thread_and_turn_requests() -> None:
    start = codex_thread_start("/tmp/workdir")
    assert start["method"].endswith("thread/start") or "thread" in start["method"]

    turn = codex_turn_start("thread-1", "analyze squad")
    assert turn["params"]["threadId"] == "thread-1"
    assert "analyze squad" in json.dumps(turn)

    interrupt = codex_turn_interrupt("thread-1", "turn-9")
    assert interrupt["params"]["turnId"] == "turn-9"


def test_codex_approval_response() -> None:
    response = codex_approval_response(7, {"decision": "approved"})
    assert response["id"] == 7


def test_antigravity_command_includes_stream_json() -> None:
    command = antigravity_command("analyze squad")
    rendered = " ".join(command)
    assert "--output-format" in rendered and "stream-json" in rendered
    assert rendered.startswith("agy -p analyze squad")


def test_copilot_session_config_and_permission() -> None:
    config = copilot_session_config(model="gpt-5", reasoning_effort="high")
    assert config["model"] == "gpt-5"

    decision = copilot_permission_decision(3, allow=True)
    assert decision["id"] == 3
    assert decision["result"]["decision"] == "allow"


def test_encode_sse_formats_data_line() -> None:
    chunk = encode_sse(event_payload("assistant_delta", text="hi"))
    assert chunk.startswith(b"data: ")
    assert b"assistant_delta" in chunk
    assert chunk.endswith(b"\n\n")


def test_adapters_stream_placeholder_turns() -> None:
    import asyncio

    async def collect() -> list[dict[str, str]]:
        adapter = ProviderRegistry().get(ProviderId.CODEX)
        conversation = await adapter.start_conversation(cwd="/tmp")
        return [event async for event in adapter.stream_turn(conversation["id"], "hello")]

    events = asyncio.run(collect())
    assert events[-1]["type"] == "turn_completed"


def test_no_secrets_in_provider_state() -> None:
    registry = ProviderRegistry()
    for adapter in registry.all():
        for key, value in vars(adapter).items():
            lowered = key.lower()
            if "key" in lowered or "token" in lowered or "secret" in lowered:
                assert value is None
