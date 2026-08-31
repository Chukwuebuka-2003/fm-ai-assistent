# FM AI Assistent

FM AI Assistent is a local Football Manager 26 companion for squad analysis, lineup optimization, recruitment decisions, tactics, shortlists, and AI-assisted workflows.

The current application is being rewritten from Java to Python 3.13. The Python runtime uses FastAPI, Jinja2, HTMX, FastMCP, SQLite, SQLAlchemy, and Alembic. The Java source remains in the repository as the behavioral reference until all parity and platform gates pass.

## Safety and privacy

- The web and MCP servers bind to `127.0.0.1` by default.
- Football Manager process access is read-only.
- Local AI providers retain their own CLI authentication; provider secrets are not stored by FM AI Assistent.
- Generated shortlist files are written to disk. The application never writes to Football Manager process memory.

## Requirements

- Python 3.13
- [uv](https://docs.astral.sh/uv/)
- Football Manager 26 for live data refresh
- A supported 64-bit operating system:
  - Linux
  - Windows 10 or later

Java and Maven are needed only for reference parity tests and legacy H2 export.

## Development setup

```bash
git clone https://github.com/Chukwuebuka-2003/fm-ai-assistent.git
cd fm-ai-assistent
uv sync --all-extras
uv run fm-ai-assistent --no-browser
```

Open:

```text
http://127.0.0.1:8080
```

Useful launcher options:

```text
--host HOST          Listen address; defaults to 127.0.0.1
--port PORT          Listen port; defaults to 8080
--no-browser         Do not open the browser automatically
--allow-external     Required when binding outside localhost
```

Environment variables use the `FM_AI_` prefix:

```bash
FM_AI_DATABASE_URL='sqlite+aiosqlite:////absolute/path/fm-ai-assistent.sqlite'
FM_AI_DATA_DIRECTORY='/absolute/path/to/application-data'
```

The default application-data directory is `~/.fm-ai-assistent`.

## Web interface

The server-rendered Jinja2 and HTMX interface provides:

- dashboard and live snapshot status;
- player, staff, club, and competition search;
- player and staff detail dialogs;
- managed-club selection;
- tactic upload, decoding, activation, and clearing;
- shortlist creation;
- squad, lineup, recruitment, and decision views;
- Codex, Antigravity, and GitHub Copilot chat seams with streaming and approval events;
- local currency and application settings.

## MCP server

The stateless Streamable HTTP endpoint is:

```text
http://127.0.0.1:8080/mcp
```

Example client configuration:

```json
{
  "mcpServers": {
    "fm-ai-assistent": {
      "type": "streamable-http",
      "url": "http://127.0.0.1:8080/mcp"
    }
  }
}
```

The public contract contains exactly 20 tools:

1. `fm26_find_clubs`
2. `fm26_get_club_context`
3. `fm26_find_players`
4. `fm26_get_player_details`
5. `fm26_find_staff`
6. `fm26_get_staff_details`
7. `fm26_get_staff_coaching_roles`
8. `fm26_create_shortlist_file`
9. `fm26_get_role_attributes`
10. `fm26_transfer_shortlist`
11. `fm26_optimize_lineup`
12. `fm26_recruit_for_tactic_slot`
13. `fm26_analyze_squad`
14. `fm26_compare_players`
15. `fm26_find_replacements`
16. `fm26_plan_squad_moves`
17. `fm26_update_recruitment_case`
18. `fm26_get_recruitment_board`
19. `fm26_get_data_status`
20. `fm26_refresh_data`

Compatibility tests cover MCP protocol versions `2025-11-25` and `2025-06-18`.

## Database migration

SQLite replaces the legacy H2 database. The migration utility exports H2 in read-only mode and imports supported data transactionally:

```bash
uv run python -m fm_ai.migration.h2_to_sqlite \
  --h2-base "$HOME/.fm-ai-assistent/fm-ai-assistent" \
  --h2-jar /path/to/h2.jar \
  --output "$HOME/.fm-ai-assistent/fm-ai-assistent.sqlite"
```

See [docs/migration.md](docs/migration.md) for backup, SQL-export, Alembic, and verification instructions.

## Packaging

### Linux executable

```bash
uv run pyinstaller --clean --noconfirm packaging/fm-ai-assistent.spec
./dist/fm-ai-assistent --no-browser
```

### Linux AppImage

Install or download `linuxdeploy`, then run:

```bash
LINUXDEPLOY=/path/to/linuxdeploy bash packaging/linux/build-appimage.sh
./FM_AI_Assistent-x86_64.AppImage --no-browser
```

On systems without FUSE, verify with:

```bash
./FM_AI_Assistent-x86_64.AppImage --appimage-extract-and-run --no-browser
```

### Windows executable

Run in PowerShell on Windows:

```powershell
uv sync --all-extras
.\packaging\windows\build.ps1
.\dist\fm-ai-assistent.exe --no-browser
```

Windows artifacts must be built and boot-tested on Windows; cross-compiling the executable from Linux is not supported.

## Verification

Run the Python gates:

```bash
uv run ruff format --check src/fm_ai tests migrations
uv run ruff check src/fm_ai tests migrations
uv run mypy src/fm_ai
uv run pytest --cov=fm_ai --cov-report=term-missing --cov-fail-under=90
```

Run the retained Java reference suite when Java 25 and Maven are available:

```bash
mvn test
```

The Java implementation is not removed until exact MCP, binary, database, browser, Linux, and Windows parity has been demonstrated.

## Architecture

See [docs/architecture.md](docs/architecture.md) for runtime boundaries, layers, persistence, provider integration, packaging, and cutover requirements.

## License

See [LICENSE](LICENSE).
