from __future__ import annotations

from dataclasses import dataclass, field

from fm_ai.tactic.fm26_decoder import DecodedTactic, RoleSelection


@dataclass(frozen=True, slots=True)
class PhaseRole:
    """One player's role in a single phase (in/out of possession)."""

    position: str
    role: str
    duty: str

    def to_map(self) -> dict[str, object]:
        return {"position": self.position, "role": self.role, "duty": self.duty}


@dataclass(frozen=True, slots=True)
class TacticSlot:
    """Slot index, paired in/out-of-possession phase roles."""

    index: int
    in_possession: PhaseRole | None
    out_of_possession: PhaseRole | None

    def to_map(self) -> dict[str, object]:
        return {
            "slot": self.index,
            "in_possession": self.in_possession.to_map() if self.in_possession else None,
            "out_of_possession": self.out_of_possession.to_map() if self.out_of_possession else None,
        }


@dataclass(frozen=True, slots=True)
class TacticDefinition:
    """Structured tactic data for deterministic decision tools."""

    name: str
    tactical_style: str
    mentality: str
    slots: list[TacticSlot] = field(default_factory=list)

    @classmethod
    def from_decoded(cls, tactic: DecodedTactic) -> TacticDefinition:
        in_possession: list[RoleSelection] = list(tactic.in_possession)
        out_of_possession: list[RoleSelection] = list(tactic.out_of_possession)
        size = max(len(in_possession), len(out_of_possession))
        slots: list[TacticSlot] = []
        for index in range(size):
            slots.append(
                TacticSlot(
                    index + 1,
                    cls._phase_role(in_possession, index),
                    cls._phase_role(out_of_possession, index),
                )
            )
        return cls(
            tactic.name,
            tactic.tactical_style,
            tactic.mentality,
            slots,
        )

    @staticmethod
    def _phase_role(roles: list[RoleSelection], index: int) -> PhaseRole | None:
        if index >= len(roles):
            return None
        role = roles[index]
        return PhaseRole(role.position, role.role, role.duty)

    def to_map(self) -> dict[str, object]:
        return {
            "name": self.name,
            "tactical_style": self.tactical_style,
            "mentality": self.mentality,
            "slots": [slot.to_map() for slot in self.slots],
        }
