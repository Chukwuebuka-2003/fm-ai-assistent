import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

from fm_ai.migration.h2_to_sqlite import import_h2_script


def test_imports_h2_data_script_transactionally(tmp_path: Path) -> None:
    source = tmp_path / "legacy.sql"
    source.write_text(
        """
        SET MODE REGULAR;
        INSERT INTO "PUBLIC"."CLUBS"("ID","NAME","NATION","REPUTATION")
        VALUES(7,'Queen''s Park','Scotland',5100);
        INSERT INTO "PUBLIC"."PLAYERS"("ID","UNIQUE_ID","NAME","CLUB_ID","CA","PA")
        VALUES(9,4294967295,'Ada Striker',7,130,170);
        INSERT INTO "PUBLIC"."LOAD_METADATA"("META_KEY","META_VALUE")
        VALUES('snapshot_id','snapshot-1');
        """,
        encoding="utf-8",
    )
    destination = tmp_path / "fm-ai.db"

    report = import_h2_script(source, destination)

    assert report.imported == {"clubs": 1, "players": 1, "load_metadata": 1}
    with closing(sqlite3.connect(destination)) as connection:
        assert connection.execute("SELECT name FROM clubs WHERE id=7").fetchone() == ("Queen's Park",)
        assert connection.execute("SELECT unique_id FROM players WHERE id=9").fetchone() == (4294967295,)


def test_alembic_upgrade_creates_schema(tmp_path: Path) -> None:
    database = tmp_path / "alembic.db"
    environment = {**os.environ, "FM_AI_DATABASE_URL": f"sqlite:///{database}"}
    completed = subprocess.run(
        ["uv", "run", "alembic", "-c", "alembic.ini", "upgrade", "head"],
        cwd=Path(__file__).parents[1],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    with closing(sqlite3.connect(database)) as connection:
        version = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert version == ("0001",)
    assert {"players", "staff", "clubs", "competitions", "recruitment_case"} <= tables
