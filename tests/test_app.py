from fastapi.testclient import TestClient

from fm_ai.app import create_app


def test_healthz_reports_ready(tmp_path):
    app = create_app(database_url=f"sqlite+aiosqlite:///{tmp_path / 'app.sqlite'}")

    with TestClient(app) as client:
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_application_exposes_all_required_pages(tmp_path):
    app = create_app(database_url=f"sqlite+aiosqlite:///{tmp_path / 'app.sqlite'}")
    paths = [
        "/",
        "/players",
        "/staff",
        "/clubs",
        "/competitions",
        "/assistant",
        "/tactic",
        "/managed-club",
        "/shortlist",
        "/settings",
    ]

    with TestClient(app) as client:
        responses = [client.get(path) for path in paths]

    assert all(response.status_code == 200 for response in responses)
    assert all("FM AI Assistent" in response.text for response in responses)
