"""Port of Java ``ManagedClubMemoryReaderTest``."""

import pytest

from fm_ai.linux.offsets import DEFAULT_BUILD, current_human_manager_rva
from fm_ai.managed_club.reader import ManagedClubMemoryReader
from tests.fake_reader import FakeReader

_PLUGIN = 0x1000_0000
_MANAGER = 0x2000_0000
_EMPLOYMENT = 0x3000_0000
_TEAM = 0x4000_0000
_CLUB = 0x5000_0000


def _valid_memory() -> FakeReader:
    manager_rva = current_human_manager_rva(DEFAULT_BUILD)
    assert manager_rva is not None
    reader = FakeReader()
    reader.put_u64(_PLUGIN + manager_rva, _MANAGER)
    reader.put_u32(_MANAGER + 0x0C, 4242)
    reader.put_pointer_to_string(_MANAGER + 0x40, 0x6000_0000, "Jelmer Bouma")
    reader.put_u64(_MANAGER + 0xA8, _EMPLOYMENT)
    reader.put_u64(_EMPLOYMENT + 0x10, _TEAM)
    reader.put_u64(_TEAM + 0x30, _CLUB)
    reader.put_pointer_to_string(_CLUB + 0xC8, 0x7000_0000, "sc Heerenveen")
    return reader


def test_resolves_current_human_manager_and_managed_club_through_ram_pointers() -> None:
    identity = ManagedClubMemoryReader().read(_valid_memory(), DEFAULT_BUILD, _PLUGIN)

    assert identity.manager_address == _MANAGER
    assert identity.manager_unique_id == 4242
    assert identity.manager_name == "Jelmer Bouma"
    assert identity.team_address == _TEAM
    assert identity.club_address == _CLUB
    assert identity.club_name == "sc Heerenveen"


def test_rejects_unknown_build_instead_of_reading_a_stale_pointer() -> None:
    with pytest.raises(ValueError, match="not known for FM build 0x123456"):
        ManagedClubMemoryReader().read(FakeReader(), 0x123456, _PLUGIN)


def test_reports_missing_relationship_pointer_clearly() -> None:
    memory = _valid_memory()
    memory.remove(_EMPLOYMENT + 0x10, 8)
    with pytest.raises(RuntimeError, match="FM did not expose a valid manager team pointer"):
        ManagedClubMemoryReader().read(memory, DEFAULT_BUILD, _PLUGIN)
