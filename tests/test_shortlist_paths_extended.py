"""Shortlist output-path resolution and FMF writer path behavior."""

from __future__ import annotations

from pathlib import Path

import pytest

from fm_ai.mcp.algorithms.shortlist_paths import preferred_paths, resolve_output_directory


def test_preferred_paths_are_deterministic() -> None:
    first = preferred_paths()
    second = preferred_paths()
    assert first == second
    assert all(isinstance(path, Path) for path in first)


def test_resolve_uses_first_writable_candidate(tmp_path: Path) -> None:
    primary = tmp_path / "a"
    secondary = tmp_path / "b"
    resolved = resolve_output_directory([primary, secondary])
    assert resolved == primary
    assert primary.exists()


def test_resolve_skips_unwritable_candidates(tmp_path: Path) -> None:
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    blocked.chmod(0o500)
    fallback = tmp_path / "fallback"
    try:
        resolved = resolve_output_directory([blocked / "shortlists", fallback])
        assert resolved == fallback
        assert fallback.exists()
    finally:
        blocked.chmod(0o700)


def test_resolve_creates_deep_directories(tmp_path: Path) -> None:
    deep = tmp_path / "x" / "y" / "z"
    resolved = resolve_output_directory([deep])
    assert resolved == deep
    assert deep.is_dir()


def test_resolve_raises_when_nothing_is_writable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import fm_ai.mcp.algorithms.shortlist_paths as paths_module

    monkeypatch.setattr(paths_module, "preferred_paths", lambda: [])
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    blocked.chmod(0o500)
    try:
        with pytest.raises(RuntimeError, match="No writable"):
            resolve_output_directory([blocked / "shortlists"])
    finally:
        blocked.chmod(0o700)
