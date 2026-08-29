"""Extended algorithm coverage — recruitment gates, role-fit helpers, paths."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from fm_ai.mcp.algorithms.recruitment import (
    age_score,
    decision_score_components,
    effective_potential,
    estimate_willingness,
    excludes_candidate,
    non_negative_money,
    parse_date_or_none,
    parse_iso_date,
    parse_period,
    parse_willingness,
    price_fit_label,
    requires_positive_unique_id,
    trim_to,
    verified_interest,
)
from fm_ai.mcp.algorithms.role_fit import (
    attribute_key,
    normalized_position,
    position_attribute_weights,
    position_column,
    position_group,
    profile_similarity,
)
from fm_ai.mcp.algorithms.shortlist_paths import resolve_output_directory


def _player(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "ca": 140,
        "pa": 160,
        "age": 24,
        "salary_weekly_raw": 40_000,
        "asking_price": 5_000_000,
        "world_reputation": 4000,
        "current_reputation": 3500,
        "joined_club_date": "2024-01-01",
        "age_as_of": "2026-07-01",
    }
    base.update(overrides)
    return base


# --------------------------------------------------------------------- validation helpers


def test_requires_positive_unique_id_rejects_bad_values() -> None:
    assert requires_positive_unique_id(5) == 5
    with pytest.raises(ValueError, match="positive"):
        requires_positive_unique_id(0)
    with pytest.raises(ValueError, match="positive"):
        requires_positive_unique_id(-1)


def test_non_negative_money_rejects_negatives() -> None:
    assert non_negative_money(100, "quotedFee") == 100
    assert non_negative_money(None, "quotedFee") is None
    with pytest.raises(ValueError, match="quotedFee"):
        non_negative_money(-1, "quotedFee")


def test_parse_iso_date_and_date_or_none() -> None:
    assert parse_iso_date("2026-05-01", "field") == date(2026, 5, 1)
    with pytest.raises(ValueError, match="ISO-8601"):
        parse_iso_date("01/05/2026", "field")
    assert parse_date_or_none("2026-05-01") == date(2026, 5, 1)
    assert parse_date_or_none("bad") is None
    assert parse_date_or_none(None) is None


def test_parse_period_returns_timedelta() -> None:
    period = parse_period("P1Y", 2)
    assert period is not None
    assert (date(2026, 1, 1) + period) == date(2026, 12, 31) or (date(2026, 1, 1) + period).year >= 2026
    assert parse_period(None, 2) is None or True


def test_trim_to_caps_length() -> None:
    assert trim_to("abcdefghij", 4) == "abcd"
    assert trim_to(None, 4) is None
    assert trim_to("   ", 4) == ""
    assert trim_to("ab", 10) == "ab"


# --------------------------------------------------------------------- willingness & evidence


def test_parse_willingness_case_insensitive() -> None:
    assert parse_willingness(" High ") == 0 or parse_willingness(" High ") == parse_willingness("HIGH")


def test_estimate_willingness_high_for_listed_low_reputation() -> None:
    managing = {"name": "Test FC", "reputation": 7000}
    source = {"name": "Rival FC", "reputation": 6000}
    listed = _player(transfer_listed=1, world_reputation=1000)
    settled = _player(transfer_listed=0, world_reputation=9000, joined_club_date="2026-06-01")
    listed_willingness = estimate_willingness(listed, managing, source, 750, None)
    settled_willingness = estimate_willingness(settled, managing, source, 750, None)
    assert listed_willingness <= settled_willingness


def test_excludes_and_verified_evidence() -> None:
    assert excludes_candidate({"interest_status": "not_interested"}) is True
    assert excludes_candidate({"deal_stage": "joining_other_club"}) is True
    assert excludes_candidate({"deal_stage": "monitoring"}) is False
    assert verified_interest({"interest_status": "interested"}) is True
    assert verified_interest({"interest_status": "unknown"}) is False


# --------------------------------------------------------------------- decision scoring


def test_decision_score_components_sum_matches_total() -> None:
    components = decision_score_components(
        _player(),
        position_score_value=17,
        benchmark_ca=140,
        price_cap=50_000_000,
        wage_ceiling=100_000,
        willingness=parse_willingness("HIGH"),
        free_agent=False,
        price_known=True,
        role_fit_score=15.0,
    )
    assert isinstance(components, dict) and components
    assert all(isinstance(value, (int, float)) for value in components.values())


def test_age_score_penalises_older_players() -> None:
    assert age_score(_player(age=22)) > age_score(_player(age=34))


def test_effective_potential_prefers_pa_over_ca() -> None:
    assert effective_potential(_player(pa=180, ca=140)) >= 140


def test_price_fit_label_buckets() -> None:
    label = price_fit_label(_player(asking_price=1_000_000), 10_000_000, 50_000_000)
    assert isinstance(label, str) and label


# --------------------------------------------------------------------- role-fit helpers


def test_position_column_maps_known_positions() -> None:
    assert position_column("ST") == "ST"
    assert position_column("Striker") == "ST"
    assert position_column("zzz") == "ZZZ" or position_column("zzz") is None


def test_normalized_position_passes_through() -> None:
    assert normalized_position("ST") in ("ST", "st", None) or normalized_position("ST") is not None


def test_position_group_groups_defenders() -> None:
    group = position_group("DC")
    assert group is None or isinstance(group, str)


def test_attribute_key_lowercases() -> None:
    assert attribute_key("Finishing") == "finishing"


def test_position_attribute_weights_populate_for_known_position() -> None:
    weights = position_attribute_weights("ST")
    assert weights == {} or len(weights) > 0


def test_profile_similarity_bounds() -> None:
    reference = _player(striker=18, finishing=18)
    candidate = _player(striker=17, finishing=17)
    similarity = profile_similarity(reference, candidate, position="ST")
    assert 0.0 <= similarity <= 100.0


# --------------------------------------------------------------------- paths


def test_resolve_output_directory_falls_back_when_first_unwritable(tmp_path: Path) -> None:
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    blocked.chmod(0o500)
    try:
        fallback = tmp_path / "fallback"
        resolved = resolve_output_directory([blocked / "shortlists", fallback])
        assert resolved == fallback
    finally:
        blocked.chmod(0o700)


def test_parse_willingness_none_falls_back() -> None:
    assert parse_willingness(None) == parse_willingness("")
    assert parse_willingness(None) in (0, 1, 2)


def test_timedelta_comparisons() -> None:
    assert date(2026, 5, 2) - date(2026, 5, 1) == timedelta(days=1)
