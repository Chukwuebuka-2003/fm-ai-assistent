"""Snapshot reference/status helpers and shortlist output-path resolution."""

from __future__ import annotations

from pathlib import Path

from fm_ai.mcp.algorithms.shortlist_paths import resolve_output_directory
from fm_ai.mcp.algorithms.snapshot import reference


def test_reference_builds_snapshot_map_from_metadata() -> None:
    values = {
        "snapshot_id": "abc-123",
        "game_date": "2026-07-01",
        "loaded_at": "2026-08-29T10:00:00Z",
        "career_key": "career-1",
    }
    ref = reference(values)
    assert ref["snapshot_id"] == "abc-123"
    assert ref["game_date"] == "2026-07-01"
    assert ref["state"] == "loaded"
    assert ref["freshness"] == "loaded"
    assert ref["stale"] is False


def test_reference_reports_not_loaded_without_metadata() -> None:
    ref = reference({})
    assert ref["snapshot_id"] is None
    assert ref["game_date"] is None


def test_resolve_output_directory_prefers_first_writable_candidate(
    tmp_path: Path,
) -> None:
    resolved = resolve_output_directory([tmp_path])
    assert resolved == tmp_path


def test_resolve_output_directory_creates_missing_directory(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "shortlists"
    resolved = resolve_output_directory([target])
    assert resolved == target
    assert target.exists()
