"""FM26 role fit algorithm — port of ``RoleFitService``.

Provides position column resolution, per-role weighted attribute scoring and
profile similarity. Mirrors ``com.github.fmaiassistent.decision.RoleFitService``.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

POSITION_ALIASES: dict[str, str] = {
    "gk": "GK",
    "goalkeeper": "GK",
    "dl": "DL",
    "lb": "DL",
    "dc": "DC",
    "cb": "DC",
    "sw": "DC",
    "dr": "DR",
    "rb": "DR",
    "wbl": "WBL",
    "lwb": "WBL",
    "dmc": "DMC",
    "dm": "DMC",
    "wbr": "WBR",
    "rwb": "WBR",
    "ml": "ML",
    "lm": "ML",
    "mc": "MC",
    "cm": "MC",
    "mr": "MR",
    "rm": "MR",
    "aml": "AML",
    "lw": "AML",
    "amc": "AMC",
    "am": "AMC",
    "amr": "AMR",
    "rw": "AMR",
    "st": "ST",
    "cf": "ST",
}

POSITION_GROUPS: dict[str, str] = {
    "GK": "Goalkeeper",
    "DC": "Centre-Back",
    "DL": "Full-Back / Wing-Back",
    "DR": "Full-Back / Wing-Back",
    "WBL": "Full-Back / Wing-Back",
    "WBR": "Full-Back / Wing-Back",
    "DMC": "Defensive Midfielder",
    "MC": "Central Midfielder",
    "ML": "Wide Midfielder / Winger",
    "MR": "Wide Midfielder / Winger",
    "AML": "Wide Midfielder / Winger",
    "AMR": "Wide Midfielder / Winger",
    "AMC": "Attacking Midfielder",
    "ST": "Striker",
}

POSITION_COLUMN_BY_CODE: dict[str, str] = {
    "GK": "goalkeeper",
    "DL": "defender_left",
    "DC": "defender_central",
    "DR": "defender_right",
    "WBL": "wing_back_left",
    "DMC": "defensive_midfielder",
    "WBR": "wing_back_right",
    "ML": "midfielder_left",
    "MC": "midfielder_central",
    "MR": "midfielder_right",
    "AML": "attacking_midfielder_left",
    "AMC": "attacking_midfielder_central",
    "AMR": "attacking_midfielder_right",
    "ST": "striker",
}

POSITION_ATTRIBUTE_WEIGHTS: dict[str, tuple[str, ...]] = {
    "GK": (
        "handling",
        "aerial_ability",
        "command_of_area",
        "communication",
        "one_on_ones",
        "positioning",
        "reflexes",
        "kicking",
        "throwing",
        "decisions",
    ),
    "DC": (
        "marking",
        "tackling",
        "heading",
        "positioning",
        "anticipation",
        "concentration",
        "decisions",
        "strength",
        "jumping_reach",
        "pace",
    ),
    "DL": (
        "marking",
        "tackling",
        "positioning",
        "crossing",
        "passing",
        "work_rate",
        "stamina",
        "acceleration",
        "pace",
        "decisions",
    ),
    "DR": (
        "marking",
        "tackling",
        "positioning",
        "crossing",
        "passing",
        "work_rate",
        "stamina",
        "acceleration",
        "pace",
        "decisions",
    ),
    "WBL": (
        "marking",
        "tackling",
        "positioning",
        "crossing",
        "passing",
        "work_rate",
        "stamina",
        "acceleration",
        "pace",
        "decisions",
    ),
    "WBR": (
        "marking",
        "tackling",
        "positioning",
        "crossing",
        "passing",
        "work_rate",
        "stamina",
        "acceleration",
        "pace",
        "decisions",
    ),
    "DMC": (
        "passing",
        "first_touch",
        "technique",
        "vision",
        "decisions",
        "positioning",
        "tackling",
        "teamwork",
        "work_rate",
        "stamina",
    ),
    "MC": (
        "passing",
        "first_touch",
        "technique",
        "vision",
        "decisions",
        "positioning",
        "tackling",
        "teamwork",
        "work_rate",
        "stamina",
    ),
    "ML": (
        "dribbling",
        "crossing",
        "first_touch",
        "technique",
        "off_the_ball",
        "acceleration",
        "pace",
        "agility",
        "work_rate",
        "stamina",
    ),
    "MR": (
        "dribbling",
        "crossing",
        "first_touch",
        "technique",
        "off_the_ball",
        "acceleration",
        "pace",
        "agility",
        "work_rate",
        "stamina",
    ),
    "AML": (
        "dribbling",
        "crossing",
        "first_touch",
        "technique",
        "off_the_ball",
        "acceleration",
        "pace",
        "agility",
        "work_rate",
        "stamina",
    ),
    "AMR": (
        "dribbling",
        "crossing",
        "first_touch",
        "technique",
        "off_the_ball",
        "acceleration",
        "pace",
        "agility",
        "work_rate",
        "stamina",
    ),
    "AMC": (
        "passing",
        "vision",
        "first_touch",
        "technique",
        "dribbling",
        "off_the_ball",
        "decisions",
        "anticipation",
        "agility",
        "composure",
    ),
    "ST": (
        "finishing",
        "off_the_ball",
        "anticipation",
        "composure",
        "first_touch",
        "technique",
        "acceleration",
        "pace",
        "strength",
        "heading",
    ),
}

ATTRIBUTE_KEY_ALIASES: dict[str, str] = {
    "aerial_reach": "aerial_ability",
    "jumping": "jumping_reach",
    "team_work": "teamwork",
    "free_kick_taking": "free_kicks",
    "penalty_taking": "penalties",
}


def normalize(value: str | None) -> str:
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFD", value)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.lower().strip()


def attribute_key(name: str) -> str:
    normalized = normalize(name)
    cleaned = "".join(ch if ch.isalnum() else "_" for ch in normalized)
    cleaned = "_".join(part for part in cleaned.split("_") if part)
    return ATTRIBUTE_KEY_ALIASES.get(cleaned, cleaned)


def position_column(raw: str | None) -> str | None:
    """Resolve a position alias to its FM26 short code (GK/DL/...)."""
    if not raw:
        return None
    cleaned = "".join(ch for ch in normalize(raw) if ch.isalnum())
    if cleaned.startswith(("dml", "dmr")) or cleaned == "dm":
        cleaned = "dmc"
    if cleaned.startswith(("mcl", "mcr")):
        cleaned = "mc"
    if cleaned.startswith(("dcl", "dcr")):
        cleaned = "dc"
    if cleaned.startswith(("amcl", "amcr")):
        cleaned = "amc"
    if cleaned.startswith(("stl", "str")):
        cleaned = "st"
    return POSITION_ALIASES.get(cleaned)


def normalized_position(raw: str | None) -> str | None:
    """Resolve an alias to the canonical short code (GK/DL/.../ST)."""
    if not raw:
        return None
    code = position_column(raw)
    return code.upper() if code else None


def position_group(position: str | None) -> str | None:
    code = position_column(position)
    return POSITION_GROUPS.get(code) if code else None


def _number(mapping: Mapping[str, Any], *keys: str) -> int:
    for key in keys:
        if key not in mapping:
            continue
        value = mapping[key]
        if isinstance(value, (int, float)):
            return int(value)
    return 0


def position_score(player: Mapping[str, Any], raw_position: str | None) -> int:
    column = POSITION_COLUMN_BY_CODE.get(position_column(raw_position) or "")
    if column is None:
        return 0
    return _number(player, column, column.upper())


def _attribute(player: Mapping[str, Any], name: str) -> int:
    key = attribute_key(name)
    return _number(player, key, key.upper())


def _round1(value: float) -> float:
    return round(value, 1)


@dataclass(frozen=True)
class Fit:
    score: float
    strengths: tuple[str, ...]
    gaps: tuple[str, ...]
    available: bool

    @classmethod
    def unavailable(cls) -> Fit:
        return cls(0.0, (), (), False)

    def to_map(self) -> dict[str, Any]:
        if not self.available:
            return {"available": False}
        return {
            "available": True,
            "score": self.score,
            "strengths": list(self.strengths),
            "gaps": list(self.gaps),
        }


@dataclass(frozen=True)
class PhaseFit:
    phase: str
    position: str | None
    role: str | None
    position_score: int
    role_fit: Fit
    present: bool

    @classmethod
    def missing(cls, phase: str) -> PhaseFit:
        return cls(phase, None, None, 0, Fit.unavailable(), False)

    def to_map(self) -> dict[str, Any]:
        return {
            "phase": self.phase,
            "position": self.position,
            "role": self.role,
            "position_score": self.position_score,
            "role_fit": self.role_fit.to_map(),
        }


@dataclass(frozen=True)
class SlotFit:
    slot: int
    position_fit: float
    role_fit: float | None
    overall: float
    viable: bool
    in_possession: PhaseFit
    out_of_possession: PhaseFit

    def to_map(self) -> dict[str, Any]:
        return {
            "slot": self.slot,
            "position_fit": self.position_fit,
            "role_fit": self.role_fit,
            "overall": self.overall,
            "viable": self.viable,
            "in_possession": self.in_possession.to_map(),
            "out_of_possession": self.out_of_possession.to_map(),
        }


@dataclass(frozen=True)
class RoleKey:
    position_group: str
    phase: str
    role_name: str

    def key(self) -> tuple[str, str, str]:
        return (normalize(self.position_group), normalize(self.phase), normalize(self.role_name))


@dataclass(frozen=True)
class RoleAttributeRow:
    position_group: str
    role_name: str
    phase: str
    priority: str  # "primary" or "secondary"
    attribute_name: str


def build_role_weights(rows: Iterable[RoleAttributeRow]) -> dict[RoleKey, dict[str, int]]:
    """Build a weight table from ``fm_role`` rows."""
    table: dict[RoleKey, dict[str, int]] = {}
    for row in rows:
        key = RoleKey(row.position_group, row.phase, row.role_name)
        weights = table.setdefault(key, {})
        weight = 2 if row.priority == "primary" else 1
        weights[attribute_key(row.attribute_name)] = max(weights.get(attribute_key(row.attribute_name), 0), weight)
    return {key: dict(weights) for key, weights in table.items()}


def role_fit(
    player: Mapping[str, Any],
    role_name: str | None,
    phase: str | None,
    position: str | None,
    *,
    role_weights: Mapping[RoleKey, Mapping[str, int]] | None = None,
    role_attributes: Iterable[RoleAttributeRow] | None = None,
) -> Fit:
    if not role_name or normalize(role_name) == "no role" or role_name.startswith("Unknown role"):
        return Fit.unavailable()
    group = position_group(position)
    weights: dict[str, int] = {}
    if role_weights is not None:
        key = RoleKey(group or "", phase or "", role_name)
        exact = role_weights.get(key)
        if exact:
            weights.update(exact)
    if not weights and role_attributes is not None:
        for row in role_attributes:
            if group and normalize(row.position_group) != normalize(group):
                continue
            if phase and normalize(row.phase) != normalize(phase):
                continue
            if normalize(role_name) not in normalize(row.role_name):
                continue
            weight = 2 if row.priority == "primary" else 1
            attribute = attribute_key(row.attribute_name)
            weights[attribute] = max(weights.get(attribute, 0), weight)
    if not weights:
        return Fit.unavailable()
    scores = [(key, _attribute(player, key), weight) for key, weight in weights.items()]
    total_weight = sum(weight for _, _, weight in scores)
    if total_weight == 0:
        return Fit.unavailable()
    total = sum(value * weight for _, value, weight in scores)
    score = _round1(total / total_weight)
    strengths = sorted(scores, key=lambda item: (-item[1], item[0]))[:3]
    gaps = sorted(scores, key=lambda item: (item[1], item[0]))[:3]
    return Fit(
        score=score,
        strengths=tuple(f"{key}:{value}" for key, value, _ in strengths),
        gaps=tuple(f"{key}:{value}" for key, value, _ in gaps),
        available=True,
    )


def phase_fit(
    player: Mapping[str, Any],
    phase_role: Mapping[str, Any] | None,
    phase: str,
    *,
    role_weights: Mapping[RoleKey, Mapping[str, int]] | None = None,
    role_attributes: Iterable[RoleAttributeRow] | None = None,
) -> PhaseFit:
    if phase_role is None:
        return PhaseFit.missing(phase)
    position = phase_role.get("position")
    role = phase_role.get("role")
    fit = role_fit(
        player,
        role,
        phase,
        position,
        role_weights=role_weights,
        role_attributes=role_attributes,
    )
    return PhaseFit(
        phase=phase,
        position=position,
        role=role,
        position_score=position_score(player, position),
        role_fit=fit,
        present=True,
    )


def slot_fit(
    player: Mapping[str, Any],
    slot: Mapping[str, Any],
    *,
    role_weights: Mapping[RoleKey, Mapping[str, int]] | None = None,
    role_attributes: Iterable[RoleAttributeRow] | None = None,
) -> SlotFit:
    in_phase = phase_fit(
        player, slot.get("in_possession"), "In Possession", role_weights=role_weights, role_attributes=role_attributes
    )
    out_phase = phase_fit(
        player,
        slot.get("out_of_possession"),
        "Out of Possession",
        role_weights=role_weights,
        role_attributes=role_attributes,
    )
    phases = [phase for phase in (in_phase, out_phase) if phase.present]
    position_avg = sum(p.position_score for p in phases) / len(phases) if phases else 0
    role_phases = [p for p in phases if p.role_fit.available]
    role_avg = _round1(sum(p.role_fit.score for p in role_phases) / len(role_phases)) if role_phases else None
    ca = _number(player, "ca", "CA")
    overall = _round1(
        position_avg / 20.0 * 35.0
        + (role_avg if role_avg is not None else position_avg) / 20.0 * 45.0
        + min(1.0, ca / 200.0) * 20.0
    )
    viable = bool(phases) and all(p.position_score >= 15 for p in phases)
    return SlotFit(
        slot=int(slot["slot"]),
        position_fit=_round1(position_avg),
        role_fit=role_avg,
        overall=overall,
        viable=viable,
        in_possession=in_phase,
        out_of_possession=out_phase,
    )


def position_attribute_weights(position: str | None) -> dict[str, int]:
    code = position_column(position)
    if code is None:
        return {}
    attributes = POSITION_ATTRIBUTE_WEIGHTS.get(code, ())
    return {attribute: 1 for attribute in attributes}


def _weighted_similarity(
    reference: Mapping[str, Any],
    candidate: Mapping[str, Any],
    weights: Mapping[str, int],
) -> float:
    total_weight = sum(weights.values())
    if total_weight == 0:
        return 0.0
    difference = sum(
        abs(_attribute(reference, key) - _attribute(candidate, key)) * weight for key, weight in weights.items()
    )
    return _round1(max(0.0, 100 * (1 - difference / (total_weight * 19.0))))


def profile_similarity(
    reference: Mapping[str, Any],
    candidate: Mapping[str, Any],
    slot: Mapping[str, Any] | None = None,
    position: str | None = None,
) -> float:
    if slot is not None:
        weights: dict[str, int] = {}
        for phase_role_key in ("in_possession", "out_of_possession"):
            phase_role = slot.get(phase_role_key)
            if not phase_role:
                continue
            group = position_group(phase_role.get("position"))
            weights_added = False
            if isinstance(group, str):
                role_weights_for_phase = phase_role.get("weights")
                if isinstance(role_weights_for_phase, Mapping):
                    weights_added = True
                    for attribute, weight in role_weights_for_phase.items():
                        weights[str(attribute)] = max(weights.get(str(attribute), 0), int(weight))
            if not weights_added:
                weights.update(position_attribute_weights(phase_role.get("position")))
        if not weights:
            weights = position_attribute_weights(slot.get("position") if slot else None)
    else:
        weights = position_attribute_weights(position)
    return _weighted_similarity(reference, candidate, weights)


__all__ = [
    "Fit",
    "PhaseFit",
    "RoleAttributeRow",
    "RoleKey",
    "SlotFit",
    "attribute_key",
    "build_role_weights",
    "normalize",
    "normalized_position",
    "phase_fit",
    "position_attribute_weights",
    "position_column",
    "position_group",
    "position_score",
    "profile_similarity",
    "role_fit",
    "slot_fit",
]
