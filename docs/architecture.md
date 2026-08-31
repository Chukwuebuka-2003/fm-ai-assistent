# Python rewrite architecture

## Runtime

FM AI Assistent is a local Python 3.13 application. Uvicorn serves one FastAPI process on `127.0.0.1:8080`. External network binding is rejected unless the launcher receives `--allow-external`.

The process contains three public surfaces:

- Jinja2 and HTMX web pages under `/`;
- the health endpoint at `/healthz`;
- a stateless FastMCP Streamable HTTP server at `/mcp`.

## Layers

### Process memory

`fm_ai.memory` provides platform-specific read-only process readers. Linux uses `process_vm_readv` with `/proc/<pid>/mem` as a fallback. Windows uses `ReadProcessMemory`. No application path writes to the Football Manager process.

### FM formats

`fm_ai.tactic` handles tactic archives and player-shortlist `.fmf` files. Binary behavior is verified against Java-produced fixtures. Encryption uses AES-128-CTR and resources use zstd compression.

### Database

SQLite replaces the legacy H2 database. SQLAlchemy provides async runtime access through `aiosqlite`, while Alembic owns schema revisions. Snapshot replacement and recruitment updates are transactional.

### Services and MCP

The service layer performs filtering, staff ratings, tactic role fit, lineup optimization, recruitment decisions, and snapshot status checks. The MCP layer exposes exactly the same 20 public tool names and request schemas as the Java implementation.

### Web and AI providers

The web layer renders server-side HTML and returns HTMX fragments for filters, details, status changes, and local actions. Chat tokens and tool events use Server-Sent Events.

Codex, Antigravity, and GitHub Copilot authentication remains in their local CLIs. FM AI Assistent does not accept or persist provider API keys.

## Persistence

The default application directory is:

```text
~/.fm-ai-assistent/
```

It contains the SQLite database, settings, tactic context, generated shortlists, and application logs. The H2 migration procedure is documented in `docs/migration.md`.

## Packaging

- Linux: PyInstaller executable wrapped as an AppImage with `linuxdeploy`.
- Windows: PyInstaller executable; the Windows build runs on Windows CI.

The packaged application starts the same FastAPI factory as development mode and opens the local browser unless `--no-browser` is supplied.

## Cutover rule

The Java implementation stays in the repository until all of the following pass:

- exact MCP schema and response parity;
- Java/Python golden binary parity;
- at least 90 percent Python unit coverage;
- strict mypy and Ruff;
- database migration tests;
- Linux and Windows browser E2E;
- bootable Linux and Windows packaged artifacts.
