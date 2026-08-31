"""Filtering, formatting and query helpers used by the web UI.

The original Java ``MainView`` defines four large filter dialogs (player,
staff, club, competition) plus table column formatters.  This module provides
the Python equivalents in a small, dependency-free way so the FastAPI routes
can render ``HTMX`` partials from one place.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from fm_ai.db.store import Database
from fm_ai.web.settings import format_money, format_salary_weekly, rate_from_gbp

PLAYER_COLUMNS: tuple[tuple[str, str], ...] = (
    ("name", "Name"),
    ("age", "Age"),
    ("nationality", "Nationality"),
    ("club", "Club"),
    ("playing_club", "Playing"),
    ("position", "Position"),
    ("ca", "CA"),
    ("pa", "PA"),
    ("asking_price", "Asking"),
    ("salary_weekly_raw", "Salary/wk"),
    ("current_reputation", "Curr.Rep"),
    ("world_reputation", "World Rep"),
    ("contract_end_date", "Contract"),
    ("injured", "Injured"),
    ("transfer_listed", "Listed"),
)

STAFF_COLUMNS: tuple[tuple[str, str], ...] = (
    ("name", "Name"),
    ("age", "Age"),
    ("job", "Job"),
    ("club", "Club"),
    ("division", "Division"),
    ("nationality", "Nationality"),
    ("ca", "CA"),
    ("pa", "PA"),
    ("salary_weekly_raw", "Salary/wk"),
    ("current_reputation", "Curr.Rep"),
    ("contract_end_date", "Contract"),
)

CLUB_COLUMNS: tuple[tuple[str, str], ...] = (
    ("name", "Name"),
    ("competition", "Competition"),
    ("nation", "Nation"),
    ("reputation", "Reputation"),
    ("balance", "Balance"),
    ("transfer_budget", "Transfer"),
    ("payroll_budget", "Payroll"),
    ("training_facilities", "Training"),
    ("youth_facilities", "Youth"),
    ("youth_coaching", "Youth Co."),
    ("youth_recruitment", "Youth Rec."),
    ("corporate_facilities", "Corporate"),
)

COMPETITION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("name", "Name"),
    ("nation", "Nation"),
    ("gender", "Gender"),
    ("reputation", "Reputation"),
)

POSITION_KEYS: tuple[str, ...] = (
    "GK",
    "DL",
    "DC",
    "DR",
    "WBL",
    "DMC",
    "WBR",
    "ML",
    "MC",
    "MR",
    "AML",
    "AMC",
    "AMR",
    "ST",
)

POSITION_LABELS: dict[str, str] = {
    "GK": "GK",
    "DL": "DL",
    "DC": "DC",
    "DR": "DR",
    "WBL": "WBL",
    "DMC": "DM",
    "WBR": "WBR",
    "ML": "ML",
    "MC": "MC",
    "MR": "MR",
    "AML": "AML",
    "AMC": "AMC",
    "AMR": "AMR",
    "ST": "ST",
}

POSITION_ROWS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ST", ("ST",)),
    ("AML · AMC · AMR", ("AML", "AMC", "AMR")),
    ("ML · MC · MR", ("ML", "MC", "MR")),
    ("WBL · DMC · WBR", ("WBL", "DMC", "WBR")),
    ("DL · DC · DR", ("DL", "DC", "DR")),
    ("GK", ("GK",)),
)

MONEY_COLUMNS = {"asking_price", "salary_weekly_raw", "balance", "transfer_budget", "payroll_budget"}
NUMERIC_COLUMNS = {
    "ca",
    "pa",
    "age",
    "reputation",
    "training_facilities",
    "youth_facilities",
    "youth_coaching",
    "youth_recruitment",
    "corporate_facilities",
}

PLAYER_ATTRIBUTE_COLUMNS: tuple[str, ...] = (
    "crossing",
    "dribbling",
    "finishing",
    "heading",
    "long_shots",
    "marking",
    "off_the_ball",
    "passing",
    "penalties",
    "tackling",
    "vision",
    "first_touch",
    "technique",
    "left_foot",
    "right_foot",
    "flair",
    "corners",
    "teamwork",
    "work_rate",
    "acceleration",
    "stamina",
    "pace",
    "strength",
    "jumping_reach",
    "agility",
    "balance",
    "composure",
    "decisions",
    "anticipation",
    "concentration",
    "positioning",
)

PLAYER_ATTRIBUTE_CATEGORIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Technical", ("crossing", "dribbling", "finishing", "first_touch", "passing", "technique", "off_the_ball")),
    ("Set pieces", ("corners", "free_kicks", "long_throws", "penalties")),
    (
        "Mental",
        (
            "decisions",
            "anticipation",
            "composure",
            "concentration",
            "positioning",
            "vision",
            "off_the_ball",
            "teamwork",
            "work_rate",
        ),
    ),
    (
        "Physical",
        ("acceleration", "agility", "balance", "jumping_reach", "pace", "stamina", "strength", "natural_fitness"),
    ),
)

GOALKEEPING_ATTRIBUTE_CATEGORIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Goalkeeping",
        (
            "aerial_ability",
            "command_of_area",
            "communication",
            "handling",
            "kicking",
            "one_on_ones",
            "reflexes",
            "rushing_out",
            "tendency_to_punch",
            "throwing",
        ),
    ),
)

STAFF_ROLES: tuple[str, ...] = (
    "attacking",
    "defending",
    "fitness",
    "possession",
    "set_pieces",
    "goalkeeping_distribution",
    "goalkeeping_handling",
    "goalkeeping_shot_stopping",
    "youth_development",
)

STAFF_ATTRIBUTE_COLUMNS: tuple[str, ...] = (
    "attacking",
    "defending",
    "fitness",
    "possession",
    "technical",
    "tactical",
    "set_pieces",
    "determination",
    "people_management",
    "motivating",
    "judging_player_ability",
    "judging_player_potential",
    "judging_staff_ability",
    "negotiating",
    "tactical_knowledge",
    "physiotherapy",
    "sports_science",
    "data_analysis",
    "working_with_youngsters",
    "goalkeeping_distribution",
    "goalkeeping_handling",
    "goalkeeping_shot_stopping",
    "authority",
    "goalkeeping",
)

STAFF_QUALITY_TIERS: tuple[tuple[float, str], ...] = (
    (4.5, "World class"),
    (3.5, "Very good"),
    (2.5, "Competent"),
    (1.5, "Below average"),
    (0, "Limited"),
)


@dataclass(frozen=True, slots=True)
class FilterClause:
    column: str
    operator: str
    value: Any


def _coerce_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _coerce_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def build_player_filter(args: Mapping[str, Any]) -> tuple[list[FilterClause], dict[str, Any]]:
    clauses: list[FilterClause] = []
    params: dict[str, Any] = {}

    name = _coerce_text(args.get("name"))
    if name:
        clauses.append(FilterClause("LOWER(name)", "LIKE", f"%{name.lower()}%"))

    for field in ("gender", "nationality", "playing_club", "club"):
        value = _coerce_text(args.get(field))
        if value:
            target = "playing_club" if field == "playing_club" else field
            clauses.append(FilterClause(f"LOWER({target})", "=", value.lower()))
            params.setdefault(target, value.lower())

    for field in ("ageMin", "ageMax"):
        numeric = _coerce_int(args.get(field))
        if numeric is not None:
            op = ">=" if field.endswith("Min") else "<="
            clauses.append(FilterClause("CAST(age AS INTEGER)", op, numeric))

    for field in (
        "caMin",
        "caMax",
        "paMin",
        "paMax",
        "worldReputationMin",
        "worldReputationMax",
        "askingPriceMax",
        "salaryWeeklyMax",
    ):
        numeric = _coerce_int(args.get(field))
        if numeric is not None:
            op = ">=" if field.endswith("Min") else "<="
            column = {
                "askingPriceMax": "asking_price",
                "salaryWeeklyMax": "salary_weekly_raw",
                "worldReputationMin": "world_reputation",
                "worldReputationMax": "world_reputation",
            }.get(field, field[:-3].lower())
            clauses.append(FilterClause(column, op, numeric))

    for field in ("transferListed", "listedForLoan", "injured"):
        if args.get(field) is not None:
            clauses.append(FilterClause(field, "=", 1 if _truthy(args.get(field)) else 0))

    minimum_position_score = _coerce_int(args.get("minimumPositionScore")) or 15
    position = _coerce_text(args.get("position"))
    if position:
        position = position.upper()
        if position not in POSITION_KEYS:
            raise ValueError(f"Unknown position: {position}")
        column = f"{position.lower()}_score" if position != "GK" else "goalkeeper"
        column = _player_position_column(position)
        clauses.append(FilterClause(column, ">=", minimum_position_score))

    return clauses, params


def _player_position_column(position: str) -> str:
    return {
        "GK": "goalkeeper",
        "DL": "defender_left",
        "DC": "defender_central",
        "DR": "defender_right",
        "WBL": "wing_back_left",
        "DMC": "defensive_midfielder",
        "WBR": "wing_back_right",
        "ML": "midfielder_left",
        "MC": "midfielder_central",
        "MR": "midfielder_right",
        "AML": "attacking_midfielder_left",
        "AMC": "attacking_midfielder_central",
        "AMR": "attacking_midfielder_right",
        "ST": "striker",
    }[position]


def build_club_filter(args: Mapping[str, Any]) -> tuple[list[FilterClause], dict[str, Any]]:
    clauses: list[FilterClause] = []
    params: dict[str, Any] = {}
    name = _coerce_text(args.get("name"))
    if name:
        clauses.append(FilterClause("LOWER(name)", "LIKE", f"%{name.lower()}%"))
    for field in ("nation", "competition"):
        value = _coerce_text(args.get(field))
        if value:
            clauses.append(FilterClause(f"LOWER({field})", "=", value.lower()))
    for field in (
        "reputationMin",
        "balanceMin",
        "transferBudgetMin",
        "payrollBudgetMin",
        "trainingFacilitiesMin",
        "youthFacilitiesMin",
        "youthCoachingMin",
        "youthRecruitmentMin",
    ):
        numeric = _coerce_int(args.get(field))
        if numeric is not None:
            column = {
                "reputationMin": "reputation",
                "balanceMin": "balance",
                "transferBudgetMin": "transfer_budget",
                "payrollBudgetMin": "payroll_budget",
                "trainingFacilitiesMin": "training_facilities",
                "youthFacilitiesMin": "youth_facilities",
                "youthCoachingMin": "youth_coaching",
                "youthRecruitmentMin": "youth_recruitment",
            }[field]
            clauses.append(FilterClause(column, ">=", numeric))
    return clauses, params


def build_staff_filter(args: Mapping[str, Any]) -> tuple[list[FilterClause], dict[str, Any]]:
    clauses: list[FilterClause] = []
    params: dict[str, Any] = {}
    for field in ("name", "gender", "nationality", "club", "division", "job"):
        value = _coerce_text(args.get(field))
        if value:
            op = "LIKE" if field in {"name", "job"} else "="
            clauses.append(FilterClause(f"LOWER({field})", op, f"%{value.lower()}%" if op == "LIKE" else value.lower()))
    for field, op in (
        ("ageMin", ">="),
        ("ageMax", "<="),
        ("caMin", ">="),
        ("caMax", "<="),
        ("paMin", ">="),
        ("paMax", "<="),
        ("currentReputationMin", ">="),
        ("salaryWeeklyMax", "<="),
    ):
        numeric = _coerce_int(args.get(field))
        if numeric is not None:
            column = field.replace("Min", "").replace("Max", "").replace("SalaryWeekly", "SalaryWeeklyRaw").lower()
            column = {
                "currentreputation": "current_reputation",
                "salaryweeklyraw": "salary_weekly_raw",
            }.get(column, column)
            clauses.append(FilterClause(column, op, numeric))
    return clauses, params


def build_competition_filter(args: Mapping[str, Any]) -> tuple[list[FilterClause], dict[str, Any]]:
    clauses: list[FilterClause] = []
    params: dict[str, Any] = {}
    name = _coerce_text(args.get("name"))
    if name:
        clauses.append(FilterClause("LOWER(name)", "LIKE", f"%{name.lower()}%"))
    nation = _coerce_text(args.get("nation"))
    if nation:
        clauses.append(FilterClause("LOWER(nation)", "=", nation.lower()))
    gender = _coerce_text(args.get("gender"))
    if gender:
        clauses.append(FilterClause("LOWER(gender)", "=", gender.lower()))
    value = _coerce_int(args.get("reputationMin"))
    if value is not None:
        clauses.append(FilterClause("reputation", ">=", value))
    return clauses, params


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).lower() in {"1", "true", "yes", "on"}


def _format_cell(column: str, value: Any, *, currency: str) -> str:
    if value is None or value == "":
        return ""
    if column in MONEY_COLUMNS:
        if column == "salary_weekly_raw":
            return format_salary_weekly(_coerce_int(value), currency)
        return format_money(_coerce_int(value), currency)
    if column == "injured":
        return "Yes" if _truthy(value) else "No"
    if column in {"transfer_listed", "listed_for_loan", "transfer_agreed"}:
        return "Yes" if _truthy(value) else ""
    return str(value)


def render_row_cells(
    row: Mapping[str, Any], columns: Iterable[tuple[str, str]], *, currency: str
) -> list[dict[str, Any]]:
    return [
        {
            "column": column,
            "label": label,
            "value": _format_cell(column, row.get(column), currency=currency),
            "raw": row.get(column),
        }
        for column, label in columns
    ]


def rate_from_gbp_lookup(currency: str) -> float:
    return rate_from_gbp(currency)


def normalize_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def staff_quality_tier(score: float) -> str:
    for threshold, label in STAFF_QUALITY_TIERS:
        if score >= threshold:
            return label
    return "Limited"


# ---------------------------------------------------------------------------
# Database helpers used by the routes
# ---------------------------------------------------------------------------


async def list_players(
    database: Database, *, clauses: list[FilterClause], limit: int = 50, offset: int = 0
) -> tuple[list[dict[str, Any]], int]:
    where, params = _compile(clauses)
    total_row = await database.fetch_one(f"SELECT COUNT(*) AS count FROM players{where}", params)
    rows = await database.fetch_all(
        f"SELECT * FROM players{where} ORDER BY COALESCE(pa,0) DESC, name ASC LIMIT :limit OFFSET :offset",
        {**params, "limit": limit, "offset": offset},
    )
    return rows, int(total_row["count"]) if total_row else 0


async def list_clubs(database: Database, *, clauses: list[FilterClause], limit: int = 100) -> list[dict[str, Any]]:
    where, params = _compile(clauses)
    return await database.fetch_all(
        f"SELECT * FROM clubs{where} ORDER BY COALESCE(reputation,0) DESC, name ASC LIMIT :limit",
        {**params, "limit": limit},
    )


async def list_staff(database: Database, *, clauses: list[FilterClause], limit: int = 100) -> list[dict[str, Any]]:
    where, params = _compile(clauses)
    return await database.fetch_all(
        f"SELECT * FROM staff{where} ORDER BY COALESCE(ca,0) DESC, name ASC LIMIT :limit",
        {**params, "limit": limit},
    )


async def list_competitions(
    database: Database, *, clauses: list[FilterClause], limit: int = 200
) -> list[dict[str, Any]]:
    where, params = _compile(clauses)
    return await database.fetch_all(
        f"SELECT * FROM competitions{where} ORDER BY COALESCE(reputation,0) DESC, name ASC LIMIT :limit",
        {**params, "limit": limit},
    )


async def count_players(database: Database, *, clauses: list[FilterClause]) -> int:
    where, params = _compile(clauses)
    row = await database.fetch_one(f"SELECT COUNT(*) AS count FROM players{where}", params)
    return int(row["count"]) if row else 0


async def count_clubs(database: Database, *, clauses: list[FilterClause]) -> int:
    where, params = _compile(clauses)
    row = await database.fetch_one(f"SELECT COUNT(*) AS count FROM clubs{where}", params)
    return int(row["count"]) if row else 0


async def count_staff(database: Database, *, clauses: list[FilterClause]) -> int:
    where, params = _compile(clauses)
    row = await database.fetch_one(f"SELECT COUNT(*) AS count FROM staff{where}", params)
    return int(row["count"]) if row else 0


async def count_competitions(database: Database, *, clauses: list[FilterClause]) -> int:
    where, params = _compile(clauses)
    row = await database.fetch_one(f"SELECT COUNT(*) AS count FROM competitions{where}", params)
    return int(row["count"]) if row else 0


async def get_player(database: Database, player_id: int) -> dict[str, Any] | None:
    return await database.fetch_one("SELECT * FROM players WHERE unique_id = :id", {"id": player_id})


async def get_staff(database: Database, staff_id: int) -> dict[str, Any] | None:
    return await database.fetch_one("SELECT * FROM staff WHERE unique_id = :id", {"id": staff_id})


async def get_club(database: Database, club_name: str) -> dict[str, Any] | None:
    return await database.fetch_one(
        "SELECT * FROM clubs WHERE LOWER(name) = LOWER(:name) LIMIT 1",
        {"name": club_name},
    )


def _compile(clauses: Iterable[FilterClause]) -> tuple[str, dict[str, Any]]:
    clauses = list(clauses)
    if not clauses:
        return "", {}
    parts = []
    params: dict[str, Any] = {}
    for index, clause in enumerate(clauses):
        key = f"p{index}"
        params[key] = clause.value
        parts.append(f"{clause.column} {clause.operator} :{key}")
    return " WHERE " + " AND ".join(parts), params


def position_text(player: Mapping[str, Any]) -> str:
    """Render Java-compatible compact natural-position text."""
    lines: tuple[tuple[str, tuple[tuple[str | None, str], ...]], ...] = (
        ("GK", ((None, "goalkeeper"),)),
        ("D", (("R", "defender_right"), ("L", "defender_left"), ("C", "defender_central"))),
        ("WB", (("R", "wing_back_right"), ("L", "wing_back_left"))),
        ("DM", ((None, "defensive_midfielder"),)),
        ("M", (("R", "midfielder_right"), ("L", "midfielder_left"), ("C", "midfielder_central"))),
        (
            "AM",
            (
                ("R", "attacking_midfielder_right"),
                ("L", "attacking_midfielder_left"),
                ("C", "attacking_midfielder_central"),
            ),
        ),
        ("ST", ((None, "striker"),)),
    )
    groups: list[tuple[str, tuple[str, ...]]] = []
    for abbreviation, positions in lines:
        active = tuple(side for side, column in positions if int(player.get(column) or 0) >= 15 and side is not None)
        if any(int(player.get(column) or 0) >= 15 for _side, column in positions):
            groups.append((abbreviation, active))

    rendered: list[str] = []
    index = 0
    slashable = {"D", "WB", "M", "AM"}
    while index < len(groups):
        abbreviation, sides = groups[index]
        end = index + 1
        while (
            end < len(groups) and abbreviation in slashable and groups[end][0] in slashable and groups[end][1] == sides
        ):
            previous_order = next(i for i, value in enumerate(lines) if value[0] == groups[end - 1][0])
            current_order = next(i for i, value in enumerate(lines) if value[0] == groups[end][0])
            if current_order != previous_order + 1:
                break
            end += 1
        names = "/".join(group[0] for group in groups[index:end])
        if not sides:
            rendered.append(names)
        else:
            side_text = "".join(sides)
            rendered.append(
                f"{names}({side_text})" if end - index == 1 or len(sides) == 1 else f"{names} ({side_text})"
            )
        index = end
    return ",".join(rendered)
