"""Application settings persisted to a small properties file."""

from __future__ import annotations

import configparser
from dataclasses import dataclass
from pathlib import Path

CURRENCIES = ("GBP", "USD", "EUR")
DEFAULT_CURRENCY = "GBP"
SETTINGS_FILE = "fm-ai-assistent.properties"
CURRENCY_RATES_FROM_GBP = {"GBP": 1.0, "USD": 1.27, "EUR": 1.17}


@dataclass(frozen=True, slots=True)
class Settings:
    currency: str = DEFAULT_CURRENCY
    settings_path: Path | None = None


class SettingsService:
    """Persists display currency between page loads.

    Stores data in ``fm-ai-assistent.properties`` under the application data
    directory.  Never holds AI secrets — only the display currency used to
    format wages and asking prices in the UI.
    """

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> Settings:
        parser = configparser.ConfigParser()
        if self.path.exists():
            try:
                parser.read(self.path, encoding="utf-8")
            except configparser.Error:
                return Settings(currency=DEFAULT_CURRENCY, settings_path=self.path)
        currency = parser.get("fm-ai-assistent", "currency", fallback=DEFAULT_CURRENCY).upper()
        if currency not in CURRENCIES:
            currency = DEFAULT_CURRENCY
        return Settings(currency=currency, settings_path=self.path)

    def save_currency(self, currency: str) -> Settings:
        currency = currency.upper()
        if currency not in CURRENCIES:
            raise ValueError(f"Unsupported currency: {currency}")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        parser = configparser.ConfigParser()
        if self.path.exists():
            parser.read(self.path, encoding="utf-8")
        parser["fm-ai-assistent"] = {"currency": currency}
        with self.path.open("w", encoding="utf-8") as handle:
            parser.write(handle)
        return Settings(currency=currency, settings_path=self.path)


def rate_from_gbp(currency: str) -> float:
    return CURRENCY_RATES_FROM_GBP.get(currency.upper(), 1.0)


def currency_symbol(currency: str) -> str:
    return {"GBP": "£", "USD": "$", "EUR": "€"}.get(currency.upper(), "£")


def format_money(pounds: int | float | None, currency: str) -> str:
    if pounds is None:
        return "—"
    amount = float(pounds) * rate_from_gbp(currency)
    if amount >= 1_000_000:
        return f"{currency_symbol(currency)}{amount / 1_000_000:.1f}M"
    if amount >= 1_000:
        return f"{currency_symbol(currency)}{amount / 1_000:.0f}k"
    return f"{currency_symbol(currency)}{amount:.0f}"


def format_salary_weekly(weekly_pounds: int | float | None, currency: str) -> str:
    if weekly_pounds is None:
        return "—"
    amount = float(weekly_pounds) * rate_from_gbp(currency)
    if amount >= 1000:
        return f"{currency_symbol(currency)}{amount / 1000:.1f}k/wk"
    return f"{currency_symbol(currency)}{amount:.0f}/wk"


def _salary_step(amount: float) -> float:
    if amount < 5_000:
        return 10
    if amount < 10_000:
        return 50
    if amount < 25_000:
        return 100
    if amount < 50_000:
        return 500
    return 1000


def round_salary_display(weekly_pounds: int | float, currency: str) -> int:
    amount = float(weekly_pounds) * rate_from_gbp(currency)
    step = _salary_step(amount)
    return int(round(amount / step) * step)
