from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum


class Storage(Enum):
    """How an FM attribute is encoded in memory."""

    SCALED_BY_FIVE = "scaled_by_five"
    DIRECT = "direct"


@dataclass(frozen=True, slots=True)
class StaffAttribute:
    """One FM staff attribute."""

    key: str
    label: str
    offset: int
    storage: Storage = Storage.SCALED_BY_FIVE

    def __init__(
        self,
        key: str,
        label: str,
        offset: int,
        storage: Storage | str = Storage.SCALED_BY_FIVE,
    ) -> None:
        # Use object.__setattr__ because the dataclass is frozen; this also
        # lets callers pass the storage as a string ("direct") for parity
        # with the Java enum reference.
        if isinstance(storage, str):
            storage = Storage(storage)
        object.__setattr__(self, "key", key)
        object.__setattr__(self, "label", label)
        object.__setattr__(self, "offset", offset)
        object.__setattr__(self, "storage", storage)


# Offset of the attributes array relative to the staff record.
ATTRIBUTES_REL = 0x10

ALL: tuple[StaffAttribute, ...] = (
    StaffAttribute("authority", "Authority", 0x04, Storage.DIRECT),
    StaffAttribute("attacking", "Attacking", 0x22),
    StaffAttribute("defending", "Defending", 0x23),
    StaffAttribute("fitness", "Fitness", 0x24),
    StaffAttribute("goalkeeping", "Goalkeeping", 0x1B),
    StaffAttribute("possession", "Possession", 0x25),
    StaffAttribute("technical", "Technical", 0x26),
    StaffAttribute("tactical", "Tactical", 0x27),
    StaffAttribute("set_pieces", "Set Pieces", 0x33),
    StaffAttribute("determination", "Determination", 0x0D),
    StaffAttribute("people_management", "People Management", 0x1E),
    StaffAttribute("motivating", "Motivating", 0x1F),
    StaffAttribute("judging_player_ability", "Judging Player Ability", 0x1C),
    StaffAttribute("judging_player_potential", "Judging Player Potential", 0x1D),
    StaffAttribute("judging_staff_ability", "Judging Staff Ability", 0x32),
    StaffAttribute("negotiating", "Negotiating", 0x31),
    StaffAttribute("tactical_knowledge", "Tactical Knowledge", 0x21),
    StaffAttribute("physiotherapy", "Physiotherapy", 0x20),
    StaffAttribute("sports_science", "Sports Science", 0x2F),
    StaffAttribute("data_analysis", "Data Analysis", 0x2C),
    StaffAttribute("working_with_youngsters", "Working With Youngsters", 0x0C, Storage.DIRECT),
)

BY_KEY: Mapping[str, StaffAttribute] = {attr.key: attr for attr in ALL}

# Mirror the Java namespace for callers that expect it.
StaffAttributeDefinitions = type(
    "StaffAttributeDefinitions",
    (),
    {
        "ATTRIBUTES_REL": ATTRIBUTES_REL,
        "ALL": ALL,
        "BY_KEY": BY_KEY,
        "Storage": Storage,
        "StaffAttribute": StaffAttribute,
    },
)
