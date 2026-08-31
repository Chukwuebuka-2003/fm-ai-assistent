"""CLI launcher tests — argument handling, binding guard, uvicorn wiring."""

from __future__ import annotations

import sys
from typing import Any

import pytest

from fm_ai import __main__ as cli


def test_parses_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["fm-ai-assistent", "--no-browser"])
    parser_calls: list[dict[str, Any]] = []

    class FakeSettings:
        def __init__(self, **kwargs: Any) -> None:
            self.host = kwargs.get("host", "127.0.0.1")
            self.port = kwargs.get("port", 8080)
            self.database_url = "sqlite+aiosqlite:///memory"

        def validate_binding(self, allow_external: bool) -> None:
            parser_calls.append({"allow_external": allow_external})

    def fake_run(app: Any, **kwargs: Any) -> None:
        parser_calls.append({"uvicorn_host": kwargs.get("host"), "uvicorn_port": kwargs.get("port")})

    monkeypatch.setattr(cli, "Settings", FakeSettings)
    monkeypatch.setattr(cli, "create_app", lambda url: ("app", url))
    monkeypatch.setattr(cli.uvicorn, "run", fake_run)
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: parser_calls.append({"browser": url}))

    cli.main()

    flags = {key: value for item in parser_calls for key, value in item.items()}
    assert flags["allow_external"] is False
    assert flags["uvicorn_host"] == "127.0.0.1"
    assert flags["uvicorn_port"] == 8080
    assert "browser" not in flags  # --no-browser supplied


def test_browser_opens_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["fm-ai-assistent"])
    opened: list[str] = []

    class FakeSettings:
        def __init__(self, **kwargs: Any) -> None:
            self.host = "127.0.0.1"
            self.port = 8080
            self.database_url = "sqlite+aiosqlite:///memory"

        def validate_binding(self, allow_external: bool) -> None:
            pass

    monkeypatch.setattr(cli, "Settings", FakeSettings)
    monkeypatch.setattr(cli, "create_app", lambda url: ("app", url))
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: None)
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)

    cli.main()

    assert opened == ["http://127.0.0.1:8080"]


def test_allow_external_flag_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["fm-ai-assistent", "--allow-external", "--host", "0.0.0.0", "--no-browser"])
    seen: dict[str, Any] = {}

    class FakeSettings:
        def __init__(self, **kwargs: Any) -> None:
            self.host = kwargs.get("host", "127.0.0.1")
            self.port = kwargs.get("port", 8080)
            self.database_url = "sqlite+aiosqlite:///memory"

        def validate_binding(self, allow_external: bool) -> None:
            seen["allow_external"] = allow_external

    monkeypatch.setattr(cli, "Settings", FakeSettings)
    monkeypatch.setattr(cli, "create_app", lambda url: ("app", url))
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: None)

    cli.main()

    assert seen["allow_external"] is True
