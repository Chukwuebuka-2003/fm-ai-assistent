"""Config settings coverage — env-var overrides and binding validation."""

from __future__ import annotations

import pytest

from fm_ai.config import Settings


def test_default_settings_bind_localhost() -> None:
    settings = Settings()
    assert settings.host == "127.0.0.1"
    assert settings.port == 8080
    assert "127.0.0.1" in settings.database_url or "sqlite" in settings.database_url


def test_validate_binding_allows_localhost_without_flag() -> None:
    Settings(host="127.0.0.1").validate_binding(False)
    Settings(host="localhost").validate_binding(False)


def test_validate_binding_rejects_external_without_flag() -> None:
    with pytest.raises(ValueError, match="external|allow"):
        Settings(host="0.0.0.0").validate_binding(False)


def test_validate_binding_allows_external_with_flag() -> None:
    Settings(host="0.0.0.0").validate_binding(True)


def test_database_url_override(tmp_path) -> None:
    settings = Settings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'x.sqlite'}")
    assert settings.database_url.endswith("x.sqlite")


def test_data_directory_override(tmp_path) -> None:
    settings = Settings(data_directory=tmp_path)
    assert settings.data_directory == tmp_path
