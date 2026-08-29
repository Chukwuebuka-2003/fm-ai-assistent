"""FM26 staff role rating algorithm — port of ``StaffRoleRatingCalculator``.

Java source: ``com.github.fmaiassistent.staff.StaffRoleRatingCalculator``.

Each role is defined by a weighted map of attribute keys. The score for a
staff member is the weighted total divided by 15 (the maximum when every
weight is multiplied by 20), rounded to one decimal. Star rating is
``weighted_total / 60`` floored to the nearest half-star, clamped to
``[0.5, 5.0]``.

The Java source mutates ``weightedTotal`` only when each required attribute
is numeric — when any weight's attribute is missing, the role is
*unavailable* and no ``RoleRating`` is produced. We mirror that contract:
roles whose attributes cannot be resolved yield ``None`` instead of a 0
rating.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

COMMON: dict[str, int] = {
    "authority": 2,
    "determination": 2,
    "motivating": 2,
}


@dataclass(frozen=True)
class RoleDefinition:
    key: str
    label: str
    group: str
    specialism: str
    weights: Mapping[str, int]


def _role(key: str, group: str, specialism: str, specialist: Mapping[str, int]) -> RoleDefinition:
    weights = {**specialist, **COMMON}
    label = group if group == specialism else f"{group} - {specialism}"
    return RoleDefinition(key=key, label=label, group=group, specialism=specialism, weights=weights)


ROLES: tuple[RoleDefinition, ...] = (
    _role("goalkeeping", "Goalkeeping", "Goalkeeping", {"goalkeeping": 9}),
    _role("defending_tactical", "Defending", "Tactical", {"defending": 6, "tactical": 3}),
    _role("defending_technical", "Defending", "Technical", {"defending": 6, "technical": 3}),
    _role("attacking_tactical", "Attacking", "Tactical", {"attacking": 6, "tactical": 3}),
    _role("attacking_technical", "Attacking", "Technical", {"attacking": 6, "technical": 3}),
    _role("possession_tactical", "Possession", "Tactical", {"possession": 6, "tactical": 3}),
    _role("possession_technical", "Possession", "Technical", {"technical": 9}),
    _role("fitness", "Fitness", "Fitness", {"fitness": 9}),
    _role("set_pieces", "Set Pieces", "Set Pieces", {"set_pieces": 6, "tactical_knowledge": 3}),
)

BY_KEY: dict[str, RoleDefinition] = {role.key: role for role in ROLES}

QUALITY_SCALE: tuple[tuple[float, str], ...] = (
    (20.0, "Elite"),
    (18.0, "Outstanding"),
    (15.0, "Very Good"),
    (12.0, "Good"),
    (10.0, "Average"),
    (7.0, "Competent"),
    (4.0, "Reasonable"),
    (0.0, "Unsuited"),
)

ATTRIBUTE_LABELS: dict[str, str] = {
    "authority": "Authority",
    "attacking": "Attacking",
    "defending": "Defending",
    "fitness": "Fitness",
    "goalkeeping": "Goalkeeping",
    "possession": "Possession",
    "technical": "Technical",
    "tactical": "Tactical",
    "set_pieces": "Set Pieces",
    "determination": "Determination",
    "people_management": "People Management",
    "motivating": "Motivating",
    "judging_player_ability": "Judging Player Ability",
    "judging_player_potential": "Judging Player Potential",
    "judging_staff_ability": "Judging Staff Ability",
    "negotiating": "Negotiating",
    "tactical_knowledge": "Tactical Knowledge",
    "physiotherapy": "Physiotherapy",
    "sports_science": "Sports Science",
    "data_analysis": "Data Analysis",
    "working_with_youngsters": "Working With Youngsters",
}


def normalize_role_key(raw: str | None) -> str:
    if not raw:
        return ""
    return raw.strip().lower().replace(" ", "_").replace("-", "_")


def quality(score: float) -> str:
    for threshold, label in QUALITY_SCALE:
        if score >= threshold:
            return label
    return "Unsuited"


@dataclass(frozen=True)
class RoleAttribute:
    key: str
    label: str
    value: int
    quality: str
    weight: int

    def to_map(self) -> dict[str, object]:
        return {
            "key": self.key,
            "label": self.label,
            "value": self.value,
            "quality": self.quality,
            "weight": self.weight,
        }


@dataclass(frozen=True)
class RoleRating:
    role: str
    label: str
    group: str
    specialism: str
    score_20: float
    stars: float
    quality: str
    attributes: tuple[RoleAttribute, ...] = field(default_factory=tuple)

    def to_map(self) -> dict[str, object]:
        return {
            "role": self.role,
            "label": self.label,
            "score_20": self.score_20,
            "stars": self.stars,
            "quality": self.quality,
            "attributes": [attribute.to_map() for attribute in self.attributes],
        }


def _round1(value: float) -> float:
    return round(value, 1)


def _stars_java(weighted_total: int) -> float:
    """Mirror ``Math.floor(rawStars * 2.0 + 1.0 + 1e-9) / 2.0``.

    Java's ``Math.floor`` returns a double. We use ``math.floor`` on the
    float and divide by 2 to match exactly.
    """
    import math

    raw_stars = weighted_total / 60.0
    return min(5.0, max(0.5, math.floor(raw_stars * 2.0 + 1.0 + 1e-9) / 2.0))


def calculate(staff: Mapping[str, object], role: RoleDefinition) -> RoleRating | None:
    weighted_total = 0
    attributes: list[RoleAttribute] = []
    for attribute, weight in role.weights.items():
        raw = staff.get(attribute)
        if not isinstance(raw, (int, float)):
            return None
        value = int(raw)
        attributes.append(
            RoleAttribute(
                key=attribute,
                label=ATTRIBUTE_LABELS.get(attribute, attribute.replace("_", " ").title()),
                value=value,
                quality=quality(value),
                weight=weight,
            )
        )
        weighted_total += value * weight
    raw_score_20 = weighted_total / 15.0
    return RoleRating(
        role=role.key,
        label=role.label,
        group=role.group,
        specialism=role.specialism,
        score_20=_round1(raw_score_20),
        stars=_stars_java(weighted_total),
        quality=quality(raw_score_20),
        attributes=tuple(attributes),
    )


def ratings(staff: Mapping[str, object]) -> list[RoleRating]:
    return [rating for role in ROLES if (rating := calculate(staff, role)) is not None]


def rating(staff: Mapping[str, object], role_key: str) -> RoleRating | None:
    role = BY_KEY.get(normalize_role_key(role_key))
    if role is None:
        return None
    return calculate(staff, role)


def best_rating(staff: Mapping[str, object]) -> RoleRating | None:
    available = ratings(staff)
    if not available:
        return None
    return max(available, key=lambda item: (item.score_20, item.role))


__all__ = [
    "BY_KEY",
    "COMMON",
    "QUALITY_SCALE",
    "ROLES",
    "ATTRIBUTE_LABELS",
    "RoleAttribute",
    "RoleDefinition",
    "RoleRating",
    "best_rating",
    "calculate",
    "normalize_role_key",
    "quality",
    "rating",
    "ratings",
]
