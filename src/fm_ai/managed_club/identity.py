from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ManagedClubIdentity:
    """The manager / team / club chain read from FM memory."""

    manager_address: int
    manager_unique_id: int | None
    manager_name: str
    team_address: int
    club_address: int
    club_name: str
