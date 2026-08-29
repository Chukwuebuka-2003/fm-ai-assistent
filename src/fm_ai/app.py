"""FastAPI application factory for the FM AI Assistent Python rewrite.

Wires the SQL snapshot database, MCP backend, web router and chat provider
registry into a single ASGI application.  Lifespan management initialises
the database schema, restores any persisted tactic from disk, and registers
the in-process provider adapters used by the chat SSE endpoints.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from fm_ai.config import Settings
from fm_ai.db.store import Database
from fm_ai.mcp.backend import SQLiteToolBackend
from fm_ai.mcp.contract import apply_java_contract
from fm_ai.mcp.server import create_mcp_server
from fm_ai.web.providers import ProviderRegistry
from fm_ai.web.routes import router as web_router
from fm_ai.web.settings import SettingsService
from fm_ai.web.state import WebState

STATIC_DIR = Path(__file__).parent / "web" / "static"


def create_app(database_url: str | None = None, data_directory: Path | None = None) -> FastAPI:
    settings = Settings(database_url=database_url) if database_url else Settings()
    if data_directory is not None:
        settings.data_directory = data_directory
    database = Database(settings.database_url)
    web_state = WebState(database, settings.data_directory)
    backend = SQLiteToolBackend(database, settings.data_directory, web_state=web_state)
    mcp = create_mcp_server(backend)
    apply_java_contract(mcp)
    mcp_app = mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.data_directory.mkdir(parents=True, exist_ok=True)
        await database.initialize()
        web_state.restore_tactic()
        settings_service = SettingsService(settings.data_directory / "fm-ai-assistent.properties")
        app.state.settings = settings
        app.state.database = database
        app.state.web_state = web_state
        app.state.settings_service = settings_service
        app.state.provider_registry = ProviderRegistry()
        async with mcp_app.router.lifespan_context(mcp_app):
            yield
        await database.close()

    app = FastAPI(title="FM AI Assistent", version="2.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.database = database
    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(web_router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.mount("/", mcp_app)
    return app


__all__ = ["create_app"]
