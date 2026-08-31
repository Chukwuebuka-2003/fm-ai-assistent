"""Package-level alias coverage for ``fm_ai.linux`` and snapshot status block."""

from __future__ import annotations

import pytest

import fm_ai.linux as linux_pkg


def test_fm_offsets_alias_resolves() -> None:
    aliases = linux_pkg.FmOffsets
    assert aliases is linux_pkg._offsets


def test_fm_memory_strings_alias_resolves() -> None:
    aliases = linux_pkg.FmMemoryStrings
    assert aliases is linux_pkg._strings


def test_unknown_alias_raises() -> None:
    with pytest.raises(AttributeError):
        linux_pkg.NotARealAlias  # noqa: B018


def test_all_exports_are_resolvable() -> None:
    for name in linux_pkg.__all__:
        assert hasattr(linux_pkg, name), f"missing export: {name}"


def test_game_date_helpers_are_exported() -> None:
    assert callable(linux_pkg.GameDateFinder.find)
    assert callable(linux_pkg.valid_day_year)
    assert callable(linux_pkg.day_year_to_date)
