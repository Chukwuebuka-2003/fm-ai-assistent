"""Managed club and tactic context services for the web slice.

This module is the lightweight Python equivalent of the Java
``ManagedClubContextService`` and ``TacticContextService``.  It exposes the
state needed by the UI, without touching FM26 process memory — the data is
populated by ``DatabaseLoadAllService.loadAll`` (or its Python equivalent) and
queried by both the web routes and the MCP backend.

The Python port keeps the FM26 snapshot purely in the SQLite database that
``fm_ai.db.store.Database`` already manages.  No external API key or secret is
ever stored here; the providers (Codex, Antigravity, Copilot) are configured
via the ``app.codex.*`` / ``app.ai.antigravity.*`` / ``app.ai.copilot.*`` keys
on the user's own machine.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fm_ai.db.store import Database

MANAGED_CLUB_TABLE = "managed_club_context"


@dataclass(frozen=True, slots=True)
class ManagedClubContext:
    """In-memory mirror of the human-managed club detected from FM26 RAM."""

    club_name: str | None
    competition: str | None
    nation: str | None
    manager_name: str | None
    career_key: str | None
    include_in_chats: bool = True
    state: str = "available"  # "available" | "unavailable" | "loading"
    message: str | None = None

    def available(self) -> bool:
        return self.state == "available" and bool(self.club_name)


@dataclass(frozen=True, slots=True)
class TacticContext:
    """Active FM26 tactic uploaded by the user."""

    title: str
    fingerprint: str
    file_name: str
    version: int
    warnings: tuple[str, ...] = field(default_factory=tuple)
    definition: Mapping[str, Any] | None = None
    enabled: bool = True

    @property
    def active(self) -> bool:
        return self.enabled and bool(self.title)


@dataclass(frozen=True, slots=True)
class SnapshotStatus:
    snapshot_id: str | None
    game_date: str | None
    loaded_at: str | None
    players: int = 0
    staff: int = 0
    clubs: int = 0
    competitions: int = 0
    fm_pid: int | None = None
    managed_club: str | None = None
    tactic_title: str | None = None
    tactic_fingerprint: str | None = None
    freshness: str = "unverified"  # verified_current | stale | unverified
    stale_reasons: tuple[str, ...] = field(default_factory=tuple)
    fm_process_running: bool = False

    @property
    def loaded(self) -> bool:
        return bool(self.snapshot_id)


class WebState:
    """Aggregates UI-driven state on top of the SQL snapshot."""

    def __init__(self, database: Database, data_directory: Path) -> None:
        self.database = database
        self.data_directory = data_directory
        self.managed_club = ManagedClubContext(
            club_name=None,
            competition=None,
            nation=None,
            manager_name=None,
            career_key=None,
        )
        self.tactic = TacticContext(
            title="",
            fingerprint="",
            file_name="",
            version=0,
        )
        self.settings_currency = "GBP"
        self.last_stale_reasons: tuple[str, ...] = ()

    # ------------------------------------------------------------------
    # Managed club
    # ------------------------------------------------------------------
    async def refresh_managed_club(
        self,
        club_name: str,
        competition: str,
        nation: str,
        manager: str | None,
        manager_unique_id: int | None = None,
    ) -> None:
        await self.database.fetch_one(
            "SELECT * FROM clubs WHERE LOWER(name)=LOWER(:name) LIMIT 1",
            {"name": club_name},
        )
        self.managed_club = ManagedClubContext(
            club_name=club_name,
            competition=competition,
            nation=nation,
            manager_name=manager,
            career_key=(
                f"{manager_unique_id}:{manager.lower().replace(' ', '-')}"
                if manager_unique_id is not None and manager
                else f"club:{club_name.lower()}"
            ),
            state="available",
        )

    def mark_managed_club_unavailable(self, message: str) -> None:
        self.managed_club = ManagedClubContext(
            club_name=None,
            competition=None,
            nation=None,
            manager_name=None,
            career_key=None,
            state="unavailable",
            message=message,
        )

    def set_managed_club_enabled(self, enabled: bool) -> None:
        self.managed_club = ManagedClubContext(
            club_name=self.managed_club.club_name,
            competition=self.managed_club.competition,
            nation=self.managed_club.nation,
            manager_name=self.managed_club.manager_name,
            career_key=self.managed_club.career_key,
            state=self.managed_club.state,
            message=self.managed_club.message,
            include_in_chats=enabled,
        )

    # ------------------------------------------------------------------
    # Tactic
    # ------------------------------------------------------------------
    def upload_tactic(self, file_name: str, raw: bytes, *, enabled: bool = True) -> TacticContext:
        if not file_name.lower().endswith(".fmf"):
            raise ValueError("Choose a Football Manager .fmf tactic file")
        if not raw:
            raise ValueError("The uploaded tactic file is empty")
        fingerprint = hashlib.sha256(raw).hexdigest()
        definition = _extract_tactic_definition(file_name, raw)
        warnings: list[str] = []
        title = (definition or {}).get("title") or file_name.removesuffix(".fmf")
        context = TacticContext(
            title=title,
            fingerprint=fingerprint,
            file_name=file_name,
            version=self.tactic.version + 1,
            warnings=tuple(warnings),
            definition=definition,
            enabled=enabled,
        )
        self.tactic = context
        self._persist_tactic()
        return context

    def set_tactic_enabled(self, enabled: bool) -> TacticContext:
        self.tactic = TacticContext(
            title=self.tactic.title,
            fingerprint=self.tactic.fingerprint,
            file_name=self.tactic.file_name,
            version=self.tactic.version,
            warnings=self.tactic.warnings,
            definition=self.tactic.definition,
            enabled=enabled,
        )
        self._persist_tactic()
        return self.tactic

    def clear_tactic(self) -> None:
        self.tactic = TacticContext(title="", fingerprint="", file_name="", version=0)

    def _persist_tactic(self) -> None:
        path = self.data_directory / "tactic.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "title": self.tactic.title,
                    "file_name": self.tactic.file_name,
                    "fingerprint": self.tactic.fingerprint,
                    "version": self.tactic.version,
                    "enabled": self.tactic.enabled,
                    "warnings": list(self.tactic.warnings),
                    "definition": self.tactic.definition,
                    "saved_at": datetime.now(UTC).isoformat(),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def restore_tactic(self) -> None:
        path = self.data_directory / "tactic.json"
        if not path.exists():
            return
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return
        self.tactic = TacticContext(
            title=str(payload.get("title", "")),
            fingerprint=str(payload.get("fingerprint", "")),
            file_name=str(payload.get("file_name", "")),
            version=int(payload.get("version", 0)),
            warnings=tuple(payload.get("warnings", [])),
            definition=payload.get("definition"),
            enabled=bool(payload.get("enabled", True)),
        )

    # ------------------------------------------------------------------
    # Snapshot
    # ------------------------------------------------------------------
    async def snapshot_status(self) -> SnapshotStatus:
        rows = await self.database.fetch_all("SELECT meta_key, meta_value FROM load_metadata")
        values = {row["meta_key"]: row["meta_value"] for row in rows}
        snapshot = SnapshotStatus(
            snapshot_id=values.get("snapshot_id"),
            game_date=values.get("game_date"),
            loaded_at=values.get("loaded_at"),
            players=int(values.get("players_count") or 0),
            staff=int(values.get("staff_count") or 0),
            clubs=int(values.get("clubs_count") or 0),
            competitions=int(values.get("competitions_count") or 0),
            fm_pid=int(values["fm_pid"]) if values.get("fm_pid") else None,
            managed_club=self.managed_club.club_name,
            tactic_title=self.tactic.title or None,
            tactic_fingerprint=self.tactic.fingerprint or None,
            freshness="unverified" if not values.get("snapshot_id") else "verified_current",
            stale_reasons=self.last_stale_reasons,
        )
        return snapshot


def _extract_tactic_definition(file_name: str, raw: bytes) -> dict[str, Any] | None:
    """Decode the same structured FM26 tactic consumed by MCP tools."""

    from fm_ai.tactic.definition import TacticDefinition
    from fm_ai.tactic.fmf_parser import FmfTacticParser

    try:
        decoded = FmfTacticParser().parse(raw).tactic
    except ValueError:
        return {
            "title": file_name.removesuffix(".fmf"),
            "slots": [],
            "size_bytes": len(raw),
        }
    definition = TacticDefinition.from_decoded(decoded).to_map()
    definition["title"] = decoded.name or file_name.removesuffix(".fmf")
    return definition


def rows_to_dicts(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]
