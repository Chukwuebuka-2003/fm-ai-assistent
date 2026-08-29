"""Decision-algorithm parity tests — lineup optimizer, role fit, recruitment.

Ports the behavioral expectations of the Java services
(LineupOptimizerService, RoleFitService, RecruitmentCaseService) onto the
Python algorithm layer.
"""

from __future__ import annotations

from typing import Any

import pytest

from fm_ai.mcp.algorithms.lineup_optimizer import (
    Constraints,
    LockedAssignment,
    PlayerSnapshot,
    SlotDefinition,
    optimize,
)
from fm_ai.mcp.algorithms.recruitment import (
    Willingness,
    decision_score,
    excludes_candidate,
    parse_willingness,
    validate_recruitment_case_update,
)
from fm_ai.mcp.algorithms.role_fit import position_score, slot_fit
from fm_ai.mcp.algorithms.staff_ratings import BY_KEY, best_rating, calculate, normalize_role_key, quality


def _player_snapshot(unique_id: int) -> PlayerSnapshot:
    return PlayerSnapshot(uniqueId=unique_id, name=f"P{unique_id}", ca=140)


def _player(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "unique_id": 1,
        "name": "Test Player",
        "ca": 140,
        "pa": 160,
        "age": 24,
        "salary_weekly_raw": 40_000,
        "asking_price": 5_000_000,
        "striker": 17,
        "finishing": 17,
        "anticipation": 15,
        "composure": 15,
    }
    base.update(overrides)
    return base


def _slot(index: int = 1, position: str = "ST") -> dict[str, Any]:
    return {
        "slot": index,
        "position": position,
        "in_possession": {"position": position, "role": "Advanced Forward"},
        "out_of_possession": {"position": position, "role": "Pressing Forward"},
    }


def _slot_definition(index: int = 1, position: str = "ST") -> SlotDefinition:
    return SlotDefinition(
        index=index,
        position=position,
        in_possession={"position": position, "role": "Advanced Forward"},
        out_of_possession={"position": position, "role": "Pressing Forward"},
    )


def _fit_for(player: dict[str, Any]):
    def fit_for_slot(snapshot: PlayerSnapshot, slot: SlotDefinition) -> dict[str, Any]:
        fit = slot_fit(player, _slot(slot.index, slot.position or "ST"))
        return {
            "overall": float(fit.overall),
            "positionScore": int(fit.position_fit),
            "viable": fit.viable,
            "in_possession": fit.in_possession.to_map(),
            "out_of_possession": fit.out_of_possession.to_map(),
        }

    return fit_for_slot


# --------------------------------------------------------------------- staff ratings


def test_staff_rating_quality_scale_matches_java_tiers() -> None:
    assert quality(20) == "Elite"
    assert quality(18) == "Outstanding"
    assert quality(15) == "Very Good"
    assert quality(12) == "Good"
    assert quality(10) == "Average"
    assert quality(7) == "Competent"
    assert quality(4) == "Reasonable"
    assert quality(0) == "Unsuited"


def test_staff_rating_star_floor_matches_java_math() -> None:
    attributes = {
        "attacking": 14,
        "tactical": 14,
        "authority": 14,
        "determination": 14,
        "motivating": 14,
    }
    rating = calculate(attributes, BY_KEY["attacking_tactical"])
    assert rating is not None
    assert 0.5 <= rating.stars <= 5.0
    assert abs(rating.stars * 2 - round(rating.stars * 2)) < 1e-9


def test_normalize_role_key_accepts_display_and_key_forms() -> None:
    assert normalize_role_key("attacking") == "attacking"
    assert normalize_role_key("Attacking") == "attacking"


def test_best_rating_returns_best_role_when_attributes_present() -> None:
    attributes = {
        "attacking": 20,
        "tactical": 20,
        "authority": 20,
        "determination": 20,
        "motivating": 20,
        "defending": 2,
        "technical": 20,
        "fitness": 20,
        "possession": 20,
    }
    assert best_rating(attributes) is not None


def test_calculate_returns_none_when_attribute_missing() -> None:
    assert calculate({}, BY_KEY["attacking_tactical"]) is None


# --------------------------------------------------------------------- position / slot fit


def test_position_score_prefers_specialist() -> None:
    striker = _player(striker=20)
    keeper = _player(striker=1, goalkeeper=20)
    assert position_score(striker, "ST") > position_score(keeper, "ST")


def test_position_score_missing_position_column_is_zero() -> None:
    assert position_score(_player(), "ZZZ") == 0


def test_slot_fit_returns_complete_result() -> None:
    fit = slot_fit(_player(), _slot(3))
    assert fit.slot == 3
    assert fit.viable in (True, False)
    assert fit.overall >= 0
    assert fit.in_possession is not None
    assert fit.out_of_possession is not None


# --------------------------------------------------------------------- lineup optimizer


def test_optimizer_assigns_distinct_players_to_slots() -> None:
    players = [_player_snapshot(1), _player_snapshot(2), _player_snapshot(3)]
    fit_for = _fit_for(_player())
    result = optimize(players, [_slot_definition(1), _slot_definition(2)], Constraints.defaults(), fit_for)
    assert len(result.assignments) == 2
    assert len({assignment.player.uniqueId for assignment in result.assignments}) == 2


def test_optimizer_honours_locked_assignment() -> None:
    players = [_player_snapshot(1), _player_snapshot(2)]
    constraints = Constraints(lockedAssignments=(LockedAssignment(tacticSlot=1, playerUniqueId=1),))
    fit_for = _fit_for(_player())
    result = optimize(players, [_slot_definition(1), _slot_definition(2)], constraints, fit_for)
    locked = [assignment for assignment in result.assignments if assignment.locked]
    assert locked, "locked assignment must be present"
    assert locked[0].player.uniqueId == 1
    assert locked[0].slot.index == 1


def test_optimizer_excludes_unavailable_players() -> None:
    players = [_player_snapshot(1), _player_snapshot(2)]
    constraints = Constraints(unavailablePlayerUniqueIds=frozenset({1}))
    fit_for = _fit_for(_player())
    result = optimize(players, [_slot_definition(1)], constraints, fit_for)
    assert all(assignment.player.uniqueId != 1 for assignment in result.assignments)


def test_optimizer_reports_unfilled_slot_when_short_of_players() -> None:
    players = [_player_snapshot(1)]
    fit_for = _fit_for(_player())
    result = optimize(players, [_slot_definition(1), _slot_definition(2)], Constraints.defaults(), fit_for)
    assert {slot.index for slot in result.unfilledSlots} == {2}


def test_optimizer_rejects_too_many_slots() -> None:
    fit_for = _fit_for(_player())
    with pytest.raises(ValueError, match="at most"):
        optimize(
            [_player_snapshot(1)],
            [_slot_definition(i) for i in range(1, 22)],
            Constraints.defaults(),
            fit_for,
        )


def test_optimizer_rejects_empty_slots() -> None:
    fit_for = _fit_for(_player())
    with pytest.raises(ValueError, match="no structured tactic"):
        optimize([_player_snapshot(1)], [], Constraints.defaults(), fit_for)


# --------------------------------------------------------------------- recruitment


def test_parse_willingness_matches_java_values() -> None:
    assert parse_willingness("HIGH") == Willingness.HIGH
    assert parse_willingness("medium") == Willingness.MEDIUM
    assert parse_willingness("LOW") == Willingness.LOW
    assert parse_willingness(None) == Willingness.LOW
    with pytest.raises(ValueError, match="must be high, medium or low"):
        parse_willingness("nonsense")


def test_decision_score_prefers_better_candidates() -> None:
    good = decision_score(
        _player(ca=170, asking_price=1_000_000, age=23),
        position_score_value=18,
        benchmark_ca=140,
        price_known=True,
        free_agent=False,
        price_cap=50_000_000,
        wage_ceiling=100_000,
        willingness=Willingness.HIGH,
        role_fit_score=18.0,
    )
    worse = decision_score(
        _player(ca=110, asking_price=40_000_000, age=33),
        position_score_value=12,
        benchmark_ca=140,
        price_known=True,
        free_agent=False,
        price_cap=50_000_000,
        wage_ceiling=100_000,
        willingness=Willingness.LOW,
        role_fit_score=10.0,
    )
    assert good > worse


def test_decision_score_is_deterministic() -> None:
    kwargs: dict[str, Any] = dict(
        position_score_value=16,
        benchmark_ca=140,
        price_known=True,
        free_agent=False,
        price_cap=50_000_000,
        wage_ceiling=100_000,
        willingness=Willingness.MEDIUM,
        role_fit_score=None,
    )
    assert decision_score(_player(), **kwargs) == decision_score(_player(), **kwargs)


def test_excludes_candidate_blocks_not_interested_evidence() -> None:
    assert excludes_candidate({"interest_status": "not_interested"}) is True
    assert excludes_candidate({"interest_status": "interested"}) is False
    assert excludes_candidate(None) is False


def test_validate_recruitment_case_update_rejects_backwards_dates() -> None:
    with pytest.raises(ValueError, match="cannot be before"):
        validate_recruitment_case_update(
            interest_status="interested",
            deal_stage="monitoring",
            source="user",
            observed_game_date="2026-05-10",
            valid_until_game_date="2026-05-01",
        )


def test_validate_recruitment_case_update_defaults_valid_until() -> None:
    interest, stage, source, observed, valid_until = validate_recruitment_case_update(
        interest_status="interested",
        deal_stage="monitoring",
        source="user",
        observed_game_date="2026-05-01",
        valid_until_game_date=None,
    )
    assert (interest, stage, source) == ("interested", "monitoring", "user")
    assert (valid_until - observed).days == 30
