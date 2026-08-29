from __future__ import annotations

from fm_ai.memory.reader import ProcessMemoryReader


def _probe_string(reader: ProcessMemoryReader, value: int) -> str | None:
    """Try direct FM string, then follow pointer → FM string."""
    direct = reader.read_fm_len_string(value, 512)
    if direct is not None:
        return direct
    target = reader.qword_or_null(value)
    if target is None:
        return None
    return reader.read_fm_len_string(target, 512)


def _object_string_at(reader: ProcessMemoryReader, obj: int | None, offset: int) -> str | None:
    if obj is None:
        return None
    pointer = reader.qword_or_null(obj + offset)
    if pointer is None:
        return None
    return _probe_string(reader, pointer)


def club_display_name(reader: ProcessMemoryReader, club: int | None) -> str | None:
    """Read the long club name (0xC8), falling back to the short one (0xC0)."""
    long_name = _object_string_at(reader, club, 0xC8)
    return long_name if long_name is not None else _object_string_at(reader, club, 0xC0)


def club_nation(reader: ProcessMemoryReader, club: int | None) -> str | None:
    """Read the nation name on a club (primary 0x18, fallback 0x20)."""
    if club is None:
        return None
    nation = reader.qword_or_null(club + 0xD8)
    if nation is None:
        return None
    primary = _object_string_at(reader, nation, 0x18)
    return primary if primary is not None else _object_string_at(reader, nation, 0x20)


def competition_display_name(reader: ProcessMemoryReader, competition: int | None) -> str | None:
    """Resolve a competition display name with Spanish-divisor workaround.

    Java quirk: ``First Division`` short names from Spanish competitions must
    surface the long name instead so callers do not collapse them into a
    single bucket.
    """
    short = _object_string_at(reader, competition, 0x48)
    long_ = _object_string_at(reader, competition, 0x40)
    if short is not None:
        if short == "First Division" and (long_ or "").startswith("Spanish "):
            return long_
        return short
    return long_


def _record_string(reader: ProcessMemoryReader, record: int, offset: int) -> str | None:
    pointer = reader.qword_or_null(record + offset)
    if pointer is None:
        return None
    return _probe_string(reader, pointer)


def player_name(reader: ProcessMemoryReader, record: int) -> str | None:
    full = _record_string(reader, record, 0x40)
    if full is not None:
        return full
    first = _record_string(reader, record, 0x50) or ""
    last = _record_string(reader, record, 0x58) or ""
    joined = f"{first} {last}".strip()
    return joined if joined else None


def current_club_name(reader: ProcessMemoryReader, record: int) -> str | None:
    """Player → registration → registration-body → club (display name)."""
    registration = reader.qword_or_null(record + 0xA8)
    if registration is None:
        return None
    body = reader.qword_or_null(registration + 0x10)
    if body is None:
        return None
    club = reader.qword_or_null(body + 0x30)
    return club_display_name(reader, club)


def playing_club_name(reader: ProcessMemoryReader, record: int) -> str | None:
    """Player record → team body → club (display name)."""
    team_body = reader.qword_or_null(record - 0x158)
    if team_body is None:
        return None
    club = reader.qword_or_null(team_body + 0x30)
    return club_display_name(reader, club)


def player_nationality(reader: ProcessMemoryReader, record: int) -> str | None:
    """Read the player nationality, falling back across four FM slots.

    The record at 0x68 holds a Nation pointer; the four label slots are
    tried in priority order — primary (0x18), secondary (0x20),
    tertiary (0x28), quaternary (0x30).
    """
    nation = reader.qword_or_null(record + 0x68)
    if nation is None:
        return None
    for slot in (0x18, 0x20, 0x28, 0x30):
        value = _object_string_at(reader, nation, slot)
        if value is not None:
            return value
    return None
