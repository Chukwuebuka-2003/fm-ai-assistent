"""Linux FM data extraction primitives.

Mirror of the Java ``com.github.fmaiassistent.linux`` package: live-process
offset tables, FM-native string decoders, and game-date resolution. Lives at
the same path so callers can keep importing from ``fm_ai.linux.*``.
"""

from fm_ai.linux import offsets as _offsets
from fm_ai.linux import strings as _strings
from fm_ai.linux.game_date import GameDateFinder, day_year_to_date, valid_day_year


def __getattr__(name: str) -> object:
    # Module-level aliases so callers can keep using ``fm_ai.linux.FmOffsets``
    # and ``fm_ai.linux.FmMemoryStrings`` after the Java rename.  Remaining
    # names resolve lazily from the sibling modules listed in ``__all__``.
    if name == "FmOffsets":
        return _offsets
    if name == "FmMemoryStrings":
        return _strings
    for module in (_offsets, _strings):
        if hasattr(module, name):
            return getattr(module, name)
    raise AttributeError(name)


__all__ = [
    "Bounds",
    "DEFAULT_BUILD",
    "PEOPLE_SLOT",
    "FmOffsets",
    "FmMemoryStrings",
    "GameDateFinder",
    "club_display_name",
    "club_nation",
    "competition_display_name",
    "current_club_name",
    "current_date_rva",
    "current_human_manager_rva",
    "day_year_to_date",
    "find_game_plugin_base",
    "player_name",
    "player_nationality",
    "people_bounds",
    "playing_club_name",
    "table_bounds",
    "table_rva",
    "valid_day_year",
]
