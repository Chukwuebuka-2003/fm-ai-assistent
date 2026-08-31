"""H2 migration CLI and export-path coverage."""

from __future__ import annotations

import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest

from fm_ai.migration import h2_to_sqlite as migration
from fm_ai.migration.h2_to_sqlite import export_h2_script, main


def test_export_h2_script_raises_on_java_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(_command: list[str], capture_output: bool, text: bool, check: bool):
        class Completed:
            returncode = 1
            stderr = "boom"
            stdout = ""

        return Completed()

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="H2 export failed"):
        export_h2_script(tmp_path / "db", tmp_path / "h2.jar", tmp_path / "out.sql")


def test_export_h2_script_succeeds_silently(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, list[str]] = {}

    def fake_run(command: list[str], capture_output: bool, text: bool, check: bool):
        captured["command"] = command

        class Completed:
            returncode = 0
            stderr = ""
            stdout = ""

        return Completed()

    monkeypatch.setattr(subprocess, "run", fake_run)
    export_h2_script(tmp_path / "db", tmp_path / "h2.jar", tmp_path / "out.sql")
    assert "org.h2.tools.Script" in captured["command"]
    assert any("ACCESS_MODE_DATA=r" in argument for argument in captured["command"])


def test_main_imports_sql_dump(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    source = tmp_path / "dump.sql"
    source.write_text(
        'INSERT INTO "PUBLIC"."FM_ATTRIBUTE" VALUES\n(1,\'Pace\');',
        encoding="utf-8",
    )
    output = tmp_path / "out.sqlite"
    monkeypatch.setattr("sys.argv", ["h2_to_sqlite", "--sql-dump", str(source), "--output", str(output)])
    main()
    report = capsys.readouterr().out
    assert "fm_attribute" in report
    with closing(sqlite3.connect(output)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM fm_attribute").fetchone()[0] == 1


def test_main_requires_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    monkeypatch.setattr("sys.argv", ["h2_to_sqlite", "--sql-dump", str(tmp_path / "missing.sql")])
    with pytest.raises(SystemExit):
        main()


def test_main_requires_h2_jar_with_base(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    monkeypatch.setattr(
        "sys.argv", ["h2_to_sqlite", "--h2-base", str(tmp_path / "db"), "--output", str(tmp_path / "o.sqlite")]
    )
    with pytest.raises(SystemExit):
        main()


def test_import_rejects_mismatched_column_count(tmp_path: Path) -> None:
    source = tmp_path / "dump.sql"
    source.write_text(
        "INSERT INTO \"PUBLIC\".\"FM_ATTRIBUTE\" VALUES\n(1,'Pace','extra','more','too many');",
        encoding="utf-8",
    )
    with pytest.raises((ValueError, sqlite3.IntegrityError, sqlite3.OperationalError)):
        migration.import_h2_script(source, tmp_path / "bad.sqlite")


def test_decode_value_handles_cast_binary() -> None:
    assert migration._decode_value("CAST(X'414243' AS BINARY)") == b"ABC"


def test_decode_value_handles_typed_strings() -> None:
    assert migration._decode_value("TIMESTAMP '2026-05-01 10:00:00'") == "2026-05-01 10:00:00"
    assert migration._decode_value("DATE '2026-05-01'") == "2026-05-01"
