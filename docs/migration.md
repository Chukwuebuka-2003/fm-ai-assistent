# H2 to SQLite migration

The Python application stores its local database at:

```text
~/.fm-ai-assistent/fm-ai-assistent.sqlite
```

The migration does not modify the original H2 files. Keep a backup of the legacy database before starting.

## Direct migration from an H2 database

Locate the legacy H2 base path. The default is:

```text
~/.fm-ai-assistent/fm-ai-assistent
```

The actual file normally ends in `.mv.db`; pass the base path without that suffix.

Download an H2 2.x JAR compatible with the legacy database, then run:

```bash
uv run python -m fm_ai.migration.h2_to_sqlite \
  --h2-base "$HOME/.fm-ai-assistent/fm-ai-assistent" \
  --h2-jar /path/to/h2.jar \
  --output "$HOME/.fm-ai-assistent/fm-ai-assistent.sqlite"
```

Use `--java /path/to/java` when Java is not on `PATH`.

The helper opens H2 in read-only mode, exports data through `org.h2.tools.Script`, creates the SQLite schema, and imports supported domain rows in one transaction.

## Migration from an existing H2 SQL export

```bash
uv run python -m fm_ai.migration.h2_to_sqlite \
  --sql-dump /path/to/legacy-h2.sql \
  --output "$HOME/.fm-ai-assistent/fm-ai-assistent.sqlite"
```

The command refuses to replace an existing SQLite file. Add `--overwrite` only after preserving a backup.

## Schema-only migration

Alembic manages the Python schema:

```bash
FM_AI_DATABASE_URL="sqlite:///$HOME/.fm-ai-assistent/fm-ai-assistent.sqlite" \
  uv run alembic upgrade head
```

## Verification

The migration command prints a JSON report containing the imported row count for each table and the number of ignored H2 statements. After migration:

1. Start FM AI Assistent.
2. Open `http://127.0.0.1:8080`.
3. Confirm the snapshot status and row counts.
4. Search for a known player, club, and staff member.
5. Confirm the recruitment board and uploaded tactic, if present.

The application continues to treat the legacy H2 files as read-only migration input. It never deletes them.
