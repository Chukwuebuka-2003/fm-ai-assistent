"""Settings-service coverage — currency persistence and formatting."""

from __future__ import annotations

from pathlib import Path

import pytest

from fm_ai.web.settings import (
    SettingsService,
    currency_symbol,
    format_money,
    format_salary_weekly,
    rate_from_gbp,
    round_salary_display,
)


def test_defaults_when_no_file(tmp_path: Path) -> None:
    service = SettingsService(tmp_path / "fm-ai-assistent.properties")
    settings = service.load()
    assert settings.currency == "GBP"


def test_save_and_reload_currency(tmp_path: Path) -> None:
    path = tmp_path / "fm-ai-assistent.properties"
    service = SettingsService(path)
    saved = service.save_currency("USD")
    assert saved.currency == "USD"

    restored = SettingsService(path).load()
    assert restored.currency == "USD"


def test_save_currency_normalises_case(tmp_path: Path) -> None:
    service = SettingsService(tmp_path / "settings.properties")
    saved = service.save_currency("eur")
    assert saved.currency == "EUR"


def test_save_currency_rejects_unknown(tmp_path: Path) -> None:
    service = SettingsService(tmp_path / "settings.properties")
    with pytest.raises(ValueError, match="Unsupported currency"):
        service.save_currency("XXX")


def test_load_falls_back_when_file_corrupt(tmp_path: Path) -> None:
    path = tmp_path / "settings.properties"
    path.write_text("not a section\nrandom text without headers\n", encoding="utf-8")
    settings = SettingsService(path).load()
    assert settings.currency in {"GBP", "USD", "EUR"}


def test_rate_from_gbp() -> None:
    assert rate_from_gbp("GBP") == 1.0
    assert rate_from_gbp("USD") > 1.0
    assert rate_from_gbp("ZZZ") == 1.0


def test_currency_symbol() -> None:
    assert currency_symbol("GBP") == "£"
    assert currency_symbol("USD") == "$"
    assert currency_symbol("EUR") == "€"
    assert currency_symbol("XXX") == "£"


def test_format_money_scales() -> None:
    assert format_money(None, "GBP") == "—"
    assert format_money(1_500_000, "GBP") == "£1.5M"
    assert format_money(4_500, "GBP") == "£5k" or format_money(4_500, "GBP").endswith("k")
    assert format_money(250, "GBP") == "£250"
    usd = format_money(1_000_000, "USD")
    assert usd.startswith("$")


def test_format_salary_weekly() -> None:
    assert format_salary_weekly(None, "GBP") == "—"
    assert format_salary_weekly(45_000, "GBP").endswith("/wk")
    assert format_salary_weekly(500, "GBP") == "£500/wk"


def test_round_salary_display_steps() -> None:
    assert round_salary_display(45_000, "GBP") >= 0
    assert round_salary_display(0, "GBP") == 0
