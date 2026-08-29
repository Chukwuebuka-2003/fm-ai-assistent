"""Snapshot module full-path coverage — live probe flags, refreshed blocks."""

from __future__ import annotations

from fm_ai.mcp.algorithms.snapshot import now_iso, reference, refreshed, status


def test_to_map_includes_live_keys_when_set() -> None:
    metadata = {
        "snapshot_id": "snap-1",
        "game_date": "2026-07-01",
        "loaded_at": "2026-08-29T00:00:00Z",
        "career_key": "career-9",
    }
    block = status(metadata, probe_live=True)
    assert block["live_probe_requested"] is True
    assert block["state"] == "loaded"
    assert block["snapshot_id"] == "snap-1"


def test_to_map_omits_live_keys_when_unset() -> None:
    block = reference({})
    assert "live_probe" not in block
    assert "live_game_date" not in block
    assert "fm_process_running" not in block


def test_status_counts_surface_when_present() -> None:
    block = status(
        {
            "snapshot_id": "s",
            "game_date": "d",
            "loaded_at": "l",
            "career_key": "c",
            "fm_pid": "4242",
            "fm_build": "1.0",
            "players_count": "10",
            "staff_count": "3",
            "clubs_count": "2",
            "competitions_count": "1",
        },
        probe_live=False,
    )
    assert block["players"] == 10
    assert block["staff"] == 3
    assert block["clubs"] == 2
    assert block["competitions"] == 1


def test_refreshed_without_metadata_reports_reason() -> None:
    block = refreshed(None)
    assert block["refreshed"] is False
    assert block["reason"] == "FM26 process reader is not attached"


def test_refreshed_with_metadata_reports_counts() -> None:
    block = refreshed({"snapshot_id": "s", "players_count": "5", "staff_count": "2"})
    assert block["refreshed"] is True
    assert block["players"] == 5
    assert block["staff"] == 2


def test_refreshed_accepts_external_snapshot() -> None:
    external = {"custom": True}
    block = refreshed({"snapshot_id": "s"}, snapshot=external)
    assert block["snapshot"] == external


def test_now_iso_parses() -> None:
    value = now_iso()
    assert "T" in value
    assert value.endswith("+00:00") or value.endswith("Z")


def test_reference_ignores_invalid_numeric_metadata() -> None:
    block = reference(
        {
            "snapshot_id": "s",
            "fm_pid": "not-an-int",
            "players_count": "bad",
            "staff_count": "",
        }
    )
    assert block["fm_pid"] is None
    assert block["players"] == 0
    assert block["staff"] == 0


def test_snapshot_status_includes_optional_live_fields() -> None:
    from fm_ai.mcp.algorithms.snapshot import SnapshotStatus

    block = SnapshotStatus(
        live_probe=True,
        live_game_date="2026-07-01",
        fm_process_running=True,
    ).to_map()
    assert block["live_probe"] is True
    assert block["live_game_date"] == "2026-07-01"
    assert block["fm_process_running"] is True
