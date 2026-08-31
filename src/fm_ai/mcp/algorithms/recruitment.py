"""FM26 recruitment validation and decision scoring — port of
``FmAiAssistentTools.transferShortlist`` helpers and
``RecruitmentCaseService.update``.

Mirrors ``com.github.fmaiassistent.recruitment.RecruitmentCaseService`` for
the validation gates, ``Willingness`` enum semantics, ``decisionScore``
formula and the evidence-based ``excludesCandidate`` /
``verifiedInterest`` overrides.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import IntEnum
from typing import Any

INTEREST_STATUSES: frozenset[str] = frozenset({"unknown", "interested", "not_interested"})

DEAL_STAGES: frozenset[str] = frozenset(
    {
        "monitoring",
        "bid_submitted",
        "bid_accepted",
        "bid_rejected",
        "contract_negotiation",
        "contract_agreed",
        "contract_rejected",
        "joining_other_club",
        "joined",
        "dismissed",
    }
)

SOURCES: frozenset[str] = frozenset({"user", "agent_enquiry", "game", "heuristic"})

EXCLUDED_DEAL_STAGES: frozenset[str] = frozenset({"contract_rejected", "joining_other_club", "joined", "dismissed"})

DEFAULT_VALID_DAYS = 30
SOURCE_CLUB_REPUTATION_MARGIN = 750


class Willingness(IntEnum):
    """Lower ordinal = higher willingness. Mirrors Java ``Willingness``."""

    HIGH = 0
    MEDIUM = 1
    LOW = 2


def parse_willingness(raw: str | None, fallback: Willingness = Willingness.LOW) -> Willingness:
    if raw is None or not raw.strip():
        return fallback
    try:
        return Willingness[raw.strip().upper()]
    except KeyError as exc:  # noqa: F841
        raise ValueError("minimumEstimatedWillingness must be high, medium or low") from None


def enum_value(
    raw: str | None,
    supported: Iterable[str],
    fallback: str,
    field: str,
) -> str:
    if raw is None or not raw.strip():
        return fallback
    normalized = raw.strip().lower().replace("-", "_").replace(" ", "_")
    if normalized not in supported:
        raise ValueError(f"{field} must be one of {sorted(supported)}")
    return normalized


def requires_positive_unique_id(value: int | None) -> int:
    if value is None or value <= 0:
        raise ValueError("playerUniqueId must be a positive FM Unique ID")
    return value


def non_negative_money(value: int | None, field: str) -> int | None:
    if value is not None and value < 0:
        raise ValueError(f"{field} cannot be negative")
    return value


def parse_iso_date(raw: str | None, field: str) -> date:
    if not raw or not raw.strip():
        raise ValueError(f"{field} must use ISO-8601 yyyy-MM-dd")
    try:
        return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"{field} must use ISO-8601 yyyy-MM-dd") from exc


def parse_date_or_none(raw: str | None) -> date | None:
    if not raw or not raw.strip():
        return None
    try:
        return datetime.strptime(raw.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def parse_period(raw: str | None, fallback_years: int) -> Any:
    """Parse ISO-8601 period or plain day count.

    Mirrors ``FmDecisionTools.parsePeriod`` — accepts plain ``\\d+`` strings
    as days, otherwise delegates to ``dateutil.parser.parse`` style via
    ``Period.parse`` semantics emulated here for the only two forms FM uses.
    """
    if not raw or not raw.strip():
        from datetime import timedelta

        return timedelta(days=365 * fallback_years)
    candidate = raw.strip()
    if re.fullmatch(r"\d+", candidate):
        from datetime import timedelta

        return timedelta(days=int(candidate))
    upper = candidate.upper()
    match = re.fullmatch(r"P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)W)?(?:(\d+)D)?", upper)
    if not match or not any(match.groups()):
        raise ValueError("minimumTimeAtCurrentClub must be an ISO period such as P1Y or plain days")
    years = int(match.group(1) or 0)
    months = int(match.group(2) or 0)
    weeks = int(match.group(3) or 0)
    days = int(match.group(4) or 0)
    from datetime import timedelta

    return timedelta(days=years * 365 + months * 30 + weeks * 7 + days)


def trim_to(value: str | None, maximum: int) -> str | None:
    if value is None:
        return None
    trimmed = value.strip()
    return trimmed[:maximum] if len(trimmed) > maximum else trimmed


def excludes_candidate(evidence: Mapping[str, Any] | None) -> bool:
    if not evidence:
        return False
    if evidence.get("interest_status") == "not_interested":
        return True
    return evidence.get("deal_stage") in EXCLUDED_DEAL_STAGES


def verified_interest(evidence: Mapping[str, Any] | None) -> bool:
    if not evidence:
        return False
    return evidence.get("interest_status") == "interested" and evidence.get("source") != "heuristic"


def validate_recruitment_case_update(
    *,
    interest_status: str | None,
    deal_stage: str | None,
    source: str | None,
    observed_game_date: str | None,
    valid_until_game_date: str | None,
) -> tuple[str, str, str, date, date]:
    """Run the same validation chain as ``RecruitmentCaseService.update``."""
    safe_interest = enum_value(interest_status, INTEREST_STATUSES, "unknown", "interestStatus")
    safe_stage = enum_value(deal_stage, DEAL_STAGES, "monitoring", "dealStage")
    safe_source = enum_value(source, SOURCES, "user", "source")
    observed = parse_iso_date(observed_game_date, "observedGameDate") if observed_game_date else None
    if observed is None:
        raise ValueError("observedGameDate must use ISO-8601 yyyy-MM-dd")
    valid_until = (
        parse_iso_date(valid_until_game_date, "validUntilGameDate")
        if valid_until_game_date
        else observed.replace(year=observed.year + 0)  # placeholder, see below
    )
    if valid_until_game_date is None:
        from datetime import timedelta

        valid_until = observed + timedelta(days=DEFAULT_VALID_DAYS)
    if valid_until < observed:
        raise ValueError("validUntilGameDate cannot be before observedGameDate")
    return safe_interest, safe_stage, safe_source, observed, valid_until


def _clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))


def _round1(value: float) -> float:
    return round(value, 1)


def _number(mapping: Mapping[str, Any], *keys: str) -> int:
    for key in keys:
        if key not in mapping:
            continue
        value = mapping[key]
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str) and value.strip():
            try:
                return int(value)
            except (ValueError, TypeError):
                continue
    return 0


def _development_factor(age: int) -> float:
    """Mirror Java ``developmentFactor``."""
    if age <= 21:
        return 1.0
    if age == 22:
        return 0.9
    if age == 23:
        return 0.8
    if age == 24:
        return 0.65
    if age == 25:
        return 0.5
    if age == 26:
        return 0.35
    if age == 27:
        return 0.2
    if age == 28:
        return 0.1
    if age == 29:
        return 0.05
    return 0.0


def effective_potential(player: Mapping[str, Any]) -> int:
    """Mirror Java ``effectivePotential`` — CA + growth * developmentFactor."""
    ca = _number(player, "ca", "CA")
    pa = _number(player, "pa", "PA")
    if pa <= 0:
        return ca
    available_growth = max(0, pa - ca)
    age = _number(player, "age", "Age")
    if age <= 0:
        age = 40
    return ca + round(available_growth * _development_factor(age))


def age_score(player: Mapping[str, Any]) -> float:
    """Mirror Java ``ageScore`` heuristic."""
    age_value = _number(player, "age", "Age")
    if age_value <= 0:
        return 0.05
    if age_value <= 20:
        return 1.0
    if age_value <= 23:
        return 0.95
    if age_value <= 26:
        return 0.85
    if age_value <= 29:
        return 0.7
    if age_value <= 32:
        return 0.5
    if age_value <= 35:
        return 0.25
    return 0.05


def _highest_reputation(player: Mapping[str, Any]) -> int:
    return max(
        _number(player, "current_reputation", "CurrentReputation"),
        _number(player, "home_reputation", "HomeReputation"),
        _number(player, "world_reputation", "WorldReputation"),
    )


def estimate_willingness(
    player: Mapping[str, Any],
    managing_club: Mapping[str, Any],
    source_club: Mapping[str, Any] | None,
    reputation_margin: int,
    minimum_time_at_current_club: Any,
) -> Willingness:
    """Mirror Java ``willingness`` heuristic."""
    managing_reputation = _number(managing_club, "reputation", "Reputation")
    player_gap = _highest_reputation(player) - managing_reputation
    source_reputation = _number(source_club, "reputation", "Reputation") if source_club else 0
    source_gap = source_reputation - managing_reputation
    listed = bool(player.get("transfer_listed") or player.get("listed_for_loan"))
    recently_joined = _recently_joined(player, minimum_time_at_current_club)
    if (
        player_gap > reputation_margin + (500 if listed else 0)
        or (source_gap > SOURCE_CLUB_REPUTATION_MARGIN and not listed)
        or (recently_joined and not listed)
    ):
        return Willingness.LOW
    if player_gap > 0 or source_gap > 250 or recently_joined:
        return Willingness.MEDIUM
    return Willingness.HIGH


def _recently_joined(player: Mapping[str, Any], minimum_time: Any) -> bool:
    joined = player.get("joined_club_date") or player.get("JoinedClubDate")
    game_date = player.get("age_as_of") or player.get("AgeAsOf")
    if not joined or not game_date:
        return False
    try:
        joined_date = datetime.strptime(str(joined), "%Y-%m-%d").date()
        game = datetime.strptime(str(game_date), "%Y-%m-%d").date()
    except ValueError:
        return False
    if isinstance(minimum_time, timedelta):
        return bool((game - joined_date) < minimum_time)
    return False


@dataclass(frozen=True)
class ScoredCandidate:
    player: Mapping[str, Any]
    source_club: Mapping[str, Any] | None
    position_score: int
    role_fit: float | None
    willingness: Willingness
    price_known: bool
    free_agent: bool
    evidence: Mapping[str, Any] | None
    decision_score: float


def decision_score(
    player: Mapping[str, Any],
    position_score_value: int,
    benchmark_ca: int,
    price_known: bool,
    free_agent: bool,
    price_cap: int,
    wage_ceiling: int,
    willingness: Willingness,
    role_fit_score: float | None,
) -> float:
    """Java ``decisionScore`` faithful port."""
    ca = _number(player, "ca", "CA")
    pa = effective_potential(player)
    salary = _number(player, "salary_weekly_raw", "SalaryWeeklyRaw")
    asking_price = _number(player, "asking_price", "AskingPrice")

    position = _clamp(position_score_value / 20.0)
    ca_norm = _clamp(ca / 200.0)
    future_quality = _clamp(pa / 200.0)
    improvement = 1.0 if benchmark_ca <= 0 else _clamp((ca - benchmark_ca + 25.0) / 50.0)
    growth = _clamp((pa - ca) / 50.0)
    age = age_score(player)
    price = (
        1.0
        if free_agent
        else 0.35
        if not price_known
        else 0.0
        if price_cap <= 0
        else _clamp(1.0 - asking_price / price_cap)
    )
    wage = 1.0 if salary == 0 else 0.35 if wage_ceiling <= 0 else _clamp(wage_ceiling / salary)
    willingness_score = 1.0 if willingness == Willingness.HIGH else 0.6 if willingness == Willingness.MEDIUM else 0.25
    if role_fit_score is not None:
        return _round1(
            position * 15
            + ca_norm * 20
            + future_quality * 10
            + improvement * 15
            + growth * 5
            + age * 5
            + _clamp(role_fit_score / 20.0) * 20
            + ((price + wage) / 2.0) * 5
            + willingness_score * 5
        )
    return _round1(
        position * 20
        + ca_norm * 25
        + future_quality * 10
        + improvement * 15
        + growth * 10
        + age * 10
        + ((price + wage) / 2.0) * 5
        + willingness_score * 5
    )


def decision_score_components(
    player: Mapping[str, Any],
    position_score_value: int,
    benchmark_ca: int,
    price_cap: int,
    wage_ceiling: int,
    willingness: Willingness,
    free_agent: bool,
    price_known: bool,
    role_fit_score: float | None,
) -> dict[str, float]:
    """Java ``decisionScoreComponents`` faithful port."""
    ca = _number(player, "ca", "CA")
    pa = effective_potential(player)
    salary = _number(player, "salary_weekly_raw", "SalaryWeeklyRaw")
    asking_price = _number(player, "asking_price", "AskingPrice")
    position = _clamp(position_score_value / 20.0)
    ca_norm = _clamp(ca / 200.0)
    future_quality = _clamp(pa / 200.0)
    improvement = 1.0 if benchmark_ca <= 0 else _clamp((ca - benchmark_ca + 25.0) / 50.0)
    growth = _clamp((pa - ca) / 50.0)
    age = age_score(player)
    price = (
        1.0
        if free_agent
        else 0.35
        if not price_known
        else 0.0
        if price_cap <= 0
        else _clamp(1.0 - asking_price / price_cap)
    )
    wage = 1.0 if salary == 0 else 0.35 if wage_ceiling <= 0 else _clamp(wage_ceiling / salary)
    willingness_score = 1.0 if willingness == Willingness.HIGH else 0.6 if willingness == Willingness.MEDIUM else 0.25
    has_role = role_fit_score is not None
    components: dict[str, float] = {
        "position": _round1(position * (15 if has_role else 20)),
        "current_ability": _round1(ca_norm * (20 if has_role else 25)),
        "future_quality": _round1(future_quality * 10),
        "squad_improvement": _round1(improvement * 15),
        "growth": _round1(growth * (5 if has_role else 10)),
        "age": _round1(age * (5 if has_role else 10)),
        "price_and_current_wage": _round1(((price + wage) / 2.0) * 5),
        "estimated_willingness": _round1(willingness_score * 5),
    }
    if has_role:
        components["role_fit"] = _round1(_clamp((role_fit_score or 0.0) / 20.0) * 20)
    return components


def price_fit_label(player: Mapping[str, Any], club_budget: int, price_cap: int) -> str:
    """Java ``priceFit`` label helper."""
    asking_price = _number(player, "asking_price", "AskingPrice")
    if not player.get("club"):
        return "free_agent"
    if asking_price == 0:
        return "unknown"
    if asking_price <= club_budget:
        return "within_budget"
    if asking_price <= price_cap:
        return "requires_sales"
    return "over_ceiling"


def timedelta_to_iso_period(td: Any) -> str:
    """Convert timedelta to ISO-8601 period string like P1Y."""
    if not hasattr(td, "days"):
        return str(td)
    days = td.days
    if days <= 0:
        return "P0D"
    years = days // 365
    remainder = days % 365
    months = remainder // 30
    days_left = remainder % 30
    parts = ["P"]
    if years:
        parts.append(f"{years}Y")
    if months:
        parts.append(f"{months}M")
    if days_left or not (years or months):
        parts.append(f"{days_left}D")
    return "".join(parts)


__all__ = [
    "DEAL_STAGES",
    "DEFAULT_VALID_DAYS",
    "EXCLUDED_DEAL_STAGES",
    "INTEREST_STATUSES",
    "SOURCE_CLUB_REPUTATION_MARGIN",
    "SOURCES",
    "ScoredCandidate",
    "Willingness",
    "age_score",
    "decision_score",
    "decision_score_components",
    "effective_potential",
    "enum_value",
    "estimate_willingness",
    "excludes_candidate",
    "non_negative_money",
    "parse_iso_date",
    "parse_date_or_none",
    "parse_period",
    "parse_willingness",
    "price_fit_label",
    "requires_positive_unique_id",
    "trim_to",
    "validate_recruitment_case_update",
    "verified_interest",
]
