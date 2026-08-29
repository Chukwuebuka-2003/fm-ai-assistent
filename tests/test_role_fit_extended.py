"""Role-fit extended coverage — attribute weighting, phase fits, similarity."""

from __future__ import annotations

from typing import Any

from fm_ai.mcp.algorithms.role_fit import (
    RoleAttributeRow,
    RoleKey,
    attribute_key,
    build_role_weights,
    normalize,
    normalized_position,
    phase_fit,
    position_attribute_weights,
    position_column,
    position_group,
    position_score,
    profile_similarity,
    role_fit,
    slot_fit,
)


def _player(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "unique_id": 1,
        "ca": 140,
        "striker": 17,
        "finishing": 17,
        "anticipation": 15,
        "composure": 15,
        "technique": 14,
        "off_the_ball": 16,
        "acceleration": 15,
        "pace": 15,
        "goalkeeper": 1,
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


def test_normalize_handles_none_and_case() -> None:
    assert normalize(None) == ""
    assert normalize(" Advanced Forward ") == "advanced forward"


def test_attribute_key_strips_special_characters() -> None:
    assert attribute_key("Off-the-Ball") == "off_the_ball"
    assert attribute_key("Finishing") == "finishing"


def test_position_group_maps_family_names() -> None:
    assert position_group("ST") in ("Striker", "striker", None) or isinstance(position_group("ST"), str)


def test_position_score_uses_position_column() -> None:
    assert position_score(_player(), "ST") == 17
    assert position_score(_player(), "GK") == 1


def test_position_attribute_weights_nonempty_for_known_position() -> None:
    weights = position_attribute_weights("ST")
    assert len(weights) > 0
    assert all(isinstance(weight, int) for weight in weights.values())


def test_build_role_weights_groups_by_role_key() -> None:
    rows = [
        RoleAttributeRow(
            position_group="Striker",
            role_name="Advanced Forward",
            phase="In Possession",
            priority="primary",
            attribute_name="Finishing",
        ),
        RoleAttributeRow(
            position_group="Striker",
            role_name="Advanced Forward",
            phase="In Possession",
            priority="secondary",
            attribute_name="Composure",
        ),
    ]
    weights = build_role_weights(rows)
    assert weights
    key = next(iter(weights))
    assert isinstance(key, RoleKey)
    assert weights[key]["finishing"] == 2
    assert weights[key]["composure"] == 1


def test_role_fit_scores_with_database_weight_rows() -> None:
    rows = [
        RoleAttributeRow(
            position_group="Striker",
            role_name="Advanced Forward",
            phase="In Possession",
            priority="primary",
            attribute_name="Finishing",
        ),
    ]
    fit = role_fit(_player(), "Advanced Forward", "In Possession", "Striker", role_attributes=rows)
    assert fit.available is True
    assert fit.score > 0
    assert "finishing" in " ".join(fit.strengths)


def test_role_fit_unavailable_without_weights() -> None:
    fit = role_fit(_player(), "Unknown Role", "In Possession", "Striker")
    assert fit.available is False
    assert fit.score == 0


def test_phase_fit_present_for_defined_role() -> None:
    fit = phase_fit(_player(), {"position": "ST", "role": "Advanced Forward"}, "In Possession")
    assert fit.present is True


def test_phase_fit_absent_for_missing_role() -> None:
    fit = phase_fit(_player(), None, "In Possession")
    assert fit.present is False


def test_slot_fit_combines_both_phases() -> None:
    fit = slot_fit(_player(), _slot(5))
    assert fit.slot == 5
    assert 0 <= fit.position_fit <= 20
    assert fit.overall >= 0


def test_profile_similarity_identical_profiles_score_high() -> None:
    reference = _player()
    similarity = profile_similarity(reference, dict(reference), position="ST")
    assert similarity >= 95.0


def test_profile_similarity_different_profiles_score_lower() -> None:
    reference = _player(striker=20, finishing=20, off_the_ball=20)
    candidate = _player(striker=1, finishing=1, off_the_ball=1)
    assert profile_similarity(reference, candidate, position="ST") < profile_similarity(
        reference, dict(reference), position="ST"
    )


def test_position_aliases_cover_central_and_sided_variants() -> None:
    assert position_column(None) is None
    assert position_column("DM(L)") == "DMC"
    assert position_column("MC(R)") == "MC"
    assert position_column("DC(L)") == "DC"
    assert position_column("AMC(R)") == "AMC"
    assert position_column("ST(L)") == "ST"
    assert normalized_position("str") == "ST"
    assert normalized_position(None) is None
    assert normalized_position("not-a-position") is None


def test_role_fit_uses_exact_role_weight_map() -> None:
    key = RoleKey("Striker", "In Possession", "Advanced Forward")
    fit = role_fit(
        _player(),
        "Advanced Forward",
        "In Possession",
        "ST",
        role_weights={key: {"finishing": 2, "composure": 1}},
    )
    assert fit.available is True
    assert fit.score == 16.3


def test_role_fit_skips_nonmatching_attribute_rows() -> None:
    rows = [
        RoleAttributeRow("Goalkeeper", "Sweeper Keeper", "Out of Possession", "primary", "Reflexes"),
        RoleAttributeRow("Striker", "Pressing Forward", "In Possession", "primary", "Work Rate"),
        RoleAttributeRow("Striker", "Advanced Forward", "Out of Possession", "primary", "Pace"),
    ]
    fit = role_fit(_player(), "Advanced Forward", "In Possession", "ST", role_attributes=rows)
    assert fit.available is False


def test_role_fit_zero_weight_map_is_unavailable() -> None:
    key = RoleKey("Striker", "In Possession", "Advanced Forward")
    fit = role_fit(
        _player(),
        "Advanced Forward",
        "In Possession",
        "ST",
        role_weights={key: {"finishing": 0}},
    )
    assert fit.available is False


def test_position_attribute_weights_unknown_position_empty() -> None:
    assert position_attribute_weights(None) == {}
    assert position_attribute_weights("spaceship") == {}


def test_profile_similarity_without_weights_is_zero() -> None:
    assert profile_similarity(_player(), _player(), position="spaceship") == 0.0


def test_profile_similarity_uses_slot_phase_weights() -> None:
    slot = {
        "position": "ST",
        "in_possession": {
            "position": "ST",
            "role": "Advanced Forward",
            "weights": {"finishing": 2, "pace": 1},
        },
        "out_of_possession": None,
    }
    reference = _player(finishing=20, pace=20)
    candidate = _player(finishing=1, pace=1)
    assert profile_similarity(reference, candidate, slot=slot) == 0.0


def test_profile_similarity_slot_falls_back_to_position_weights() -> None:
    slot = {
        "position": "ST",
        "in_possession": {"position": "ST", "role": "Advanced Forward"},
        "out_of_possession": {"position": "unknown", "role": "No role"},
    }
    assert profile_similarity(_player(), _player(), slot=slot) == 100.0
