"""Boot the merged app on a real port and exercise every major surface.

Run via tests/smoke_run.py — not part of the pytest suite.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.request

import uvicorn

from fm_ai.app import create_app


def main() -> None:
    app = create_app(database_url="sqlite+aiosqlite:////tmp/fm-merged-smoke.sqlite")
    config = uvicorn.Config(app, host="127.0.0.1", port=18500, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(60):
        if server.started:
            break
        time.sleep(0.25)

    def get(path: str, headers: dict[str, str] | None = None) -> tuple[int, bytes]:
        request = urllib.request.Request(f"http://127.0.0.1:18500{path}", headers=headers or {})
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read()

    def post(path: str, payload: dict[str, object]) -> tuple[int, bytes]:
        request = urllib.request.Request(
            f"http://127.0.0.1:18500{path}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read()

    results: list[tuple[str, int]] = []
    results.append(("healthz", get("/healthz")[0]))
    results.append(("dashboard", get("/")[0]))
    results.append(("players page", get("/players")[0]))
    results.append(("players table", get("/players/table")[0]))
    results.append(("clubs page", get("/clubs")[0]))
    results.append(("staff page", get("/staff")[0]))
    results.append(("competitions page", get("/competitions")[0]))
    results.append(("tactic page", get("/tactic")[0]))
    results.append(("shortlist page", get("/shortlist")[0]))
    results.append(("managed-club page", get("/managed-club")[0]))
    results.append(("assistant page", get("/assistant")[0]))
    results.append(("settings page", get("/settings")[0]))
    results.append(("static css", get("/static/app.css")[0]))
    results.append(("static js", get("/static/app.js")[0]))
    results.append(("snapshot status", get("/snapshot/status")[0]))

    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "smoke", "version": "1"},
        },
    }
    results.append(("mcp initialize 2025-06-18", post("/mcp", init)[0]))
    init_2025_11 = {
        "jsonrpc": "2.0",
        "id": 10,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "smoke", "version": "1"},
        },
    }
    results.append(("mcp initialize 2025-11-25", post("/mcp", init_2025_11)[0]))
    tools = json.loads(post("/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})[1])
    names = sorted(tool["name"] for tool in tools["result"]["tools"])
    print(f"mcp tools listed: {len(names)} (expect 20)")

    status, body = post(
        "/mcp",
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "fm26_get_data_status", "arguments": {}},
        },
    )
    result = json.loads(body)
    results.append(("mcp call fm26_get_data_status", status))
    print("fm26_get_data_status isError:", result["result"].get("isError"))

    status, body = post(
        "/mcp",
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "fm26_get_role_attributes", "arguments": {"limit": 5}},
        },
    )
    results.append(("mcp call fm26_get_role_attributes", status))
    result = json.loads(body)
    content = result["result"].get("structuredContent", {})
    print("fm26_get_role_attributes keys:", sorted(content.keys())[:6])

    for name, code in results:
        flag = "OK" if code == 200 else "FAIL"
        print(f"{flag} {name}: {code}")
    server.should_exit = True
    thread.join(timeout=5)
    print("shutdown clean:", not thread.is_alive())


if __name__ == "__main__":
    main()
