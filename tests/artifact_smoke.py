"""Boot a packaged executable and verify its real HTTP/MCP surfaces.

Usage: python tests/artifact_smoke.py dist/fm-ai-assistent[.exe]
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _request(url: str, *, payload: dict[str, Any] | None = None) -> tuple[int, bytes]:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return response.status, response.read()


def verify(executable: Path) -> None:
    if not executable.is_file():
        raise FileNotFoundError(executable)
    port = _free_port()
    database_path = Path(tempfile.gettempdir()) / f"fm-ai-artifact-smoke-{os.getpid()}-{port}.sqlite"
    env = os.environ.copy()
    env["FM_AI_DATABASE_URL"] = f"sqlite+aiosqlite:///{database_path}"
    process = subprocess.Popen(
        [str(executable.resolve()), "--no-browser", "--port", str(port)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if process.poll() is not None:
                output = process.stdout.read() if process.stdout else ""
                raise RuntimeError(f"artifact exited before readiness ({process.returncode}):\n{output}")
            try:
                status, body = _request(f"{base}/healthz")
                if status == 200 and json.loads(body) == {"status": "ok"}:
                    break
            except (OSError, urllib.error.URLError, json.JSONDecodeError):
                time.sleep(0.25)
        else:
            raise TimeoutError("artifact did not become ready within 45 seconds")

        for route in ("/", "/players", "/staff", "/clubs", "/competitions", "/settings"):
            status, body = _request(base + route)
            if status != 200 or b"FM AI Assistent" not in body:
                raise AssertionError(f"bad response for {route}: status={status}, bytes={len(body)}")

        initialize = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "artifact-smoke", "version": "1"},
            },
        }
        status, body = _request(f"{base}/mcp", payload=initialize)
        if status != 200 or b'"protocolVersion":"2025-11-25"' not in body:
            raise AssertionError(f"MCP initialize failed: status={status}, body={body[:500]!r}")
        print(f"artifact smoke passed: {executable} on {base}")
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        for suffix in ("", "-shm", "-wal"):
            path = Path(str(database_path) + suffix)
            for attempt in range(10):
                try:
                    path.unlink(missing_ok=True)
                    break
                except PermissionError:
                    if attempt == 9:
                        break
                    time.sleep(0.1)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: artifact_smoke.py <executable>")
    verify(Path(sys.argv[1]))
