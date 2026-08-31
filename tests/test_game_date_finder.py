"""Port of Java ``GameDateFinderTest``."""

from datetime import date

from fm_ai.linux.game_date import GameDateFinder, day_year_to_date, valid_day_year
from fm_ai.linux.offsets import DEFAULT_BUILD
from tests.fake_reader import FakeReader

_PLUGIN_BASE = 0x1000_0000
_DATE_RVA = 0x4DF3C18


def _put_date(reader: FakeReader, day: int, year: int) -> None:
    reader.put_u16(_PLUGIN_BASE + _DATE_RVA, day)
    reader.put_u16(_PLUGIN_BASE + _DATE_RVA + 2, year)


def test_reads_current_date_from_linux_proton_layout() -> None:
    reader = FakeReader()
    _put_date(reader, 0x7E00 | 8, 2028)

    result = GameDateFinder().find_with(reader, 0, DEFAULT_BUILD, _PLUGIN_BASE)
    assert result == date(2028, 1, 8)


def test_reads_current_date_from_same_layout_on_windows() -> None:
    reader = FakeReader(platform="windows")
    _put_date(reader, 0x1A00 | 159, 2026)

    result = GameDateFinder().find_with(reader, 0, DEFAULT_BUILD, _PLUGIN_BASE)
    assert result == date(2026, 6, 8)


def test_does_not_fall_back_to_another_build() -> None:
    reader = FakeReader()
    _put_date(reader, 8, 2028)

    result = GameDateFinder().find_with(reader, 0, 0x235144, _PLUGIN_BASE)
    assert result is None


def test_valid_day_year_rejects_out_of_range() -> None:
    assert not valid_day_year(0, 2028)
    assert not valid_day_year(400, 2028)  # 2028 has 366 days but only 366 if leap
    # 2028 is a leap year so day=366 is valid; use 2027 (non-leap)
    assert not valid_day_year(366, 2027)
    assert valid_day_year(366, 2028)
    assert not valid_day_year(1, 1900)
    assert not valid_day_year(1, 2101)


def test_day_year_to_date_uses_jan_first_origin() -> None:
    assert day_year_to_date(1, 2028) == date(2028, 1, 1)
    assert day_year_to_date(60, 2028) == date(2028, 2, 29)  # leap year
