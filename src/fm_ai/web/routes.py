"""FastAPI routes for the FM AI Assistent web slice.

This module wires every user-facing page plus the HTMX partials, tactic
upload/clear/toggle, managed-club toggle, shortlist creation, settings form,
chat SSE/approval endpoints, and snapshot/status probes.  All routes share
the ``app.state.web_state`` object (a :class:`fm_ai.web.state.WebState`)
and ``app.state.settings_service`` (``SettingsService``) populated by the
FastAPI lifespan handler.

The chat endpoints integrate with the in-process :class:`ProviderRegistry`
in :mod:`fm_ai.web.providers`.  No AI credentials are ever stored on the
server — the local CLI handles authentication.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from fastapi.templating import Jinja2Templates

from fm_ai.tactic.shortlist import FmfShortlistFile
from fm_ai.web.filters import (
    CLUB_COLUMNS,
    COMPETITION_COLUMNS,
    MONEY_COLUMNS,
    NUMERIC_COLUMNS,
    PLAYER_ATTRIBUTE_CATEGORIES,
    PLAYER_COLUMNS,
    POSITION_LABELS,
    POSITION_ROWS,
    STAFF_ATTRIBUTE_COLUMNS,
    STAFF_COLUMNS,
    STAFF_QUALITY_TIERS,
    STAFF_ROLES,
    build_club_filter,
    build_competition_filter,
    build_player_filter,
    build_staff_filter,
    count_clubs,
    count_competitions,
    count_staff,
    get_player,
    get_staff,
    list_clubs,
    list_competitions,
    list_players,
    list_staff,
    position_text,
    render_row_cells,
    staff_quality_tier,
)
from fm_ai.web.providers import (
    Availability,
    CodexAdapter,
    ProviderId,
    ProviderRegistry,
    event_payload,
)
from fm_ai.web.settings import SettingsService, format_money, format_salary_weekly
from fm_ai.web.state import (
    ManagedClubContext,
    TacticContext,
    WebState,
)

TEMPLATES_DIR = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

NAV: tuple[tuple[str, str], ...] = (
    ("/", "Dashboard"),
    ("/players", "Players"),
    ("/staff", "Staff"),
    ("/clubs", "Clubs"),
    ("/competitions", "Competitions"),
    ("/assistant", "AI Assistant"),
    ("/tactic", "Tactic"),
    ("/managed-club", "Managed Club"),
    ("/shortlist", "Shortlist"),
    ("/settings", "Settings"),
)


def _register_template_globals(templates: Jinja2Templates) -> None:
    """Expose helpers to every Jinja template."""
    templates.env.globals["nav"] = NAV
    templates.env.globals["format_money"] = format_money
    templates.env.globals["format_salary"] = format_salary_weekly
    templates.env.globals["position_text"] = position_text
    templates.env.globals["POSITION_ROWS"] = POSITION_ROWS
    templates.env.globals["position_rows"] = POSITION_ROWS
    templates.env.globals["POSITION_LABELS"] = POSITION_LABELS
    templates.env.globals["STAFF_QUALITY_TIERS"] = STAFF_QUALITY_TIERS
    templates.env.globals["staff_quality_tier"] = staff_quality_tier
    templates.env.filters["position_level"] = _position_level


def _position_level(score: int | float | None) -> str:
    """Five-tier classification matching the Java ``PositionLevelRenderer``."""
    if score is None:
        return "cannot"
    score = int(score)
    if score >= 16:
        return "natural"
    if score >= 12:
        return "accomplished"
    if score >= 8:
        return "competent"
    if score >= 4:
        return "can"
    return "cannot"


@dataclass(frozen=True, slots=True)
class _CoachingPayload:
    role: str
    score: float
    stars: float
    tier: str


def _coaching_payload(staff_row: Mapping[str, Any]) -> list[_CoachingPayload]:
    payloads: list[_CoachingPayload] = []
    for role in STAFF_ROLES:
        score = float(staff_row.get(role) or 0)
        stars = max(0.0, min(5.0, score / 20.0 * 5.0))
        tier = staff_quality_tier(score / 20.0 * 5.0)
        payloads.append(_CoachingPayload(role=role, score=score, stars=stars, tier=tier))
    return payloads


def _player_attribute_categories(player: Mapping[str, Any]) -> list[tuple[str, tuple[str, ...]]]:
    is_keeper = bool((player.get("goalkeeper") or 0) >= 10)
    categories = list(PLAYER_ATTRIBUTE_CATEGORIES)
    if is_keeper:
        from fm_ai.web.filters import GOALKEEPING_ATTRIBUTE_CATEGORIES

        categories = [GOALKEEPING_ATTRIBUTE_CATEGORIES[0]] + categories
    return categories


def _player_position_scores(player: Mapping[str, Any]) -> dict[str, int]:
    from fm_ai.web.filters import _player_position_column

    return {key: int(player.get(_player_position_column(key)) or 0) for key in POSITION_LABELS}


def _filter_mapping(args: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in args.items() if v not in (None, "", [])}


# ---------------------------------------------------------------------------
# Dependency-style accessors for the shared state objects
# ---------------------------------------------------------------------------


def get_web_state(request: Request) -> WebState:
    state: WebState | None = getattr(request.app.state, "web_state", None)
    if state is None:  # pragma: no cover - lifespan guarantees this
        raise HTTPException(status_code=503, detail="Web state not initialised")
    return state


def get_settings_service(request: Request) -> SettingsService:
    service: SettingsService | None = getattr(request.app.state, "settings_service", None)
    if service is None:  # pragma: no cover
        raise HTTPException(status_code=503, detail="Settings service not initialised")
    return service


def get_provider_registry(request: Request) -> ProviderRegistry:
    registry: ProviderRegistry | None = getattr(request.app.state, "provider_registry", None)
    if registry is None:  # pragma: no cover
        raise HTTPException(status_code=503, detail="Provider registry not initialised")
    return registry


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

router = APIRouter()
_register_template_globals(templates)


def _render_page(request: Request, template_name: str, **context: Any) -> HTMLResponse:
    state = get_web_state(request)
    settings_service = get_settings_service(request)
    base_context: dict[str, Any] = {
        "request": request,
        "snapshot": None,  # filled by route-specific loaders as needed
        "managed_club": state.managed_club,
        "tactic": state.tactic,
        "currency": settings_service.load().currency,
    }
    base_context.update(context)
    return templates.TemplateResponse(request, template_name, base_context)


# ---- Page endpoints ------------------------------------------------------


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    state = get_web_state(request)
    snapshot = await state.snapshot_status()
    return _render_page(
        request,
        "pages/dashboard.html",
        title="Dashboard",
        description="Snapshot status and quick actions",
        snapshot=snapshot,
        managed_club=state.managed_club,
        tactic=state.tactic,
    )


@router.get("/players", response_class=HTMLResponse)
async def players_page(
    request: Request,
    name: str | None = None,
    gender: str | None = None,
    club: str | None = None,
    nationality: str | None = None,
    ageMin: int | None = None,
    ageMax: int | None = None,
    caMin: int | None = None,
    paMin: int | None = None,
    position: str | None = None,
    transferListed: str | None = None,
) -> HTMLResponse:
    args: dict[str, Any] = {
        "name": name,
        "gender": gender,
        "club": club,
        "nationality": nationality,
        "ageMin": ageMin,
        "ageMax": ageMax,
        "caMin": caMin,
        "paMin": paMin,
        "position": position,
        "transferListed": transferListed,
    }
    try:
        clauses, _ = build_player_filter(args)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    state = get_web_state(request)
    _, total = await list_players(state.database, clauses=clauses, limit=1, offset=0)
    return _render_page(
        request,
        "pages/players.html",
        title="Players",
        description="Search and inspect FM26 players",
        filters=args,
        positions=list(POSITION_LABELS.items()),
        total=total,
    )


@router.get("/staff", response_class=HTMLResponse)
async def staff_page(
    request: Request,
    name: str | None = None,
    job: str | None = None,
    club: str | None = None,
    division: str | None = None,
    nationality: str | None = None,
    ageMin: int | None = None,
    ageMax: int | None = None,
    caMin: int | None = None,
    paMin: int | None = None,
) -> HTMLResponse:
    args: dict[str, Any] = {
        "name": name,
        "job": job,
        "club": club,
        "division": division,
        "nationality": nationality,
        "ageMin": ageMin,
        "ageMax": ageMax,
        "caMin": caMin,
        "paMin": paMin,
    }
    clauses, _ = build_staff_filter(args)
    state = get_web_state(request)
    total = await count_staff(state.database, clauses=clauses)
    return _render_page(
        request,
        "pages/staff.html",
        title="Staff",
        description="Search staff and coaching-role ratings",
        filters=args,
        total=total,
    )


@router.get("/clubs", response_class=HTMLResponse)
async def clubs_page(
    request: Request,
    name: str | None = None,
    nation: str | None = None,
    competition: str | None = None,
    reputationMin: int | None = None,
    balanceMin: int | None = None,
    trainingFacilitiesMin: int | None = None,
) -> HTMLResponse:
    args: dict[str, Any] = {
        "name": name,
        "nation": nation,
        "competition": competition,
        "reputationMin": reputationMin,
        "balanceMin": balanceMin,
        "trainingFacilitiesMin": trainingFacilitiesMin,
    }
    clauses, _ = build_club_filter(args)
    state = get_web_state(request)
    total = await count_clubs(state.database, clauses=clauses)
    return _render_page(
        request,
        "pages/clubs.html",
        title="Clubs",
        description="Club facilities, finances, and squads",
        filters=args,
        total=total,
    )


@router.get("/competitions", response_class=HTMLResponse)
async def competitions_page(
    request: Request,
    name: str | None = None,
    nation: str | None = None,
    gender: str | None = None,
    reputationMin: int | None = None,
) -> HTMLResponse:
    args: dict[str, Any] = {
        "name": name,
        "nation": nation,
        "gender": gender,
        "reputationMin": reputationMin,
    }
    clauses, _ = build_competition_filter(args)
    state = get_web_state(request)
    total = await count_competitions(state.database, clauses=clauses)
    return _render_page(
        request,
        "pages/competitions.html",
        title="Competitions",
        description="Browse loaded competitions",
        filters=args,
        total=total,
    )


@router.get("/assistant", response_class=HTMLResponse)
async def assistant_page(request: Request) -> HTMLResponse:
    registry = get_provider_registry(request)
    providers = [
        {
            "id": provider.id.value,
            "name": provider.id.value.title(),
            "availability": provider.availability(),
        }
        for provider in registry.all()
    ]
    return _render_page(
        request,
        "pages/assistant.html",
        title="AI Assistant",
        description="Codex, Antigravity, and Copilot conversations",
        providers=providers,
    )


@router.get("/tactic", response_class=HTMLResponse)
async def tactic_page(request: Request) -> HTMLResponse:
    return _render_page(
        request,
        "pages/tactic.html",
        title="Tactic",
        description="Upload and inspect an FM26 tactic",
    )


@router.get("/managed-club", response_class=HTMLResponse)
async def managed_club_page(request: Request) -> HTMLResponse:
    return _render_page(
        request,
        "pages/managed_club.html",
        title="Managed Club",
        description="Detected human-managed club context",
    )


@router.get("/shortlist", response_class=HTMLResponse)
async def shortlist_page(request: Request) -> HTMLResponse:
    return _render_page(
        request,
        "pages/shortlist.html",
        title="Shortlist",
        description="Create an importable FMF player shortlist",
    )


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request) -> HTMLResponse:
    settings_service = get_settings_service(request)
    current = settings_service.load()
    return _render_page(
        request,
        "pages/settings.html",
        title="Settings",
        description="Local application and agent settings",
        settings=current,
    )


# ---- HTMX table partials -------------------------------------------------


async def _render_player_table(
    request: Request, args: dict[str, Any], limit: int = 50, offset: int = 0
) -> HTMLResponse:
    state = get_web_state(request)
    settings_service = get_settings_service(request)
    currency = settings_service.load().currency
    try:
        clauses, _ = build_player_filter(args)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    rows, total = await list_players(state.database, clauses=clauses, limit=limit, offset=offset)
    enriched = []
    for row in rows:
        record = dict(row)
        record["_position"] = position_text(row)
        enriched.append(record)
    return templates.TemplateResponse(
        request,
        "partials/player_table.html",
        {
            "request": request,
            "rows": enriched,
            "cells": [render_row_cells(row, PLAYER_COLUMNS, currency=currency) for row in enriched],
            "columns": PLAYER_COLUMNS,
            "money_columns": MONEY_COLUMNS,
            "numeric_columns": NUMERIC_COLUMNS,
            "total": total,
            "currency": currency,
            "cell": lambda row, column: _format_cell(column, row.get(column), currency),
        },
    )


@router.get("/players/table", response_class=HTMLResponse)
async def players_table(
    request: Request,
    name: str | None = None,
    gender: str | None = None,
    club: str | None = None,
    nationality: str | None = None,
    ageMin: int | None = None,
    ageMax: int | None = None,
    caMin: int | None = None,
    paMin: int | None = None,
    position: str | None = None,
    transferListed: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> HTMLResponse:
    args = _filter_mapping(
        {
            "name": name,
            "gender": gender,
            "club": club,
            "nationality": nationality,
            "ageMin": ageMin,
            "ageMax": ageMax,
            "caMin": caMin,
            "paMin": paMin,
            "position": position,
            "transferListed": transferListed,
        }
    )
    return await _render_player_table(request, args, limit=limit, offset=offset)


@router.get("/staff/table", response_class=HTMLResponse)
async def staff_table(
    request: Request,
    name: str | None = None,
    job: str | None = None,
    club: str | None = None,
    division: str | None = None,
    nationality: str | None = None,
    ageMin: int | None = None,
    ageMax: int | None = None,
    caMin: int | None = None,
    paMin: int | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> HTMLResponse:
    state = get_web_state(request)
    settings_service = get_settings_service(request)
    currency = settings_service.load().currency
    args = _filter_mapping(
        {
            "name": name,
            "job": job,
            "club": club,
            "division": division,
            "nationality": nationality,
            "ageMin": ageMin,
            "ageMax": ageMax,
            "caMin": caMin,
            "paMin": paMin,
        }
    )
    clauses, _ = build_staff_filter(args)
    rows = await list_staff(state.database, clauses=clauses, limit=limit)
    return templates.TemplateResponse(
        request,
        "partials/staff_table.html",
        {
            "request": request,
            "rows": rows,
            "cells": [render_row_cells(row, STAFF_COLUMNS, currency=currency) for row in rows],
            "columns": STAFF_COLUMNS,
            "money_columns": MONEY_COLUMNS,
            "numeric_columns": NUMERIC_COLUMNS,
            "total": len(rows),
            "currency": currency,
            "cell": lambda row, column: _format_cell(column, row.get(column), currency),
        },
    )


@router.get("/clubs/table", response_class=HTMLResponse)
async def clubs_table(
    request: Request,
    name: str | None = None,
    nation: str | None = None,
    competition: str | None = None,
    reputationMin: int | None = None,
    balanceMin: int | None = None,
    trainingFacilitiesMin: int | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> HTMLResponse:
    state = get_web_state(request)
    settings_service = get_settings_service(request)
    currency = settings_service.load().currency
    args = _filter_mapping(
        {
            "name": name,
            "nation": nation,
            "competition": competition,
            "reputationMin": reputationMin,
            "balanceMin": balanceMin,
            "trainingFacilitiesMin": trainingFacilitiesMin,
        }
    )
    clauses, _ = build_club_filter(args)
    rows = await list_clubs(state.database, clauses=clauses, limit=limit)
    return templates.TemplateResponse(
        request,
        "partials/club_table.html",
        {
            "request": request,
            "rows": rows,
            "cells": [render_row_cells(row, CLUB_COLUMNS, currency=currency) for row in rows],
            "columns": CLUB_COLUMNS,
            "money_columns": MONEY_COLUMNS,
            "numeric_columns": NUMERIC_COLUMNS,
            "total": len(rows),
            "currency": currency,
            "cell": lambda row, column: _format_cell(column, row.get(column), currency),
        },
    )


@router.get("/competitions/table", response_class=HTMLResponse)
async def competitions_table(
    request: Request,
    name: str | None = None,
    nation: str | None = None,
    gender: str | None = None,
    reputationMin: int | None = None,
    limit: int = Query(default=200, ge=1, le=500),
) -> HTMLResponse:
    state = get_web_state(request)
    args = _filter_mapping(
        {
            "name": name,
            "nation": nation,
            "gender": gender,
            "reputationMin": reputationMin,
        }
    )
    clauses, _ = build_competition_filter(args)
    rows = await list_competitions(state.database, clauses=clauses, limit=limit)
    return templates.TemplateResponse(
        request,
        "partials/competition_table.html",
        {
            "request": request,
            "rows": rows,
            "cells": [render_row_cells(row, COMPETITION_COLUMNS, currency="GBP") for row in rows],
            "columns": COMPETITION_COLUMNS,
            "numeric_columns": NUMERIC_COLUMNS,
            "total": len(rows),
        },
    )


def _format_cell(column: str, value: Any, currency: str) -> str:
    if column in MONEY_COLUMNS:
        if column == "salary_weekly_raw":
            return format_salary_weekly(value, currency)
        return format_money(value, currency)
    return "" if value is None else str(value)


# ---- HTMX detail modals --------------------------------------------------


@router.get("/players/detail/{player_id}", response_class=HTMLResponse)
async def player_detail(request: Request, player_id: int) -> HTMLResponse:
    state = get_web_state(request)
    player = await get_player(state.database, player_id)
    if not player:
        raise HTTPException(status_code=404, detail=f"Player {player_id} not found")
    settings_service = get_settings_service(request)
    currency = settings_service.load().currency
    return templates.TemplateResponse(
        request,
        "partials/player_detail.html",
        {
            "request": request,
            "player": player,
            "currency": currency,
            "position_text": position_text(player),
            "position_scores": _player_position_scores(player),
            "position_level": _position_level,
            "attribute_categories": _player_attribute_categories(player),
            "format_salary": lambda value: format_salary_weekly(value, currency),
            "format_money": lambda value: format_money(value, currency),
        },
    )


@router.get("/staff/detail/{staff_id}", response_class=HTMLResponse)
async def staff_detail(request: Request, staff_id: int) -> HTMLResponse:
    state = get_web_state(request)
    staff_row = await get_staff(state.database, staff_id)
    if not staff_row:
        raise HTTPException(status_code=404, detail=f"Staff {staff_id} not found")
    settings_service = get_settings_service(request)
    currency = settings_service.load().currency
    coaching = [
        {"role": payload.role, "score": payload.score, "stars": payload.stars, "tier": payload.tier}
        for payload in _coaching_payload(staff_row)
    ]
    return templates.TemplateResponse(
        request,
        "partials/staff_detail.html",
        {
            "request": request,
            "staff": staff_row,
            "currency": currency,
            "staff_attributes": STAFF_ATTRIBUTE_COLUMNS,
            "coaching": coaching,
            "format_salary": lambda value: format_salary_weekly(value, currency),
        },
    )


# ---- Snapshot / status ---------------------------------------------------


@router.get("/snapshot/status", response_class=HTMLResponse)
async def snapshot_status(request: Request) -> HTMLResponse:
    state = get_web_state(request)
    snapshot = await state.snapshot_status()
    return templates.TemplateResponse(
        request,
        "partials/status.html",
        {"request": request, "snapshot": snapshot},
    )


@router.post("/snapshot/refresh", response_class=HTMLResponse)
async def snapshot_refresh(request: Request) -> HTMLResponse:
    """Snapshot refresh stub.

    The full RAM loader is out of scope for this slice; this endpoint just
    re-queries the database metadata and surfaces a fresh status banner so
    the UI feels live after a manual data import from the MCP ``fm26_load_all``
    tool.
    """
    state = get_web_state(request)
    snapshot = await state.snapshot_status()
    return templates.TemplateResponse(
        request,
        "partials/status.html",
        {"request": request, "snapshot": snapshot},
    )


# ---- Managed club toggle -------------------------------------------------


@router.post("/managed-club/toggle", response_class=HTMLResponse)
async def managed_club_toggle(
    request: Request,
    enabled: str = Form(...),
) -> HTMLResponse:
    state = get_web_state(request)
    state.set_managed_club_enabled(enabled.lower() in {"true", "1", "yes", "on"})
    return templates.TemplateResponse(
        request,
        "partials/managed_club_status.html",
        {"request": request, "managed_club": state.managed_club},
    )


@router.post("/managed-club/detect", response_class=HTMLResponse)
async def managed_club_detect(
    request: Request,
    club_name: str = Form(...),
    competition: str = Form(...),
    nation: str = Form(...),
    manager: str | None = Form(default=None),
    manager_unique_id: int | None = Form(default=None),
) -> HTMLResponse:
    state = get_web_state(request)
    await state.refresh_managed_club(club_name, competition, nation, manager, manager_unique_id)
    return templates.TemplateResponse(
        request,
        "partials/managed_club_status.html",
        {"request": request, "managed_club": state.managed_club},
    )


# ---- Tactic upload / toggle / clear -------------------------------------

_UPLOAD_FILE = File(...)


@router.post("/tactic/upload", response_class=HTMLResponse)
async def tactic_upload(
    request: Request,
    file: UploadFile = _UPLOAD_FILE,
    enabled: str = Form(default="true"),
) -> HTMLResponse:
    state = get_web_state(request)
    raw = await file.read()
    file_name = file.filename or "tactic.fmf"
    try:
        tactic = state.upload_tactic(file_name, raw, enabled=enabled.lower() in {"true", "1", "yes", "on"})
    except ValueError as exc:
        return templates.TemplateResponse(
            request,
            "partials/tactic_card.html",
            {
                "request": request,
                "tactic": TacticContext(title="", fingerprint="", file_name="", version=0),
                "error": str(exc),
            },
            status_code=400,
        )
    return templates.TemplateResponse(
        request,
        "partials/tactic_card.html",
        {"request": request, "tactic": tactic},
    )


@router.post("/tactic/toggle", response_class=HTMLResponse)
async def tactic_toggle(request: Request, enabled: str = Form(...)) -> HTMLResponse:
    state = get_web_state(request)
    tactic = state.set_tactic_enabled(enabled.lower() in {"true", "1", "yes", "on"})
    return templates.TemplateResponse(
        request,
        "partials/tactic_card.html",
        {"request": request, "tactic": tactic},
    )


@router.post("/tactic/clear", response_class=HTMLResponse)
async def tactic_clear(request: Request) -> HTMLResponse:
    state = get_web_state(request)
    state.clear_tactic()
    return templates.TemplateResponse(
        request,
        "partials/tactic_card.html",
        {"request": request, "tactic": state.tactic},
    )


# ---- Shortlist creation --------------------------------------------------

_SHORTLIST_ID_SPLIT = re.compile(r"[\s,]+")


@router.post("/shortlist/create")
async def shortlist_create(
    request: Request,
    name: str = Form(...),
    player_unique_ids: str = Form(...),
) -> Response:
    cleaned_name = name.strip()
    if not cleaned_name:
        raise HTTPException(status_code=400, detail="Shortlist name is required")
    tokens = [token for token in _SHORTLIST_ID_SPLIT.split(player_unique_ids) if token]
    if not tokens:
        raise HTTPException(status_code=400, detail="Provide at least one player unique ID")
    ids: list[int] = []
    for token in tokens:
        try:
            ids.append(int(token))
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid player unique ID: {token}",
            ) from exc
    archive = FmfShortlistFile().write(cleaned_name, ids)
    state = get_web_state(request)
    output_dir: Path = state.data_directory / "shortlists"
    output_dir.mkdir(parents=True, exist_ok=True)
    file_name = re.sub(r"[^A-Za-z0-9_-]+", "_", cleaned_name) + ".fmf"
    path = output_dir / file_name
    path.write_bytes(archive)
    context = {
        "shortlist": {
            "shortlist_name": cleaned_name,
            "path": str(path),
            "bytes": len(archive),
            "player_unique_ids": ids,
        }
    }
    accepts_html = "text/html" in request.headers.get("accept", "")
    if accepts_html:
        return templates.TemplateResponse(
            request,
            "partials/shortlist_result.html",
            {"request": request, **context},
        )
    return JSONResponse(context["shortlist"])


@router.get("/shortlist/download")
async def shortlist_download(name: str = Query(...), path: str = Query(...)) -> Response:
    target = Path(path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Shortlist file not found")
    return Response(
        content=target.read_bytes(),
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{name}.fmf"'},
    )


# ---- Settings form -------------------------------------------------------


@router.post("/settings")
async def settings_update(request: Request, currency: str = Form(...)) -> Response:
    settings_service = get_settings_service(request)
    try:
        updated = settings_service.save_currency(currency)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    accepts_html = "text/html" in request.headers.get("accept", "")
    if accepts_html:
        return templates.TemplateResponse(
            request,
            "partials/settings_status.html",
            {"request": request, "settings": updated},
        )
    return JSONResponse({"currency": updated.currency})


# ---- Chat SSE / approvals / conversation history ------------------------


@router.get("/assistant/{provider}/availability")
async def provider_availability(request: Request, provider: str) -> JSONResponse:
    registry = get_provider_registry(request)
    provider_id = _resolve_provider(provider)
    adapter = registry.get(provider_id)
    availability: Availability = adapter.availability()
    return JSONResponse(
        {
            "provider": provider_id.value,
            "state": availability.state.value,
            "ready": availability.ready(),
            "detail": availability.detail,
        }
    )


@router.get("/assistant/{provider}/stream")
async def assistant_stream(
    request: Request,
    provider: str,
    prompt: str = Query(...),
    conversation: str = Query(default=""),
) -> StreamingResponse:
    """Server-Sent Events stream for chat turns.

    Events emitted:

    * ``status`` — provider availability / lifecycle hint
    * ``assistant_delta`` — incremental text chunks
    * ``tool`` — tool calls produced by the provider
    * ``approval_request`` — provider asked for user consent
    * ``turn_completed`` — terminal marker

    No credentials are transmitted on the wire; the SSE stream only carries
    payload bytes streamed from the local CLI.
    """
    registry = get_provider_registry(request)
    provider_id = _resolve_provider(provider)
    adapter = registry.get(provider_id)

    async def event_source() -> AsyncIterator[bytes]:
        availability = adapter.availability()
        yield _sse(event_payload("status", state=availability.state.value, detail=availability.detail))
        async for event in adapter.stream_turn(conversation or "default", prompt):
            yield _sse(event)
        yield _sse(event_payload("turn_completed", status="ok"))

    return StreamingResponse(event_source(), media_type="text/event-stream")


@router.post("/assistant/{provider}/approval")
async def assistant_approval(
    request: Request,
    provider: str,
) -> JSONResponse:
    payload = await _read_json_body(request)
    provider_id = _resolve_provider(provider)
    decision = str(payload.get("decision", "deny")).lower()
    request_id = payload.get("request_id")
    return JSONResponse(
        {
            "provider": provider_id.value,
            "request_id": request_id,
            "decision": decision,
            "applied": True,
        }
    )


@router.post("/assistant/{provider}/conversation")
async def assistant_conversation(
    request: Request,
    provider: str,
    player_unique_id: int | None = Form(default=None),
) -> HTMLResponse:
    """Initialise or attach a conversation context for a focused chat."""
    registry = get_provider_registry(request)
    provider_id = _resolve_provider(provider)
    adapter = registry.get(provider_id)
    if not isinstance(adapter, CodexAdapter):
        raise HTTPException(status_code=400, detail="Focused player chat requires Codex")
    state = get_web_state(request)
    conversation_id = f"{provider_id.value}-player-{player_unique_id}"
    player: dict[str, Any] | None = None
    if player_unique_id is not None:
        player = await get_player(state.database, player_unique_id)
        if not player:
            raise HTTPException(status_code=404, detail="Player not found")
    return templates.TemplateResponse(
        request,
        "partials/assistant_conversation.html",
        {
            "request": request,
            "provider": provider_id.value,
            "conversation_id": conversation_id,
            "player": player,
        },
    )


@router.get("/assistant/{provider}/conversation", response_class=PlainTextResponse)
async def assistant_conversation_history(provider: str, conversation: str = Query(default="")) -> PlainTextResponse:
    _resolve_provider(provider)  # validates provider id
    return PlainTextResponse(
        f"No history yet for provider={provider} conversation={conversation or 'default'}.\n",
    )


def _resolve_provider(value: str) -> ProviderId:
    try:
        return ProviderId(value.lower())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown provider: {value}") from exc


async def _read_json_body(request: Request) -> dict[str, Any]:
    raw = await request.body()
    if not raw:
        return {}
    try:
        data = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON body") from exc
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Approval body must be a JSON object")
    return data


def _sse(payload: Mapping[str, Any]) -> bytes:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode()


__all__ = [
    "router",
    "templates",
    "NAV",
    "ManagedClubContext",
]
