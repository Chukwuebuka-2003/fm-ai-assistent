"""FM26 lineup optimizer — bitmask DP port of ``LineupOptimizerService``.

The Java implementation solves the assignment problem with a per-player
binary utility table and an ``O(players * 2^slots)`` DP over filled-slot
masks. For every filled-mask we record the best achievable score plus
the parent state and chosen slot so the final assignment can be back
traced.

Only the optimizer primitives are exposed here (constraints, locked
assignments, alternative enumeration, fit cache) — the tactical layer
itself still requires a ``TacticDefinition``-equivalent fixture, which
the FastMCP backend supplies.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeVar

MAX_FM_UID = 0xFFFFFFFF
UNREACHABLE = -(1 << 62)
DEFAULT_MIN_POSITION_SCORE = 15
DEFAULT_ALTERNATIVE_LIMIT = 3
MAX_ALTERNATIVE_LIMIT = 10
MAX_SLOTS = 20


@dataclass(frozen=True)
class LockedAssignment:
    tacticSlot: int
    playerUniqueId: int


@dataclass(frozen=True)
class Constraints:
    minimumPositionScore: int = DEFAULT_MIN_POSITION_SCORE
    includeInjured: bool = False
    unavailablePlayerUniqueIds: frozenset[int] = field(default_factory=frozenset)
    lockedAssignments: tuple[LockedAssignment, ...] = ()
    alternativeLimit: int = DEFAULT_ALTERNATIVE_LIMIT
    snapshotId: str | None = None
    tacticFingerprint: str | None = None

    @classmethod
    def defaults(cls) -> Constraints:
        return cls()

    def normalized(self) -> Constraints:
        return Constraints(
            minimumPositionScore=max(1, min(20, self.minimumPositionScore)),
            includeInjured=self.includeInjured,
            unavailablePlayerUniqueIds=frozenset(self.unavailablePlayerUniqueIds),
            lockedAssignments=tuple(self.lockedAssignments),
            alternativeLimit=max(0, min(MAX_ALTERNATIVE_LIMIT, self.alternativeLimit)),
            snapshotId=self.snapshotId,
            tacticFingerprint=self.tacticFingerprint,
        )


@dataclass(frozen=True)
class SlotDefinition:
    index: int
    in_possession: Mapping[str, Any] | None = None
    out_of_possession: Mapping[str, Any] | None = None
    position: str | None = None  # canonical code


@dataclass(frozen=True)
class PlayerSnapshot:
    uniqueId: int
    name: str | None = None
    injured: bool = False
    ca: int | None = None
    worldReputation: int | None = None


T = TypeVar("T")


@dataclass(frozen=True)
class Assignment[T]:
    slot: SlotDefinition
    player: PlayerSnapshot
    fit: T
    locked: bool


@dataclass(frozen=True)
class Alternative[T]:
    player: PlayerSnapshot
    fit: T
    assignedTacticSlot: int | None

    def disruptsAnotherSlot(self) -> bool:
        return self.assignedTacticSlot is not None


@dataclass(frozen=True)
class Result[T]:
    assignments: tuple[Assignment[T], ...]
    unfilledSlots: tuple[SlotDefinition, ...]
    alternatives: Mapping[int, tuple[Alternative[T], ...]]
    totalScore: float
    averageScore: float
    bottleneckSlots: tuple[int, ...]
    warnings: tuple[str, ...]

    def assignment_for(self, tactic_slot: int) -> Assignment[T] | None:
        for assignment in self.assignments:
            if assignment.slot.index == tactic_slot:
                return assignment
        return None


def _value(value: int | None) -> int:
    return 0 if value is None else int(value)


def _round1(value: float) -> float:
    return round(value, 1)


def utility(fit_overall: float, player: PlayerSnapshot) -> int:
    """Mirror Java ``utility`` — packed long for deterministic tie-breaking."""
    uid = MAX_FM_UID if player.uniqueId is None else min(MAX_FM_UID, int(player.uniqueId))
    return int(round(fit_overall * 10)) * 1_000_000_000_000 + _value(player.ca) * 1_000_000 + (MAX_FM_UID - uid)


def is_viable(fit: Mapping[str, Any], minimum_position_score: int) -> bool:
    phases = []
    for phase in (fit.get("in_possession"), fit.get("out_of_possession")):
        if phase and phase.get("present", True):
            phases.append(phase)
    return bool(phases) and all(int(p.get("position_score", 0)) >= minimum_position_score for p in phases)


def _validate_locks(
    slots: Sequence[SlotDefinition],
    players_by_id: Mapping[int, PlayerSnapshot],
    constraints: Constraints,
    warnings: list[str],
    fit_for: Any,
) -> dict[int, Assignment[Any]]:
    locked: dict[int, Assignment[Any]] = {}
    used: set[int] = set()
    slot_by_index = {slot.index: slot for slot in slots}
    for lock in constraints.lockedAssignments:
        slot = slot_by_index.get(lock.tacticSlot)
        if slot is None:
            raise ValueError(f"unknown locked tactic slot: {lock.tacticSlot}")
        player = players_by_id.get(lock.playerUniqueId)
        if player is None:
            raise ValueError(f"locked player is not in the supplied squad: {lock.playerUniqueId}")
        if lock.playerUniqueId in constraints.unavailablePlayerUniqueIds:
            raise ValueError(f"locked player is explicitly unavailable: {lock.playerUniqueId}")
        if lock.tacticSlot in locked:
            raise ValueError(f"tactic slot is locked more than once: {lock.tacticSlot}")
        if lock.playerUniqueId in used:
            raise ValueError(f"player is locked to more than one slot: {lock.playerUniqueId}")
        used.add(lock.playerUniqueId)
        fit: Mapping[str, Any] = fit_for(player, slot)
        if player.injured:
            warnings.append(f"locked_player_injured:{lock.playerUniqueId}")
        if not is_viable(fit, constraints.minimumPositionScore):
            warnings.append(f"locked_player_below_position_threshold:{lock.playerUniqueId}")
        locked[slot.index] = Assignment(slot=slot, player=player, fit=fit, locked=True)
    return locked


def _eligible_players(
    players: Iterable[PlayerSnapshot],
    constraints: Constraints,
    locked_player_ids: Iterable[int],
) -> list[PlayerSnapshot]:
    locked_set = set(locked_player_ids)
    return sorted(
        (
            player
            for player in players
            if player.uniqueId not in locked_set
            and player.uniqueId not in constraints.unavailablePlayerUniqueIds
            and (constraints.includeInjured or not player.injured)
        ),
        key=lambda player: player.uniqueId,
    )


def _assign_open_slots(
    players: list[PlayerSnapshot],
    open_slots: list[SlotDefinition],
    fits: Sequence[Sequence[Mapping[str, Any] | None]],
    constraints: Constraints,
) -> dict[int, Assignment[Any]]:
    slot_count = len(open_slots)
    player_count = len(players)
    states = 1 << slot_count
    scores: list[list[int]] = [[UNREACHABLE] * states for _ in range(player_count + 1)]
    parent: list[list[int]] = [[-1] * states for _ in range(player_count + 1)]
    chosen_slot: list[list[int]] = [[-1] * states for _ in range(player_count + 1)]
    scores[0][0] = 0
    parent[0][0] = 0

    for player_index in range(1, player_count + 1):
        player = players[player_index - 1]
        for mask in range(states):
            previous = scores[player_index - 1][mask]
            if previous == UNREACHABLE:
                continue
            new_score_skip = previous
            if new_score_skip > scores[player_index][mask]:
                scores[player_index][mask] = new_score_skip
                parent[player_index][mask] = mask
                chosen_slot[player_index][mask] = -1
            for slot_index in range(slot_count):
                if mask & (1 << slot_index):
                    continue
                fit = fits[player_index - 1][slot_index]
                if fit is None:
                    continue
                next_mask = mask | (1 << slot_index)
                new_score = previous + utility(fit["overall"], player)
                if new_score > scores[player_index][next_mask]:
                    scores[player_index][next_mask] = new_score
                    parent[player_index][next_mask] = mask
                    chosen_slot[player_index][next_mask] = slot_index

    best_mask = 0
    for mask in range(1, states):
        current = scores[player_count][mask]
        if (
            current > scores[player_count][best_mask]
            or current == scores[player_count][best_mask]
            and bin(mask).count("1") > bin(best_mask).count("1")
        ):
            best_mask = mask

    selected: dict[int, Assignment[Any]] = {}
    state = best_mask
    for player_index in range(player_count, 0, -1):
        slot_index = chosen_slot[player_index][state]
        previous_state = parent[player_index][state]
        if slot_index >= 0:
            slot = open_slots[slot_index]
            fit = fits[player_index - 1][slot_index] or {}
            player = players[player_index - 1]
            selected[slot.index] = Assignment(slot=slot, player=player, fit=fit, locked=False)
        state = previous_state
    return selected


def optimize(
    players: Sequence[PlayerSnapshot],
    slots: Sequence[SlotDefinition],
    constraints: Constraints | None,
    fit_for: Any,
) -> Result[Any]:
    """Run the lineup optimizer.

    ``fit_for(player, slot)`` is a callable returning a ``SlotFit``-like
    mapping with ``in_possession`` / ``out_of_possession`` / ``overall``
    keys. This indirection lets callers share a fit cache.
    """
    if not slots:
        raise ValueError("no structured tactic is loaded")
    if len(slots) > MAX_SLOTS:
        raise ValueError(f"lineup optimizer supports at most {MAX_SLOTS} tactic slots")
    safe = (constraints or Constraints.defaults()).normalized()
    players_by_id = _unique_players(players)
    warnings: list[str] = []
    locked = _validate_locks(slots, players_by_id, safe, warnings, fit_for)
    locked_player_ids = {assignment.player.uniqueId for assignment in locked.values()}
    open_slots = [slot for slot in slots if slot.index not in locked]
    eligible = _eligible_players(players_by_id.values(), safe, locked_player_ids)
    selected: dict[int, Assignment[Any]] = dict(locked)
    if open_slots and eligible:
        fits: list[list[Mapping[str, Any] | None]] = [
            [fit_for(player, slot) for slot in open_slots] for player in eligible
        ]
        selected.update(_assign_open_slots(eligible, open_slots, fits, safe))
    ordered_assignments = tuple(selected[slot.index] for slot in slots if slot.index in selected)
    unfilled = tuple(slot for slot in slots if slot.index not in selected)
    if unfilled:
        warnings.append("unfilled_tactic_slots:" + ",".join(str(slot.index) for slot in unfilled))
    assigned_slot_by_player = {assignment.player.uniqueId: assignment.slot.index for assignment in ordered_assignments}
    alternatives: dict[int, tuple[Alternative[Any], ...]] = {}
    for slot in slots:
        selected_player_id = selected[slot.index].player.uniqueId if slot.index in selected else None
        options: list[Alternative[Any]] = []
        for player in players_by_id.values():
            if player.uniqueId == selected_player_id:
                continue
            if player.uniqueId in safe.unavailablePlayerUniqueIds:
                continue
            if not safe.includeInjured and player.injured:
                continue
            fit = fit_for(player, slot)
            if not is_viable(fit, safe.minimumPositionScore):
                continue
            options.append(
                Alternative(
                    player=player,
                    fit=fit,
                    assignedTacticSlot=assigned_slot_by_player.get(player.uniqueId),
                )
            )
        options.sort(
            key=lambda option: (
                -float(option.fit["overall"]),
                -_value(option.player.ca),
                option.player.uniqueId,
            )
        )
        alternatives[slot.index] = tuple(options[: safe.alternativeLimit])
    total = _round1(sum(float(assignment.fit["overall"]) for assignment in ordered_assignments))
    average = _round1(total / len(slots)) if slots else 0.0
    bottlenecks = sorted(
        (
            slot.index
            for slot in slots
            if slot.index not in selected or float(selected[slot.index].fit["overall"]) < 70.0
        ),
        key=lambda index: -1.0 if index not in selected else -float(selected[index].fit["overall"]),
    )
    return Result(
        assignments=ordered_assignments,
        unfilledSlots=unfilled,
        alternatives=alternatives,
        totalScore=total,
        averageScore=average,
        bottleneckSlots=tuple(bottlenecks),
        warnings=tuple(warnings),
    )


def _unique_players(players: Iterable[PlayerSnapshot]) -> dict[int, PlayerSnapshot]:
    out: dict[int, PlayerSnapshot] = {}
    for player in players:
        if player is None or player.uniqueId is None:
            continue
        existing = out.get(player.uniqueId)
        if existing is None or _value(player.worldReputation) > _value(existing.worldReputation):
            out[player.uniqueId] = player
    return out


def constraints_from_arguments(arguments: Mapping[str, Any]) -> Constraints:
    """Build a ``Constraints`` from raw MCP arguments."""
    locked_raw = arguments.get("lockedAssignments") or ()
    locked = tuple(
        LockedAssignment(tacticSlot=int(item["tacticSlot"]), playerUniqueId=int(item["playerUniqueId"]))
        for item in locked_raw
    )
    unavailable = arguments.get("unavailablePlayerUniqueIds") or ()
    return Constraints(
        minimumPositionScore=int(arguments.get("minimumPositionScore") or DEFAULT_MIN_POSITION_SCORE),
        includeInjured=bool(arguments.get("includeInjured") or False),
        unavailablePlayerUniqueIds=frozenset(int(value) for value in unavailable),
        lockedAssignments=locked,
        alternativeLimit=int(
            arguments["alternativeLimit"]
            if arguments.get("alternativeLimit") is not None
            else DEFAULT_ALTERNATIVE_LIMIT
        ),
        snapshotId=arguments.get("snapshotId"),
        tacticFingerprint=arguments.get("tacticFingerprint"),
    )


__all__ = [
    "Alternative",
    "Assignment",
    "Constraints",
    "DEFAULT_ALTERNATIVE_LIMIT",
    "DEFAULT_MIN_POSITION_SCORE",
    "LockedAssignment",
    "MAX_ALTERNATIVE_LIMIT",
    "MAX_FM_UID",
    "MAX_SLOTS",
    "PlayerSnapshot",
    "Result",
    "SlotDefinition",
    "UNREACHABLE",
    "constraints_from_arguments",
    "is_viable",
    "optimize",
    "utility",
]
