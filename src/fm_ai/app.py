from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from fm_ai.config import Settings
from fm_ai.db.store import Database
from fm_ai.mcp.backend import SQLiteToolBackend
from fm_ai.mcp.server import create_mcp_server
from fm_ai.web.routes import router as web_router


def create_app(database_url: str | None = None) -> FastAPI:
    settings = Settings(database_url=database_url) if database_url else Settings()
    database = Database(settings.database_url)
    backend = SQLiteToolBackend(database, settings.data_directory)
    mcp = create_mcp_server(backend)
    mcp_app = mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        settings.data_directory.mkdir(parents=True, exist_ok=True)
        await database.initialize()
        async with mcp_app.router.lifespan_context(mcp_app):
            yield
        await database.close()

    app = FastAPI(title="FM AI Assistent", version="2.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.database = database
    app.include_router(web_router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.mount("/", mcp_app)
    return app
