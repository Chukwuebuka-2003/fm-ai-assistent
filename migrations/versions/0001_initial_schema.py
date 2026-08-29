"""Initial SQLite schema matching the legacy H2 domain.

Revision ID: 0001
Revises:
Create Date: 2026-08-29
"""

from collections.abc import Sequence

from alembic import op

from fm_ai.db.store import SCHEMA

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for statement in SCHEMA.split(";"):
        if statement.strip():
            op.execute(statement)


def downgrade() -> None:
    for table in (
        "fm_role_attribute",
        "fm_attribute",
        "fm_role",
        "recruitment_case",
        "tactic_context",
        "load_metadata",
        "players",
        "staff",
        "clubs",
        "competitions",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table}")
