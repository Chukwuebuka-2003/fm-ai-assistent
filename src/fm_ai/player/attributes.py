from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FieldDef:
    """One FM attribute slot — its byte offset relative to a player record."""

    offset: int
    name: str


# Offsets relative to the player record. Mirrors Java constants.
HISTORY_COPY_SOURCE_REL = -0x13A
SOURCE_OBJECT_BASE_OFFSET = 0x28
HOME_REPUTATION_REL = -0x2A
CURRENT_REPUTATION_REL = -0x28
WORLD_REPUTATION_REL = -0x26
CURRENT_ABILITY_REL = -0x24
POTENTIAL_ABILITY_REL = -0x22
DISPLAY_VALUE_REL = -0x54

POSITION_FIELDS: tuple[FieldDef, ...] = (
    FieldDef(0x2A, "Goalkeeper"),
    FieldDef(0x2C, "DefenderLeft"),
    FieldDef(0x2D, "DefenderCentral"),
    FieldDef(0x2E, "DefenderRight"),
    FieldDef(0x37, "WingBackLeft"),
    FieldDef(0x2F, "DefensiveMidfielder"),
    FieldDef(0x38, "WingBackRight"),
    FieldDef(0x30, "MidfielderLeft"),
    FieldDef(0x31, "MidfielderCentral"),
    FieldDef(0x32, "MidfielderRight"),
    FieldDef(0x33, "AttackingMidfielderLeft"),
    FieldDef(0x34, "AttackingMidfielderCentral"),
    FieldDef(0x35, "AttackingMidfielderRight"),
    FieldDef(0x36, "Striker"),
)

VISIBLE_FIELDS: tuple[FieldDef, ...] = (
    FieldDef(0x39, "Crossing"),
    FieldDef(0x3A, "Dribbling"),
    FieldDef(0x3B, "Finishing"),
    FieldDef(0x3C, "Heading"),
    FieldDef(0x3D, "LongShots"),
    FieldDef(0x3E, "Marking"),
    FieldDef(0x3F, "OffTheBall"),
    FieldDef(0x40, "Passing"),
    FieldDef(0x41, "Penalties"),
    FieldDef(0x42, "Tackling"),
    FieldDef(0x43, "Vision"),
    FieldDef(0x44, "Handling"),
    FieldDef(0x45, "AerialAbility"),
    FieldDef(0x46, "CommandOfArea"),
    FieldDef(0x47, "Communication"),
    FieldDef(0x48, "Kicking"),
    FieldDef(0x49, "Throwing"),
    FieldDef(0x4A, "Anticipation"),
    FieldDef(0x4B, "Decisions"),
    FieldDef(0x4C, "OneOnOnes"),
    FieldDef(0x4D, "Positioning"),
    FieldDef(0x4E, "Reflexes"),
    FieldDef(0x4F, "FirstTouch"),
    FieldDef(0x50, "Technique"),
    FieldDef(0x51, "LeftFoot"),
    FieldDef(0x52, "RightFoot"),
    FieldDef(0x53, "Flair"),
    FieldDef(0x54, "Corners"),
    FieldDef(0x55, "Teamwork"),
    FieldDef(0x56, "WorkRate"),
    FieldDef(0x57, "LongThrows"),
    FieldDef(0x58, "Eccentricity"),
    FieldDef(0x59, "RushingOut"),
    FieldDef(0x5A, "TendencyToPunch"),
    FieldDef(0x5B, "Acceleration"),
    FieldDef(0x5C, "FreeKicks"),
    FieldDef(0x5D, "Strength"),
    FieldDef(0x5E, "Stamina"),
    FieldDef(0x5F, "Pace"),
    FieldDef(0x60, "JumpingReach"),
    FieldDef(0x61, "Leadership"),
    FieldDef(0x62, "Dirtiness"),
    FieldDef(0x63, "Balance"),
    FieldDef(0x64, "Bravery"),
    FieldDef(0x65, "Consistency"),
    FieldDef(0x66, "Aggression"),
    FieldDef(0x67, "Agility"),
    FieldDef(0x68, "ImportantMatches"),
    FieldDef(0x69, "InjuryProneness"),
    FieldDef(0x6A, "Versatility"),
    FieldDef(0x6B, "NaturalFitness"),
    FieldDef(0x6C, "Determination"),
    FieldDef(0x6D, "Composure"),
    FieldDef(0x6E, "Concentration"),
)

HIDDEN_DIRECT_FIELDS: tuple[FieldDef, ...] = (
    FieldDef(0x70, "Adaptability"),
    FieldDef(0x71, "Ambition"),
    FieldDef(0x72, "Loyalty"),
    FieldDef(0x73, "Pressure"),
    FieldDef(0x74, "Professionalism"),
    FieldDef(0x75, "Sportsmanship"),
    FieldDef(0x76, "Temperament"),
    FieldDef(0x77, "Controversy"),
)


def direct20(raw: int) -> int:
    """Clamp an FM 1-20 attribute value to the supported range."""
    return max(1, min(20, raw))


def norm20(raw: int) -> int:
    """Normalize a 0-100 FM attribute to a 1-20 value (clamped, rounded)."""
    if raw <= 0:
        return 1
    return max(1, min(20, round(raw * 20 / 100)))


def round_observed_asking_price(raw: int) -> int:
    """Round an observed asking price to FM's standard buckets."""
    if raw <= 0:
        return 0
    if raw < 100_000:
        return _ceil_to(raw, 1_000)
    if raw < 500_000:
        return _ceil_to(raw, 5_000)
    return round(raw / 25_000) * 25_000


def _ceil_to(raw: int, unit: int) -> int:
    return ((raw + unit - 1) // unit) * unit


# Alias so callers can keep using the Java-style namespace.
AttributeDefinitions = type(
    "AttributeDefinitions",
    (),
    {
        "HISTORY_COPY_SOURCE_REL": HISTORY_COPY_SOURCE_REL,
        "SOURCE_OBJECT_BASE_OFFSET": SOURCE_OBJECT_BASE_OFFSET,
        "HOME_REPUTATION_REL": HOME_REPUTATION_REL,
        "CURRENT_REPUTATION_REL": CURRENT_REPUTATION_REL,
        "WORLD_REPUTATION_REL": WORLD_REPUTATION_REL,
        "CURRENT_ABILITY_REL": CURRENT_ABILITY_REL,
        "POTENTIAL_ABILITY_REL": POTENTIAL_ABILITY_REL,
        "DISPLAY_VALUE_REL": DISPLAY_VALUE_REL,
        "POSITION_FIELDS": POSITION_FIELDS,
        "VISIBLE_FIELDS": VISIBLE_FIELDS,
        "HIDDEN_DIRECT_FIELDS": HIDDEN_DIRECT_FIELDS,
        "direct20": staticmethod(direct20),
        "norm20": staticmethod(norm20),
        "roundObservedAskingPrice": staticmethod(round_observed_asking_price),
    },
)
