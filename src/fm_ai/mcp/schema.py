from pydantic import BaseModel, Field


class LockedAssignment(BaseModel):
    tacticSlot: int = Field(description="One-based tactic slot")
    playerUniqueId: int = Field(description="FM26 player UNIQUE_ID")


class PlayerQuote(BaseModel):
    playerUniqueId: int = Field(description="FM26 player UNIQUE_ID")
    fee: int | None = Field(default=None, description="Verified transfer fee in pounds")
    weeklyWage: int | None = Field(default=None, description="Verified weekly wage in pounds")
