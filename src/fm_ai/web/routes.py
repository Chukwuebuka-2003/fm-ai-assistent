from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")

PAGES = {
    "/": ("Dashboard", "Snapshot status and quick actions"),
    "/players": ("Players", "Search and inspect FM26 players"),
    "/staff": ("Staff", "Search staff and coaching-role ratings"),
    "/clubs": ("Clubs", "Club facilities, finances, and squads"),
    "/competitions": ("Competitions", "Browse loaded competitions"),
    "/assistant": ("AI Assistant", "Codex, Antigravity, and Copilot conversations"),
    "/tactic": ("Tactic", "Upload and inspect an FM26 tactic"),
    "/managed-club": ("Managed Club", "Detected human-managed club context"),
    "/shortlist": ("Shortlist", "Create an importable FMF player shortlist"),
    "/settings": ("Settings", "Local application and agent settings"),
}


def _register_pages() -> None:
    for path, (title, description) in PAGES.items():

        async def page(request: Request, title: str = title, description: str = description) -> HTMLResponse:
            return templates.TemplateResponse(
                request=request,
                name="page.html",
                context={"title": title, "description": description},
            )

        router.add_api_route(
            path,
            page,
            response_class=HTMLResponse,
            methods=["GET"],
            name=title.lower().replace(" ", "-"),
        )


_register_pages()
