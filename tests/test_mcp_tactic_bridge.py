from pathlib import Path

from fastapi.testclient import TestClient

from fm_ai.app import create_app

FIXTURE = Path(__file__).parent / "fixtures" / "golden" / "java_tactic.fmf"


def test_uploaded_tactic_is_available_to_mcp_lineup_optimizer(tmp_path: Path) -> None:
    app = create_app(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'app.sqlite'}",
        data_directory=tmp_path / "data",
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        uploaded = client.post(
            "/tactic/upload",
            files={"file": ("java_tactic.fmf", FIXTURE.read_bytes(), "application/octet-stream")},
            data={"enabled": "true"},
        )
        response = client.post(
            "/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "fm26_optimize_lineup",
                    "arguments": {"managingClub": "Parity FC"},
                },
            },
            headers={"Accept": "application/json, text/event-stream"},
        )

    assert uploaded.status_code == 200
    assert response.status_code == 200
    result = response.json()["result"]
    assert result.get("isError", False) is False
    payload = result["structuredContent"]
    assert payload["tactic"] == "4-2-4-press"
    assert payload["tactic_fingerprint"] == "28b254bb9fa62a481f9c176ebde67fcac0dc97e7f0936e3406fec6cb66a54bb3"
    assert payload["filled_slots"] == 0
    assert len(payload["unfilled_slots"]) == 1
