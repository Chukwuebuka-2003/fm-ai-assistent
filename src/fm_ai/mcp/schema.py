from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SortDirection = Literal["asc", "desc"]
SortColumn = Literal["pa", "ca", "asking_price", "salary", "age", "name"]
StaffSortColumn = Literal[
    "ca",
    "pa",
    "age",
    "salary",
    "world_reputation",
    "name",
]
Gender = Literal["male", "female"]
DetailLevel = Literal["compact", "full"]
PreferredFoot = Literal["left", "right", "either"]
WillingnessLevel = Literal["high", "medium", "low"]
InterestStatus = Literal["unknown", "interested", "not_interested"]
DealStage = Literal[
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
]
EvidenceSource = Literal["user", "agent_enquiry", "game", "heuristic"]
PhaseFilter = Literal["In Possession", "Out of Possession"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LockedAssignment(_StrictModel):
    tacticSlot: int = Field(ge=1, description="One-based tactic slot")
    playerUniqueId: int = Field(ge=1, description="FM26 player UNIQUE_ID")


class PlayerQuote(_StrictModel):
    playerUniqueId: int = Field(ge=1, description="FM26 player UNIQUE_ID")
    fee: int | None = Field(default=None, ge=0, description="Verified transfer fee in pounds")
    weeklyWage: int | None = Field(default=None, ge=0, description="Verified weekly wage in pounds")


__all__ = [
    "DealStage",
    "DetailLevel",
    "EvidenceSource",
    "Gender",
    "InterestStatus",
    "LockedAssignment",
    "PhaseFilter",
    "PlayerQuote",
    "PreferredFoot",
    "SortColumn",
    "SortDirection",
    "StaffSortColumn",
    "WillingnessLevel",
]
