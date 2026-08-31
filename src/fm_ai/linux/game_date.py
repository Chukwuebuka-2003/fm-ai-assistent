from __future__ import annotations

from datetime import date, timedelta

from fm_ai.linux.offsets import DEFAULT_BUILD, current_date_rva, find_game_plugin_base
from fm_ai.memory.reader import ProcessMemoryReader

_CURRENT_DATE_DAY_MASK = 0x01FF


def valid_day_year(day: int, year: int) -> bool:
    """Return ``True`` when ``day``/``year`` describe a valid calendar day.

    Day range is 1..day-of-year-of-Dec-31; year range is the FM26 universe.
    """
    if year < 1901 or year > 2100:
        return False
    last_day = date(year, 12, 31).timetuple().tm_yday
    return 1 <= day <= last_day


def day_year_to_date(day: int, year: int) -> date:
    return date(year, 1, 1) + timedelta(days=day - 1)


class GameDateFinder:
    """Resolve the in-game date from FM's live memory."""

    def find(self, reader: ProcessMemoryReader) -> date | None:
        return self.find_with(reader, 0, DEFAULT_BUILD, None)

    def find_with(
        self,
        reader: ProcessMemoryReader,
        expected_player_count: int,
        build: int,
        game_plugin_base: int | None,
    ) -> date | None:
        del expected_player_count  # mirrors Java signature; FM doesn't gate by count
        date_rva = current_date_rva(build)
        if date_rva is None:
            return None
        try:
            base = find_game_plugin_base(reader) if game_plugin_base is None else game_plugin_base
            raw_day = reader.read_u16(base + date_rva)
            day = raw_day & _CURRENT_DATE_DAY_MASK
            year = reader.read_u16(base + date_rva + 2)
        except (OSError, ValueError, RuntimeError):
            return None
        if year < 2024 or not valid_day_year(day, year):
            return None
        return day_year_to_date(day, year)
