"""FM memory string decoders — club names, player names, nationalities.

All fixtures place data at the offsets defined by the authoritative Java
``FmMemoryStrings`` implementation.
"""

from fm_ai.linux import strings as fm_strings
from tests.fake_reader import FakeReader


def test_club_display_name_prefers_long_then_short() -> None:
    reader = FakeReader()
    # Java: long name at club+0xC8, short name at club+0xC0
    reader.put_pointer_to_string(0x100 + 0xC0, 0x1000, "sc Heerenveen")
    reader.put_pointer_to_string(0x100 + 0xC8, 0x1100, "sc Heerenveen SC")
    assert fm_strings.club_display_name(reader, 0x100) == "sc Heerenveen SC"

    # Missing long falls back to short
    reader2 = FakeReader()
    reader2.put_pointer_to_string(0x100 + 0xC0, 0x1000, "sc Heerenveen")
    assert fm_strings.club_display_name(reader2, 0x100) == "sc Heerenveen"

    # No names at all → None
    assert fm_strings.club_display_name(FakeReader(), 0x100) is None
    assert fm_strings.club_display_name(FakeReader(), None) is None


def test_competition_display_name_handles_spanish_first_division_workaround() -> None:
    reader = FakeReader()
    # Java: short name at competition+0x48, long name at competition+0x40
    reader.put_pointer_to_string(0x100 + 0x48, 0x1000, "First Division")
    reader.put_pointer_to_string(0x100 + 0x40, 0x1100, "Spanish Primera")
    # Spanish workaround: short "First Division" + long "Spanish …" → prefer long
    assert fm_strings.competition_display_name(reader, 0x100) == "Spanish Primera"

    # Non-Spanish short wins
    reader2 = FakeReader()
    reader2.put_pointer_to_string(0x100 + 0x48, 0x1000, "Premier League")
    assert fm_strings.competition_display_name(reader2, 0x100) == "Premier League"

    # No short → long
    reader3 = FakeReader()
    reader3.put_pointer_to_string(0x100 + 0x40, 0x1100, "Spanish Primera")
    assert fm_strings.competition_display_name(reader3, 0x100) == "Spanish Primera"


def test_player_name_joins_first_and_last_when_full_missing() -> None:
    reader = FakeReader()
    # Java: full at record+0x40, first at record+0x50, last at record+0x58
    reader.put_pointer_to_string(0x100 + 0x50, 0x1100, "Jelmer")
    reader.put_pointer_to_string(0x100 + 0x58, 0x1200, "Bouma")
    assert fm_strings.player_name(reader, 0x100) == "Jelmer Bouma"

    # Full present → wins
    reader.put_pointer_to_string(0x100 + 0x40, 0x1300, "J. Bouma")
    assert fm_strings.player_name(reader, 0x100) == "J. Bouma"

    # Nothing present → None
    assert fm_strings.player_name(FakeReader(), 0x100) is None


def test_player_nationality_walks_fallback_slots() -> None:
    # Java: nation pointer at record+0x68; label slots 0x18, 0x20, 0x28, 0x30
    reader = FakeReader()
    reader.put_u64(0x100 + 0x68, 0x600)
    reader.put_pointer_to_string(0x600 + 0x18, 0x1000, "Netherlands")
    assert fm_strings.player_nationality(reader, 0x100) == "Netherlands"

    # Primary empty → secondary wins
    reader2 = FakeReader()
    reader2.put_u64(0x100 + 0x68, 0x600)
    reader2.put_pointer_to_string(0x600 + 0x20, 0x1000, "Dutch")
    assert fm_strings.player_nationality(reader2, 0x100) == "Dutch"

    # Tertiary wins when first two are empty
    reader3 = FakeReader()
    reader3.put_u64(0x100 + 0x68, 0x600)
    reader3.put_pointer_to_string(0x600 + 0x28, 0x1000, "Holland")
    assert fm_strings.player_nationality(reader3, 0x100) == "Holland"

    # No nation pointer → None
    assert fm_strings.player_nationality(FakeReader(), 0x100) is None


def test_current_club_name_walks_registration_chain() -> None:
    reader = FakeReader()
    # Java chain: record+0xA8 → registration; registration+0x10 → body;
    # body+0x30 → club; club+0xC8 → long name
    reader.put_u64(0x100 + 0xA8, 0x200)
    reader.put_u64(0x200 + 0x10, 0x300)
    reader.put_u64(0x300 + 0x30, 0x400)
    reader.put_pointer_to_string(0x400 + 0xC8, 0x5000, "sc Heerenveen")
    assert fm_strings.current_club_name(reader, 0x100) == "sc Heerenveen"

    # Broken chain → None
    assert fm_strings.current_club_name(FakeReader(), 0x100) is None


def test_playing_club_name_walks_team_body_chain() -> None:
    reader = FakeReader()
    # Java chain: record-0x158 → team body; body+0x30 → club; club+0xC8 → name
    record = 0x10000
    team_body = 0x9000
    reader.put_u64(record - 0x158, team_body)
    reader.put_u64(team_body + 0x30, 0x400)
    reader.put_pointer_to_string(0x400 + 0xC8, 0x5000, "sc Heerenveen")
    assert fm_strings.playing_club_name(reader, record) == "sc Heerenveen"

    # Missing team body → None
    assert fm_strings.playing_club_name(FakeReader(), record) is None


def test_club_nation_walks_pointer_chain() -> None:
    reader = FakeReader()
    # Java: nation pointer at club+0xD8; name slots 0x18 then 0x20
    reader.put_u64(0x100 + 0xD8, 0x600)
    reader.put_pointer_to_string(0x600 + 0x18, 0x7000, "Netherlands")
    assert fm_strings.club_nation(reader, 0x100) == "Netherlands"

    # Missing club → None
    assert fm_strings.club_nation(FakeReader(), None) is None
