"""FM26 snapshot reference — port of ``SnapshotStatusService.reference``.

The snapshot reference is injected into every MCP tool response. The Java
service uses a real ``ProcessMemoryReader`` to derive freshness; in the
Python port we surface the cached metadata recorded at load time and provide
``status(probeLive)`` / ``refresh()`` shims that match the return-shape
contract documented in the master delegation summary.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

DEFAULT_STALE_REASONS: tuple[str, ...] = ("no_loaded_snapshot",)

DEFAULT_FRESHNESS: tuple[str, ...] = (
    "loaded",
    "stale",
    "live",
    "missing",
)


@dataclass
class SnapshotStatus:
    """Mutable status block produced by ``status(probeLive)``.

    Mirrors the keys enumerated for ``fm26_get_data_status`` in the master
    delegation summary. Optional fields (``live_probe``, ``live_game_date``,
    ``fm_process_running``) are populated only when ``probeLive=True``.
    """

    snapshot_id: str | None = None
    game_date: str | None = None
    loaded_at: str | None = None
    career_key: str | None = None
    state: str = "missing"
    stale: bool = True
    freshness: str = "missing"
    stale_reasons: list[str] = field(default_factory=lambda: list(DEFAULT_STALE_REASONS))
    fm_pid: int | None = None
    fm_build: str | None = None
    players: int = 0
    staff: int = 0
    clubs: int = 0
    competitions: int = 0
    managed_club: str | None = None
    managed_club_state: str | None = None
    tactic: str | None = None
    tactic_version: int | None = None
    tactic_fingerprint: str | None = None
    tactic_definition: dict[str, Any] | None = None
    live_probe: bool | None = None
    live_game_date: str | None = None
    fm_process_running: bool | None = None

    def to_map(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "snapshot_id": self.snapshot_id,
            "game_date": self.game_date,
            "loaded_at": self.loaded_at,
            "career_key": self.career_key,
            "state": self.state,
            "stale": self.stale,
            "freshness": self.freshness,
            "stale_reasons": list(self.stale_reasons),
            "fm_pid": self.fm_pid,
            "fm_build": self.fm_build,
            "players": self.players,
            "staff": self.staff,
            "clubs": self.clubs,
            "competitions": self.competitions,
            "managed_club": self.managed_club,
            "managed_club_state": self.managed_club_state,
            "tactic": self.tactic,
            "tactic_version": self.tactic_version,
            "tactic_fingerprint": self.tactic_fingerprint,
            "tactic_definition": self.tactic_definition,
        }
        if self.live_probe is not None:
            out["live_probe"] = self.live_probe
        if self.live_game_date is not None:
            out["live_game_date"] = self.live_game_date
        if self.fm_process_running is not None:
            out["fm_process_running"] = self.fm_process_running
        return out


def reference(metadata: Mapping[str, str] | None) -> dict[str, Any]:
    """Build a compact snapshot reference block for tool responses."""
    if not metadata:
        return SnapshotStatus().to_map()
    status = SnapshotStatus(
        snapshot_id=metadata.get("snapshot_id"),
        game_date=metadata.get("game_date"),
        loaded_at=metadata.get("loaded_at"),
        career_key=metadata.get("career_key"),
        state="loaded",
        stale=False,
        freshness="loaded",
        stale_reasons=[],
        fm_pid=_optional_int(metadata.get("fm_pid")),
        fm_build=metadata.get("fm_build"),
        players=_optional_int(metadata.get("players_count")) or 0,
        staff=_optional_int(metadata.get("staff_count")) or 0,
        clubs=_optional_int(metadata.get("clubs_count")) or 0,
        competitions=_optional_int(metadata.get("competitions_count")) or 0,
    )
    return status.to_map()


def _optional_int(raw: str | None) -> int | None:
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def status(metadata: Mapping[str, str] | None, probe_live: bool = True) -> dict[str, Any]:
    """Build the full snapshot status block returned by ``fm26_get_data_status``."""
    block = reference(metadata)
    block["live_probe_requested"] = probe_live
    return block


def refreshed(metadata: Mapping[str, str] | None, snapshot: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Build the ``fm26_refresh_data`` response, attaching the reference block."""
    base = reference(metadata)
    block = {
        "refreshed": bool(metadata),
        "pid": base.get("fm_pid"),
        "game_date": base.get("game_date"),
        "players": base.get("players", 0),
        "staff": base.get("staff", 0),
        "clubs": base.get("clubs", 0),
        "competitions": base.get("competitions", 0),
        "snapshot": snapshot if snapshot is not None else base,
    }
    if not metadata:
        block["reason"] = "FM26 process reader is not attached"
    return block


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


__all__ = [
    "DEFAULT_FRESHNESS",
    "DEFAULT_STALE_REASONS",
    "SnapshotStatus",
    "now_iso",
    "reference",
    "refreshed",
    "status",
]
