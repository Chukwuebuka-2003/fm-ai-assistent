from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from fm_ai.db.store import SCHEMA

INSERT_RE = re.compile(
    r'^INSERT\s+INTO\s+(?:"PUBLIC"\.)?"?([A-Za-z0-9_]+)"?\s*'
    r"(?:\((.*?)\))?\s*VALUES\s*(.*)\s*$",
    re.IGNORECASE | re.DOTALL,
)
CREATE_RE = re.compile(
    r'^CREATE\s+(?:CACHED\s+)?TABLE\s+(?:"PUBLIC"\.)?"?([A-Za-z0-9_]+)"?\s*\((.*)\)$',
    re.IGNORECASE | re.DOTALL,
)
SUPPORTED_TABLES = {
    "competitions",
    "clubs",
    "players",
    "staff",
    "load_metadata",
    "fm_role",
    "fm_attribute",
    "fm_role_attribute",
    "recruitment_case",
    "tactic_context",
}


@dataclass(frozen=True)
class MigrationReport:
    source: str
    destination: str
    imported: dict[str, int]
    skipped_statements: int


def _split_sql(script: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    quoted = False
    index = 0
    while index < len(script):
        character = script[index]
        current.append(character)
        if character == "'":
            if quoted and index + 1 < len(script) and script[index + 1] == "'":
                current.append("'")
                index += 1
            else:
                quoted = not quoted
        elif character == ";" and not quoted:
            statement = "".join(current[:-1]).strip()
            if statement:
                statements.append(statement)
            current = []
        index += 1
    trailing = "".join(current).strip()
    if trailing:
        statements.append(trailing)
    return statements


def _split_values(value_list: str) -> list[str]:
    values: list[str] = []
    current: list[str] = []
    quoted = False
    depth = 0
    index = 0
    while index < len(value_list):
        character = value_list[index]
        if character == "'":
            current.append(character)
            if quoted and index + 1 < len(value_list) and value_list[index + 1] == "'":
                current.append("'")
                index += 1
            else:
                quoted = not quoted
        elif not quoted and character == "(":
            depth += 1
            current.append(character)
        elif not quoted and character == ")":
            depth -= 1
            current.append(character)
        elif not quoted and depth == 0 and character == ",":
            values.append("".join(current).strip())
            current = []
        else:
            current.append(character)
        index += 1
    values.append("".join(current).strip())
    return values


def _decode_value(raw: str) -> Any:
    value = raw.strip()
    upper = value.upper()
    if upper == "NULL":
        return None
    if upper in {"TRUE", "FALSE"}:
        return upper == "TRUE"
    typed_string = re.fullmatch(r"(?:DATE|TIMESTAMP(?:\s+WITH\s+TIME\s+ZONE)?)\s+'(.*)'", value, re.IGNORECASE)
    if typed_string:
        return typed_string.group(1).replace("''", "'")
    cast_binary = re.fullmatch(r"CAST\s*\(\s*X'([0-9A-F]*)'\s+AS\s+.*\)", value, re.IGNORECASE | re.DOTALL)
    if cast_binary:
        return bytes.fromhex(cast_binary.group(1))
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
    if upper.startswith("X'") and value.endswith("'"):
        return bytes.fromhex(value[2:-1])
    try:
        return int(value)
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return value


def _h2_schema(statements: list[str]) -> dict[str, list[tuple[str, str]]]:
    schemas: dict[str, list[tuple[str, str]]] = {}
    for statement in statements:
        match = CREATE_RE.match(statement)
        if not match or match.group(1).lower() not in SUPPORTED_TABLES:
            continue
        columns: list[tuple[str, str]] = []
        for declaration in _split_values(match.group(2)):
            column = re.match(r'^"([^"]+)"\s+(.+)$', declaration.strip(), re.DOTALL)
            if not column:
                continue
            name, h2_type = column.group(1).lower(), column.group(2).upper()
            if "BINARY" in h2_type or "BLOB" in h2_type:
                sqlite_type = "BLOB"
            elif "CHAR" in h2_type or "TEXT" in h2_type or "DATE" in h2_type or "TIME" in h2_type:
                sqlite_type = "TEXT"
            elif "REAL" in h2_type or "DOUBLE" in h2_type or "DECIMAL" in h2_type or "NUMERIC" in h2_type:
                sqlite_type = "REAL"
            else:
                sqlite_type = "INTEGER"
            columns.append((name, sqlite_type))
        schemas[match.group(1).lower()] = columns
    return schemas


def import_h2_script(source: Path, destination: Path, *, overwrite: bool = False) -> MigrationReport:
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if overwrite:
        destination.unlink(missing_ok=True)

    connection = sqlite3.connect(destination)
    imported: dict[str, int] = {}
    skipped = 0
    try:
        connection.executescript(SCHEMA)
        statements = _split_sql(source.read_text(encoding="utf-8"))
        source_schema = _h2_schema(statements)
        for table, source_columns in source_schema.items():
            available = {str(row[1]).lower() for row in connection.execute(f'PRAGMA table_info("{table}")').fetchall()}
            for column, sqlite_type in source_columns:
                if column not in available:
                    connection.execute(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {sqlite_type}')
                    available.add(column)
        for statement in statements:
            match = INSERT_RE.match(statement)
            if not match:
                skipped += 1
                continue
            table = match.group(1).lower()
            if table not in SUPPORTED_TABLES:
                skipped += 1
                continue
            explicit_columns = match.group(2)
            columns = (
                [part.strip().strip('"').lower() for part in explicit_columns.split(",")]
                if explicit_columns
                else [name for name, _ in source_schema.get(table, [])]
            )
            available = {str(row[1]).lower() for row in connection.execute(f'PRAGMA table_info("{table}")').fetchall()}
            if not columns:
                columns = [str(row[1]).lower() for row in connection.execute(f'PRAGMA table_info("{table}")')]
            for raw_row in _split_values(match.group(3)):
                row = raw_row.strip()
                if not row.startswith("(") or not row.endswith(")"):
                    raise ValueError(f"Invalid VALUES row for {table}")
                values = [_decode_value(part) for part in _split_values(row[1:-1])]
                if len(columns) != len(values):
                    raise ValueError(f"Column/value count mismatch for {table}")
                selected = [
                    (column, value) for column, value in zip(columns, values, strict=True) if column in available
                ]
                if not selected:
                    skipped += 1
                    continue
                names = ",".join(f'"{column}"' for column, _ in selected)
                placeholders = ",".join("?" for _ in selected)
                connection.execute(
                    f'INSERT OR REPLACE INTO "{table}" ({names}) VALUES ({placeholders})',
                    [value for _, value in selected],
                )
                imported[table] = imported.get(table, 0) + 1
        connection.commit()
    except Exception:
        connection.rollback()
        connection.close()
        destination.unlink(missing_ok=True)
        raise
    finally:
        if connection:
            connection.close()
    return MigrationReport(str(source), str(destination), imported, skipped)


def export_h2_script(h2_base: Path, h2_jar: Path, output: Path, java: str = "java") -> None:
    command = [
        java,
        "-cp",
        str(h2_jar),
        "org.h2.tools.Script",
        "-url",
        f"jdbc:h2:file:{h2_base};ACCESS_MODE_DATA=r",
        "-user",
        "sa",
        "-script",
        str(output),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    if completed.returncode:
        raise RuntimeError(f"H2 export failed: {completed.stderr.strip() or completed.stdout.strip()}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate the legacy FM AI Assistent H2 database to SQLite")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--sql-dump", type=Path)
    source.add_argument("--h2-base", type=Path)
    parser.add_argument("--h2-jar", type=Path)
    parser.add_argument("--java", default="java")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    if args.sql_dump:
        report = import_h2_script(args.sql_dump, args.output, overwrite=args.overwrite)
    else:
        if not args.h2_jar:
            parser.error("--h2-jar is required with --h2-base")
        with tempfile.TemporaryDirectory() as directory:
            dump = Path(directory) / "legacy-h2.sql"
            export_h2_script(args.h2_base, args.h2_jar, dump, args.java)
            report = import_h2_script(dump, args.output, overwrite=args.overwrite)
    print(json.dumps(asdict(report), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
