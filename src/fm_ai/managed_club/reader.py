from __future__ import annotations

from fm_ai.linux.offsets import (
    DEFAULT_BUILD,
    current_human_manager_rva,
    find_game_plugin_base,
)
from fm_ai.linux.strings import club_display_name, player_name
from fm_ai.managed_club.identity import ManagedClubIdentity
from fm_ai.memory.reader import ProcessMemoryReader

_PERSON_EMPLOYMENT_REL = 0xA8
_PERSON_UNIQUE_ID_REL = 0x0C
_EMPLOYMENT_TEAM_REL = 0x10
_TEAM_CLUB_REL = 0x30


class ManagedClubMemoryReader:
    """Resolve the current human manager and managed club through RAM pointers."""

    def read(
        self,
        reader: ProcessMemoryReader,
        build: int = DEFAULT_BUILD,
        game_plugin_base: int | None = None,
    ) -> ManagedClubIdentity:
        manager_rva = current_human_manager_rva(build)
        if manager_rva is None:
            raise ValueError(f"The current human-manager pointer is not known for FM build 0x{build:X}")
        plugin_base = find_game_plugin_base(reader) if game_plugin_base is None else game_plugin_base
        manager = self._required_pointer(reader, plugin_base + manager_rva, "human manager")
        manager_name = player_name(reader, manager)
        if not manager_name or not manager_name.strip():
            raise RuntimeError("The current human manager name could not be read")
        manager_unique_id = self._optional_unique_id(reader, manager + _PERSON_UNIQUE_ID_REL)

        employment = self._required_pointer(reader, manager + _PERSON_EMPLOYMENT_REL, "manager employment")
        team = self._required_pointer(reader, employment + _EMPLOYMENT_TEAM_REL, "manager team")
        club = self._required_pointer(reader, team + _TEAM_CLUB_REL, "managed club")
        club_name = club_display_name(reader, club)
        if not club_name or not club_name.strip():
            raise RuntimeError("The managed club name could not be read")
        return ManagedClubIdentity(
            manager_address=manager,
            manager_unique_id=manager_unique_id,
            manager_name=manager_name,
            team_address=team,
            club_address=club,
            club_name=club_name,
        )

    @staticmethod
    def _required_pointer(reader: ProcessMemoryReader, address: int, description: str) -> int:
        pointer = reader.qword_or_null(address)
        if pointer is None:
            raise RuntimeError(f"FM did not expose a valid {description} pointer")
        return pointer

    @staticmethod
    def _optional_unique_id(reader: ProcessMemoryReader, address: int) -> int | None:
        try:
            value = reader.read_u32(address)
        except (OSError, ValueError, RuntimeError):
            return None
        return value if value > 0 else None
