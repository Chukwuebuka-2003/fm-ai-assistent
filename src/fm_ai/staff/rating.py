from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol

from fm_ai.staff.attributes import BY_KEY


@dataclass(frozen=True, slots=True)
class RoleAttribute:
    """One weighted attribute inside a role rating."""

    key: str
    label: str
    value: int
    quality: str
    weight: int

    def to_api_map(self) -> dict[str, object]:
        return {
            "key": self.key,
            "label": self.label,
            "value": self.value,
            "quality": self.quality,
            "weight": self.weight,
        }


@dataclass(frozen=True, slots=True)
class RoleDefinition:
    """Static definition of a single FM26 staff coaching role."""

    key: str
    label: str
    group: str
    specialism: str
    weights: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class RoleRating:
    """A computed rating for one role assignment."""

    key: str
    label: str
    group: str
    specialism: str
    score20: float
    stars: float
    quality: str
    attributes: list[RoleAttribute]

    def to_api_map(self) -> dict[str, object]:
        return {
            "role": self.key,
            "label": self.label,
            "score_20": self.score20,
            "stars": self.stars,
            "quality": self.quality,
            "attributes": [attr.to_api_map() for attr in self.attributes],
        }


class StaffSnapshot(Protocol):
    """Minimal contract for the rating calculator.

    The real ``StaffEntity`` is JPA-bound in Java; the Python port operates
    on plain attribute bags so the calculator stays free of ORM concerns.
    """

    def value(self, key: str) -> int | None: ...


# ----------------------------------------------------------------- constants

_COMMON: dict[str, int] = {
    "authority": 2,
    "determination": 2,
    "motivating": 2,
}


def _weights(*pairs: tuple[str, int]) -> dict[str, int]:
    return dict(pairs)


def _role(key: str, group: str, specialism: str, specialist: Mapping[str, int]) -> RoleDefinition:
    weights = dict(specialist)
    weights.update(_COMMON)
    label = group if group == specialism else f"{group} - {specialism}"
    return RoleDefinition(key, label, group, specialism, weights)


ROLES: tuple[RoleDefinition, ...] = (
    _role("goalkeeping", "Goalkeeping", "Goalkeeping", _weights(("goalkeeping", 9))),
    _role(
        "defending_tactical",
        "Defending",
        "Tactical",
        _weights(("defending", 6), ("tactical", 3)),
    ),
    _role(
        "defending_technical",
        "Defending",
        "Technical",
        _weights(("defending", 6), ("technical", 3)),
    ),
    _role(
        "attacking_tactical",
        "Attacking",
        "Tactical",
        _weights(("attacking", 6), ("tactical", 3)),
    ),
    _role(
        "attacking_technical",
        "Attacking",
        "Technical",
        _weights(("attacking", 6), ("technical", 3)),
    ),
    _role(
        "possession_tactical",
        "Possession",
        "Tactical",
        _weights(("possession", 6), ("tactical", 3)),
    ),
    _role("possession_technical", "Possession", "Technical", _weights(("technical", 9))),
    _role("fitness", "Fitness", "Fitness", _weights(("fitness", 9))),
    _role(
        "set_pieces",
        "Set Pieces",
        "Set Pieces",
        _weights(("set_pieces", 6), ("tactical_knowledge", 3)),
    ),
)

BY_ROLE: dict[str, RoleDefinition] = {role.key: role for role in ROLES}


def normalize_role_key(role_key: str | None) -> str:
    if role_key is None:
        return ""
    return role_key.strip().lower().replace(" ", "_").replace("-", "_")


def quality(score: float) -> str:
    if score >= 20:
        return "Elite"
    if score >= 18:
        return "Outstanding"
    if score >= 15:
        return "Very Good"
    if score >= 12:
        return "Good"
    if score >= 10:
        return "Average"
    if score >= 7:
        return "Competent"
    if score >= 4:
        return "Reasonable"
    return "Unsuited"


def ratings(staff: StaffSnapshot) -> list[RoleRating]:
    return [rating for role in ROLES for rating in [_calculate(staff, role)] if rating is not None]


def rating_for(staff: StaffSnapshot, role_key: str) -> RoleRating | None:
    role = BY_ROLE.get(normalize_role_key(role_key))
    if role is None:
        return None
    return _calculate(staff, role)


def best_rating(staff: StaffSnapshot) -> RoleRating | None:
    candidates = ratings(staff)
    if not candidates:
        return None
    return max(candidates, key=lambda rating: (rating.score20, rating.key))


def _calculate(staff: StaffSnapshot, role: RoleDefinition) -> RoleRating | None:
    weighted_total = 0
    attributes: list[RoleAttribute] = []
    for attr_key, weight in role.weights.items():
        raw_value = staff.value(attr_key)
        if raw_value is None:
            return None
        label = BY_KEY[attr_key].label
        attributes.append(RoleAttribute(attr_key, label, raw_value, quality(raw_value), weight))
        weighted_total += raw_value * weight
    raw_score = weighted_total / 15.0
    score20 = round(raw_score * 10) / 10
    raw_stars = weighted_total / 60.0
    stars = min(5.0, max(0.5, math.floor(raw_stars * 2 + 1 + 1e-9) / 2))
    return RoleRating(
        key=role.key,
        label=role.label,
        group=role.group,
        specialism=role.specialism,
        score20=score20,
        stars=stars,
        quality=quality(raw_score),
        attributes=list(attributes),
    )


# Mirror the Java class name for callers that expect it.
StaffRoleRatingCalculator = type(
    "StaffRoleRatingCalculator",
    (),
    {
        "ROLES": ROLES,
        "BY_KEY": BY_ROLE,
        "ratings": staticmethod(ratings),
        "rating": staticmethod(rating_for),
        "bestRating": staticmethod(best_rating),
        "normalizeRoleKey": staticmethod(normalize_role_key),
        "quality": staticmethod(quality),
        "RoleAttribute": RoleAttribute,
        "RoleDefinition": RoleDefinition,
        "RoleRating": RoleRating,
    },
)


@dataclass(slots=True)
class DictStaffSnapshot:
    """Convenience adapter — wrap a plain dict and use it as a snapshot."""

    values: dict[str, int] = field(default_factory=dict)

    def value(self, key: str) -> int | None:
        return self.values.get(key)
