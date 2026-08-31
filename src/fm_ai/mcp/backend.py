from __future__ import annotations

import math
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from fm_ai.db.store import Database
from fm_ai.mcp.algorithms.lineup_optimizer import (
    Constraints,
    LockedAssignment,
    PlayerSnapshot,
    SlotDefinition,
    constraints_from_arguments,
    optimize,
)
from fm_ai.mcp.algorithms.role_fit import (
    RoleAttributeRow,
    build_role_weights,
    normalized_position,
    position_score,
    profile_similarity,
    slot_fit,
)
from fm_ai.mcp.tools import ToolBackend
from fm_ai.player.attributes import HIDDEN_DIRECT_FIELDS, POSITION_FIELDS, VISIBLE_FIELDS

if TYPE_CHECKING:
    from fm_ai.web.state import WebState

POSITION_COLUMNS = {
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
}

STAFF_ROLES = {
    "goalkeeping": {"goalkeeping": 9, "authority": 2, "determination": 2, "motivating": 2},
    "defending_tactical": {
        "defending": 6,
        "tactical": 3,
        "authority": 2,
        "determination": 2,
        "motivating": 2,
    },
    "defending_technical": {
        "defending": 6,
        "technical": 3,
        "authority": 2,
        "determination": 2,
        "motivating": 2,
    },
    "attacking_tactical": {
        "attacking": 6,
        "tactical": 3,
        "authority": 2,
        "determination": 2,
        "motivating": 2,
    },
    "attacking_technical": {
        "attacking": 6,
        "technical": 3,
        "authority": 2,
        "determination": 2,
        "motivating": 2,
    },
    "possession_tactical": {
        "possession": 6,
        "tactical": 3,
        "authority": 2,
        "determination": 2,
        "motivating": 2,
    },
    "possession_technical": {"technical": 9, "authority": 2, "determination": 2, "motivating": 2},
    "fitness": {"fitness": 9, "authority": 2, "determination": 2, "motivating": 2},
    "set_pieces": {
        "set_pieces": 6,
        "tactical_knowledge": 3,
        "authority": 2,
        "determination": 2,
        "motivating": 2,
    },
}
STAFF_ROLE_LABELS = {
    "goalkeeping": "Goalkeeping",
    "defending_tactical": "Defending - Tactical",
    "defending_technical": "Defending - Technical",
    "attacking_tactical": "Attacking - Tactical",
    "attacking_technical": "Attacking - Technical",
    "possession_tactical": "Possession - Tactical",
    "possession_technical": "Possession - Technical",
    "fitness": "Fitness",
    "set_pieces": "Set Pieces",
}

TRANSFER_GUIDANCE = (
    "Ranked estimates, not guaranteed transfers. An explicit max_asking_price is "
    "literal and may return players who require sales. asking_price=null means "
    "unknown, not free. Current salary is not an expected wage demand. Verified "
    "recruitment-board evidence overrides heuristic willingness."
)


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _clean(row: dict[str, Any], *, player: bool = False, staff: bool = False) -> dict[str, Any]:
    result = {key: value for key, value in row.items() if key != "id"}
    if player:
        result["player_unique_id"] = result.pop("unique_id", None)
    if staff:
        result["staff_unique_id"] = result.pop("unique_id", None)
    for key, value in list(result.items()):
        if isinstance(value, int) and key in {
            "transfer_listed",
            "listed_for_loan",
            "transfer_agreed",
            "injured",
            "enabled",
        }:
            result[key] = bool(value)
    return result


def _position_level(score: Any) -> str:
    value = int(score or 0)
    if value <= 4:
        return "Cannot play"
    if value <= 8:
        return "Can play"
    if value <= 14:
        return "Is competent at"
    if value <= 17:
        return "Is accomplished at"
    return "Is natural at"


def _player_summary(row: dict[str, Any]) -> dict[str, Any]:
    from fm_ai.web.filters import position_text

    return {
        "id": row.get("id"),
        "unique_id": row.get("unique_id"),
        "name": row.get("name"),
        "age": row.get("age"),
        "gender": row.get("gender"),
        "nationality": row.get("nationality"),
        "club": row.get("club"),
        "playing_club": row.get("playing_club"),
        "playing_nation": row.get("playing_nation"),
        "playing_competition": row.get("playing_competition"),
        "position_text": position_text(row),
        "ca": row.get("ca"),
        "pa": row.get("pa"),
        "asking_price": row.get("asking_price"),
        "salary_weekly_raw": row.get("salary_weekly_raw"),
        "joined_club_date": row.get("joined_club_date"),
        "transfer_listed": bool(row.get("transfer_listed")),
        "listed_for_loan": bool(row.get("listed_for_loan")),
        "transfer_agreed": bool(row.get("transfer_agreed")),
        "future_transfer_club": row.get("future_transfer_club"),
        "future_transfer_date": row.get("future_transfer_date"),
        "future_transfer_contract_end_date": row.get("future_transfer_contract_end_date"),
        "injured": bool(row.get("injured")),
        "injury": row.get("injury"),
        "injury_start_date": row.get("injury_start_date"),
        "injury_light_training_days_remaining": row.get("injury_light_training_days_remaining"),
        "injury_full_training_days_remaining": row.get("injury_full_training_days_remaining"),
        "injury_min_days_remaining": row.get("injury_min_days_remaining"),
        "injury_max_days_remaining": row.get("injury_max_days_remaining"),
        "injury_expected_return": row.get("injury_expected_return"),
        "contract_end_date": row.get("contract_end_date"),
        "current_reputation": row.get("current_reputation"),
        "home_reputation": row.get("home_reputation"),
        "world_reputation": row.get("world_reputation"),
        "height_cm": row.get("height_cm"),
    }


def _player_full(row: dict[str, Any]) -> dict[str, Any]:
    from fm_ai.web.filters import position_text

    attribute_columns = {_snake(field.name): field.name.upper() for field in (*VISIBLE_FIELDS, *HIDDEN_DIRECT_FIELDS)}
    out: dict[str, Any] = {}
    for key, value in row.items():
        api_key = attribute_columns.get(key, "UNIQUE_ID" if key == "unique_id" else key.upper())
        out[api_key] = value
    out["POSITION_TEXT"] = position_text(row)
    out["POSITIONS"] = {
        _snake(field.name).upper(): {
            "score": row.get(_snake(field.name)),
            "text": _position_level(row.get(_snake(field.name))),
        }
        for field in POSITION_FIELDS
    }
    out["ATTRIBUTES"] = {_snake(field.name).upper(): row.get(_snake(field.name)) or None for field in VISIBLE_FIELDS}
    out["HIDDEN_ATTRIBUTES"] = {
        _snake(field.name).upper(): row.get(_snake(field.name)) or None for field in HIDDEN_DIRECT_FIELDS
    }
    return out


def _club_map(row: dict[str, Any]) -> dict[str, Any]:
    return {key.upper(): value for key, value in row.items()}


class SQLiteToolBackend(ToolBackend):
    def __init__(
        self,
        database: Database,
        data_directory: Path | None = None,
        *,
        web_state: WebState | None = None,
    ) -> None:
        self.database = database
        self.data_directory = data_directory or Path.home() / ".fm-ai-assistent"
        self.web_state = web_state

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        handler = cast(
            Callable[[dict[str, Any]], Awaitable[dict[str, Any]]] | None,
            getattr(self, name.removeprefix("fm26_"), None),
        )
        if handler is None:
            raise ValueError(f"Unsupported MCP tool: {name}")
        return await handler(arguments)

    async def _snapshot(self) -> dict[str, Any]:
        rows = await self.database.fetch_all("SELECT meta_key, meta_value FROM load_metadata ORDER BY meta_key")
        values = {row["meta_key"]: row["meta_value"] for row in rows}
        return {
            "snapshot_id": values.get("snapshot_id"),
            "game_date": values.get("game_date"),
            "loaded_at": values.get("loaded_at"),
            "career_key": values.get("career_key"),
            "state": "loaded" if values.get("snapshot_id") else "not_loaded",
            "stale": None,
            "freshness": "unverified",
            "stale_reasons": [],
        }

    async def _require_club(self, club_name: str) -> dict[str, Any]:
        club = await self.database.fetch_one(
            "SELECT * FROM clubs WHERE LOWER(name)=LOWER(:name) ORDER BY COALESCE(reputation,0) DESC LIMIT 1",
            {"name": club_name},
        )
        if club is None:
            club = await self.database.fetch_one(
                "SELECT * FROM clubs WHERE LOWER(name) LIKE LOWER(:name) ORDER BY COALESCE(reputation,0) DESC LIMIT 1",
                {"name": f"%{club_name}%"},
            )
        if club is None:
            raise ValueError(f"club not found: {club_name}")
        return club

    async def _enrich_players(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        clubs = await self.database.fetch_all("SELECT name,nation,competition FROM clubs")
        by_name = {str(club["name"]).lower(): club for club in clubs if club.get("name")}
        enriched: list[dict[str, Any]] = []
        for source in rows:
            row = dict(source)
            club_name = row.get("playing_club") or row.get("club")
            club = by_name.get(str(club_name).lower()) if club_name else None
            row["playing_nation"] = club.get("nation") if club else None
            row["playing_competition"] = club.get("competition") if club else None
            enriched.append(row)
        return enriched

    async def find_clubs(self, args: dict[str, Any]) -> dict[str, Any]:
        filters, params = [], {}
        for argument, column in {
            "name": "name",
            "nation": "nation",
            "competition": "competition",
        }.items():
            if value := args.get(argument):
                if argument == "name":
                    filters.append("LOWER(name) LIKE LOWER(:name)")
                    params["name"] = f"%{value}%"
                else:
                    filters.append(f"LOWER({column}) = LOWER(:{argument})")
                    params[argument] = value
        for argument, column in {
            "reputationMin": "reputation",
            "trainingFacilitiesMin": "training_facilities",
            "youthFacilitiesMin": "youth_facilities",
            "youthCoachingMin": "youth_coaching",
            "youthRecruitmentMin": "youth_recruitment",
        }.items():
            if args.get(argument) is not None:
                filters.append(f"COALESCE({column}, 0) >= :{argument}")
                params[argument] = args[argument]
        limit = max(1, min(int(args.get("limit") or 50), 250))
        where = f" WHERE {' AND '.join(filters)}" if filters else ""
        rows = await self.database.fetch_all(
            f"SELECT * FROM clubs{where} ORDER BY COALESCE(reputation,0) DESC, name LIMIT :limit",
            {**params, "limit": limit},
        )
        return {
            "count": len(rows),
            "limit": limit,
            "clubs": [_club_map(row) for row in rows],
            "snapshot": await self._snapshot(),
        }

    async def get_club_context(self, args: dict[str, Any]) -> dict[str, Any]:
        club = await self._require_club(args["clubName"])
        limit = max(1, min(int(args.get("squadLimit") or 50), 250))
        full_squad = await self.database.fetch_all(
            "SELECT * FROM players WHERE LOWER(COALESCE(playing_club,club))=LOWER(:name) "
            "ORDER BY COALESCE(ca,0) DESC, name",
            {"name": club["name"]},
        )
        full_squad = await self._enrich_players(full_squad)
        squad = full_squad[:limit]
        average_ca = round(sum(row.get("ca") or 0 for row in full_squad) / len(full_squad)) if full_squad else 0
        average_pa = round(sum(row.get("pa") or 0 for row in full_squad) / len(full_squad)) if full_squad else 0
        return {
            "club": _club_map(club),
            "squad_summary": {
                "player_count": len(full_squad),
                "average_ca": average_ca,
                "average_pa": average_pa,
                "max_ca": max((row.get("ca") or 0 for row in full_squad), default=0),
                "max_pa": max((row.get("pa") or 0 for row in full_squad), default=0),
                "under_24_high_potential_count": sum(
                    1 for row in full_squad if int(row.get("age") or 99) < 24 and int(row.get("pa") or 0) >= average_pa
                ),
            },
            "squad": [_player_summary(row) for row in squad],
            "snapshot": await self._snapshot(),
        }

    async def find_players(self, args: dict[str, Any]) -> dict[str, Any]:
        filters, params = [], {}
        text_filters = {
            "name": ("name", True),
            "gender": ("gender", False),
            "nationality": ("nationality", False),
            "club": ("COALESCE(playing_club,club)", False),
            "futureTransferClub": ("future_transfer_club", False),
        }
        for argument, (column, contains) in text_filters.items():
            if value := args.get(argument):
                operator = "LIKE" if contains else "="
                filters.append(f"LOWER({column}) {operator} LOWER(:{argument})")
                params[argument] = f"%{value}%" if contains else value
        ranges = {
            "ageMin": ("CAST(age AS INTEGER)", ">="),
            "ageMax": ("CAST(age AS INTEGER)", "<="),
            "caMin": ("ca", ">="),
            "caMax": ("ca", "<="),
            "paMin": ("pa", ">="),
            "paMax": ("pa", "<="),
            "askingPriceMax": ("asking_price", "<="),
            "salaryWeeklyMax": ("salary_weekly_raw", "<="),
            "worldReputationMin": ("world_reputation", ">="),
            "worldReputationMax": ("world_reputation", "<="),
        }
        for argument, (column, operator) in ranges.items():
            if args.get(argument) is not None:
                filters.append(f"COALESCE({column},0) {operator} :{argument}")
                params[argument] = args[argument]
        for argument, column in {
            "transferListed": "transfer_listed",
            "listedForLoan": "listed_for_loan",
            "transferAgreed": "transfer_agreed",
            "injured": "injured",
        }.items():
            if args.get(argument) is not None:
                filters.append(f"COALESCE({column},0)=:{argument}")
                params[argument] = int(args[argument])
        if position := args.get("position"):
            position_column = POSITION_COLUMNS.get(str(position).upper())
            if not position_column:
                raise ValueError(f"Unknown position: {position}")
            filters.append(f"COALESCE({position_column},0)>=:position_minimum")
            params["position_minimum"] = max(1, min(int(args.get("minimumPositionScore") or 15), 20))
        for key, minimum in (args.get("minimumAttributes") or {}).items():
            column = key.lower()
            if not column.replace("_", "").isalnum():
                raise ValueError(f"Unknown attribute: {key}")
            filters.append(f"COALESCE({column},0)>=:attribute_{len(params)}")
            params[f"attribute_{len(params)}"] = minimum
        sort_columns = {
            "pa": "pa",
            "ca": "ca",
            "asking_price": "asking_price",
            "salary": "salary_weekly_raw",
            "age": "CAST(age AS INTEGER)",
            "name": "name",
        }
        sort = sort_columns.get(str(args.get("sortBy") or "pa").lower(), "pa")
        direction = "ASC" if str(args.get("sortDirection") or "desc").lower() == "asc" else "DESC"
        offset = max(0, int(args.get("offset") or 0))
        limit = max(1, min(int(args.get("limit") or 50), 250))
        where = f" WHERE {' AND '.join(filters)}" if filters else ""
        total = await self.database.fetch_one(f"SELECT COUNT(*) AS count FROM players{where}", params)
        rows = await self.database.fetch_all(
            f"SELECT * FROM players{where} ORDER BY {sort} {direction}, name ASC LIMIT :limit OFFSET :offset",
            {**params, "limit": limit, "offset": offset},
        )
        rows = await self._enrich_players(rows)
        detail_level = "full" if str(args.get("detailLevel") or "compact").lower() == "full" else "compact"
        return {
            "count": len(rows),
            "total_matches": total["count"] if total else 0,
            "offset": offset,
            "limit": limit,
            "detail_level": detail_level,
            "players": [(_player_full(row) if detail_level == "full" else _player_summary(row)) for row in rows],
            "snapshot": await self._snapshot(),
        }

    async def get_player_details(self, args: dict[str, Any]) -> dict[str, Any]:
        if args.get("playerUniqueId") is not None:
            rows = await self.database.fetch_all(
                "SELECT * FROM players WHERE unique_id=:id", {"id": args["playerUniqueId"]}
            )
        elif args.get("name"):
            rows = await self.database.fetch_all(
                "SELECT * FROM players WHERE LOWER(name) LIKE LOWER(:name) "
                "ORDER BY CASE WHEN LOWER(name)=LOWER(:exact) THEN 0 ELSE 1 END, "
                "name LIMIT :limit",
                {
                    "name": f"%{args['name']}%",
                    "exact": args["name"],
                    "limit": max(1, min(int(args.get("limit") or 50), 250)),
                },
            )
        else:
            raise ValueError("name or playerUniqueId is required")
        rows = await self._enrich_players(rows)
        return {
            "count": len(rows),
            "limit": max(1, min(int(args.get("limit") or 50), 250)),
            "players": [_player_full(row) for row in rows],
            "snapshot": await self._snapshot(),
        }

    async def find_staff(self, args: dict[str, Any]) -> dict[str, Any]:
        filters, params = [], {}
        for argument in ("name", "gender", "nationality", "club", "division", "job"):
            if value := args.get(argument):
                operator = "LIKE" if argument in {"name", "job"} else "="
                filters.append(f"LOWER({argument}) {operator} LOWER(:{argument})")
                params[argument] = f"%{value}%" if operator == "LIKE" else value
        for argument, column, operator in (
            ("ageMin", "age", ">="),
            ("ageMax", "age", "<="),
            ("caMin", "ca", ">="),
            ("caMax", "ca", "<="),
            ("paMin", "pa", ">="),
            ("paMax", "pa", "<="),
            ("currentReputationMin", "current_reputation", ">="),
            ("worldReputationMin", "world_reputation", ">="),
            ("salaryWeeklyMax", "salary_weekly_raw", "<="),
        ):
            if args.get(argument) is not None:
                filters.append(f"COALESCE({column},0){operator}:{argument}")
                params[argument] = args[argument]
        role = str(args.get("coachingRole") or "").lower()
        if role and role not in STAFF_ROLES:
            raise ValueError(f"Unknown coaching role: {role}")
        where = f" WHERE {' AND '.join(filters)}" if filters else ""
        limit = max(1, min(int(args.get("limit") or 50), 250))
        offset = max(0, int(args.get("offset") or 0))
        rows = await self.database.fetch_all(
            f"SELECT * FROM staff{where} ORDER BY COALESCE(ca,0) DESC,name LIMIT :limit OFFSET :offset",
            {**params, "limit": limit, "offset": offset},
        )
        output = []
        for row in rows:
            ratings = self._staff_scores(row)
            selected_rating = ratings.get(role) if role else None
            best_rating = max(ratings.values(), key=lambda rating: (rating["score_20"], rating["role"]))
            if selected_rating and selected_rating["stars"] < float(args.get("minimumCoachingStars") or 0):
                continue
            item = {
                "staff_unique_id": row.get("unique_id"),
                "name": row.get("name"),
                "job": row.get("job"),
                "club": row.get("club"),
                "division": row.get("division"),
                "nationality": row.get("nationality"),
                "age": row.get("age"),
                "ca": row.get("ca"),
                "pa": row.get("pa"),
                "world_reputation": row.get("world_reputation"),
                "salary_weekly": row.get("salary_weekly_raw"),
                "contract_end_date": row.get("contract_end_date"),
                "best_coaching_role": best_rating,
            }
            if selected_rating:
                item["coaching_role_rating"] = selected_rating
            output.append(item)
        return {
            "count": len(output),
            "limit": limit,
            "offset": offset,
            "total_matches": len(output),
            "staff": output,
            "snapshot": await self._snapshot(),
        }

    def _staff_scores(self, row: dict[str, Any]) -> dict[str, Any]:
        scores: dict[str, Any] = {}
        for role, weights in STAFF_ROLES.items():
            weighted = sum((row.get(attribute) or 0) * weight for attribute, weight in weights.items())
            score = round(weighted / 15.0, 1)
            stars = min(5.0, max(0.5, math.floor(weighted / 60.0 * 2.0 + 1.0 + 1e-9) / 2.0))
            attributes = [
                {
                    "key": key,
                    "label": key.replace("_", " ").title(),
                    "value": row.get(key),
                    "quality": self._staff_quality(float(row.get(key) or 0)),
                    "weight": weight,
                }
                for key, weight in weights.items()
            ]
            scores[role] = {
                "role": role,
                "label": STAFF_ROLE_LABELS[role],
                "score_20": score,
                "stars": stars,
                "quality": self._staff_quality(weighted / 15.0),
                "attributes": attributes,
            }
        return scores

    @staticmethod
    def _staff_quality(score: float) -> str:
        for minimum, label in (
            (20, "Elite"),
            (18, "Outstanding"),
            (15, "Very Good"),
            (12, "Good"),
            (10, "Average"),
            (7, "Competent"),
            (4, "Reasonable"),
        ):
            if score >= minimum:
                return label
        return "Unsuited"

    def _staff_full(self, row: dict[str, Any]) -> dict[str, Any]:
        attribute_names = (
            "authority",
            "attacking",
            "defending",
            "fitness",
            "goalkeeping",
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
        )
        result = {
            "staff_unique_id": row.get("unique_id"),
            "name": row.get("name"),
            "gender": row.get("gender"),
            "nationality": row.get("nationality"),
            "club": row.get("club"),
            "division": row.get("division"),
            "job_id": row.get("job_id"),
            "job": row.get("job"),
            "date_of_birth": row.get("date_of_birth"),
            "age": row.get("age"),
            "salary_weekly": row.get("salary_weekly_raw"),
            "contract_end_date": row.get("contract_end_date"),
            "home_reputation": row.get("home_reputation"),
            "current_reputation": row.get("current_reputation"),
            "world_reputation": row.get("world_reputation"),
            "ca": row.get("ca"),
            "pa": row.get("pa"),
        }
        result.update({name: row.get(name) for name in attribute_names})
        ratings = list(self._staff_scores(row).values())
        result["best_coaching_role"] = max(ratings, key=lambda rating: (rating["score_20"], rating["role"]))
        result["role_ratings"] = ratings
        return result

    async def get_staff_details(self, args: dict[str, Any]) -> dict[str, Any]:
        if args.get("staffUniqueId") is not None:
            rows = await self.database.fetch_all(
                "SELECT * FROM staff WHERE unique_id=:id", {"id": args["staffUniqueId"]}
            )
        elif args.get("name"):
            rows = await self.database.fetch_all(
                "SELECT * FROM staff WHERE LOWER(name) LIKE LOWER(:name) ORDER BY name LIMIT :limit",
                {"name": f"%{args['name']}%", "limit": max(1, min(int(args.get("limit") or 50), 250))},
            )
        else:
            raise ValueError("name or staffUniqueId is required")
        staff = [self._staff_full(row) for row in rows]
        return {
            "count": len(staff),
            "limit": max(1, min(int(args.get("limit") or 50), 250)),
            "staff": staff,
            "snapshot": await self._snapshot(),
        }

    async def get_staff_coaching_roles(self, _args: dict[str, Any]) -> dict[str, Any]:
        return {
            "roles": [
                {
                    "role": role,
                    "label": STAFF_ROLE_LABELS[role],
                    "attributes": [
                        {"key": key, "label": key.replace("_", " ").title(), "weight": weight}
                        for key, weight in weights.items()
                    ],
                }
                for role, weights in STAFF_ROLES.items()
            ],
            "score_formula": "sum(attribute * weight) / 15",
            "star_formula": "FM26 weighted score rounded to the nearest half star, 0.5 to 5.0",
            "quality_scale": [
                {"quality": "Elite", "minimum": 20, "maximum": 20},
                {"quality": "Outstanding", "minimum": 18, "maximum": 19},
                {"quality": "Very Good", "minimum": 15, "maximum": 17},
                {"quality": "Good", "minimum": 12, "maximum": 14},
                {"quality": "Average", "minimum": 10, "maximum": 11},
                {"quality": "Competent", "minimum": 7, "maximum": 9},
                {"quality": "Reasonable", "minimum": 4, "maximum": 6},
                {"quality": "Unsuited", "minimum": 1, "maximum": 3},
            ],
            "snapshot": await self._snapshot(),
        }

    async def get_role_attributes(self, args: dict[str, Any]) -> dict[str, Any]:
        filters, params = [], {}
        for argument, column in {
            "phase": "r.phase",
            "positionGroup": "r.position_group",
            "roleName": "r.role_name",
        }.items():
            if value := args.get(argument):
                filters.append(f"LOWER({column}) {'LIKE' if argument == 'roleName' else '='} LOWER(:{argument})")
                params[argument] = f"%{value}%" if argument == "roleName" else value
        where = f" WHERE {' AND '.join(filters)}" if filters else ""
        rows = await self.database.fetch_all(
            "SELECT r.game,r.position_group,r.role_name,r.phase,a.attribute_name,"
            "ra.attribute_priority,ra.sort_order FROM fm_role r "
            "JOIN fm_role_attribute ra ON ra.role_id=r.id "
            "JOIN fm_attribute a ON a.id=ra.attribute_id" + where + " ORDER BY r.role_name,ra.sort_order LIMIT :limit",
            {**params, "limit": max(1, min(int(args.get("limit") or 50), 250))},
        )
        grouped: dict[tuple[Any, ...], dict[str, Any]] = {}
        for row in rows:
            key = (row["game"], row["position_group"], row["role_name"], row["phase"])
            role = grouped.setdefault(
                key,
                {
                    "game": key[0],
                    "position_group": key[1],
                    "role_name": key[2],
                    "phase": key[3],
                    "primary_attributes": [],
                    "secondary_attributes": [],
                },
            )
            role[f"{row['attribute_priority']}_attributes"].append(row["attribute_name"])
        limit = max(1, min(int(args.get("limit") or 50), 250))
        return {
            "count": len(grouped),
            "limit": limit,
            "filters": {
                "phase": args.get("phase"),
                "position_group": args.get("positionGroup"),
                "role_name": args.get("roleName"),
            },
            "roles": list(grouped.values()),
            "usage": (
                "Compare a player's ATTRIBUTES from fm26_get_player_details with primary_attributes and "
                "secondary_attributes. Primary attributes matter most for the role."
            ),
            "snapshot": await self._snapshot(),
        }

    async def update_recruitment_case(self, args: dict[str, Any]) -> dict[str, Any]:
        player = await self.database.fetch_one(
            "SELECT * FROM players WHERE unique_id=:id", {"id": args["playerUniqueId"]}
        )
        if player is None:
            raise ValueError(f"player not found for UNIQUE_ID: {args['playerUniqueId']}")
        managed_club = self.web_state.managed_club if self.web_state is not None else None
        career_key = managed_club.career_key if managed_club is not None else None
        if not career_key:
            raise ValueError("current career identity is unavailable; refresh FM26 data before recording evidence")
        metadata = await self.database.fetch_one("SELECT meta_value FROM load_metadata WHERE meta_key='game_date'")
        game_date = str(metadata["meta_value"]) if metadata and metadata.get("meta_value") else None
        observed = str(args.get("observedGameDate") or game_date or "")
        try:
            observed_date = date.fromisoformat(observed)
        except ValueError as exc:
            raise ValueError("observedGameDate must be an ISO date in YYYY-MM-DD format") from exc
        valid = str(args.get("validUntilGameDate") or (observed_date + timedelta(days=30)).isoformat())
        try:
            valid_date = date.fromisoformat(valid)
        except ValueError as exc:
            raise ValueError("validUntilGameDate must be an ISO date in YYYY-MM-DD format") from exc
        if valid_date < observed_date:
            raise ValueError("validUntilGameDate cannot be before observedGameDate")
        existing = await self.database.fetch_one(
            "SELECT * FROM recruitment_case WHERE career_key=:career AND player_unique_id=:id",
            {"career": career_key, "id": args["playerUniqueId"]},
        )
        values = {
            "career": career_key,
            "id": args["playerUniqueId"],
            "interest": args.get("interestStatus") or (existing or {}).get("interest_status") or "unknown",
            "stage": args.get("dealStage") or (existing or {}).get("deal_stage") or "monitoring",
            "fee": args.get("quotedFee") if args.get("quotedFee") is not None else (existing or {}).get("quoted_fee"),
            "wage": (
                args.get("quotedWeeklyWage")
                if args.get("quotedWeeklyWage") is not None
                else (existing or {}).get("quoted_weekly_wage")
            ),
            "note": args.get("note") if args.get("note") is not None else (existing or {}).get("note"),
            "source": args.get("source") or (existing or {}).get("source") or "user",
            "observed": observed,
            "valid": valid,
            "updated": datetime.now(UTC).isoformat(),
        }
        await self.database.execute(
            "INSERT INTO recruitment_case("
            "career_key,player_unique_id,interest_status,deal_stage,quoted_fee,"
            "quoted_weekly_wage,note,source,observed_game_date,valid_until_game_date,updated_at"
            ") VALUES(:career,:id,:interest,:stage,:fee,:wage,:note,:source,:observed,:valid,:updated) "
            "ON CONFLICT(career_key,player_unique_id) DO UPDATE SET "
            "interest_status=excluded.interest_status,deal_stage=excluded.deal_stage,"
            "quoted_fee=excluded.quoted_fee,quoted_weekly_wage=excluded.quoted_weekly_wage,"
            "note=excluded.note,source=excluded.source,observed_game_date=excluded.observed_game_date,"
            "valid_until_game_date=excluded.valid_until_game_date,updated_at=excluded.updated_at",
            values,
        )
        row = await self.database.fetch_one(
            "SELECT * FROM recruitment_case WHERE career_key=:career AND player_unique_id=:id", values
        )
        return {
            "snapshot": await self._snapshot(),
            "case": self._recruitment_case_map(row or {}, player, career_key, game_date),
        }

    @staticmethod
    def _recruitment_case_map(
        row: dict[str, Any], player: dict[str, Any] | None, current_career: str | None, game_date: str | None
    ) -> dict[str, Any]:
        effective = True
        reason = "current_career_and_within_validity"
        if not current_career:
            effective, reason = False, "current_career_unavailable"
        elif row.get("career_key") == "legacy":
            effective, reason = False, "legacy_unscoped"
        elif row.get("career_key") != current_career:
            effective, reason = False, "different_career"
        else:
            try:
                current = date.fromisoformat(str(game_date))
                observed = date.fromisoformat(str(row.get("observed_game_date")))
                valid = date.fromisoformat(str(row.get("valid_until_game_date")))
                if current < observed:
                    effective, reason = False, "save_date_before_observation"
                elif current > valid:
                    effective, reason = False, "expired"
            except ValueError:
                effective, reason = False, "invalid_or_missing_validity_date"
        return {
            "career_key": row.get("career_key"),
            "player_unique_id": row.get("player_unique_id"),
            "name": player.get("name") if player else None,
            "club": (
                player.get("player_club")
                or player.get("playing_club")
                or player.get("player_fallback_club")
                or player.get("club")
            )
            if player
            else None,
            "interest_status": row.get("interest_status"),
            "deal_stage": row.get("deal_stage"),
            "quoted_fee": row.get("quoted_fee"),
            "quoted_weekly_wage": row.get("quoted_weekly_wage"),
            "note": row.get("note"),
            "source": row.get("source"),
            "observed_game_date": row.get("observed_game_date"),
            "valid_until_game_date": row.get("valid_until_game_date"),
            "updated_at": row.get("updated_at"),
            "effective": effective,
            "effective_reason": reason,
            "stale": not effective,
        }

    async def get_recruitment_board(self, _args: dict[str, Any]) -> dict[str, Any]:
        rows = await self.database.fetch_all(
            "SELECT rc.*, p.name AS player_name, p.playing_club AS player_club, "
            "p.club AS player_fallback_club FROM recruitment_case rc "
            "LEFT JOIN players p ON p.unique_id=rc.player_unique_id "
            "ORDER BY rc.updated_at DESC, rc.player_unique_id"
        )
        metadata = await self.database.fetch_one("SELECT meta_value FROM load_metadata WHERE meta_key='game_date'")
        game_date = str(metadata["meta_value"]) if metadata and metadata.get("meta_value") else None
        managed = self.web_state.managed_club if self.web_state is not None else None
        career = managed.career_key if managed is not None else None
        cases = [
            self._recruitment_case_map(
                row,
                {**row, "name": row.get("player_name")},
                career,
                game_date,
            )
            for row in rows
        ]
        return {"snapshot": await self._snapshot(), "count": len(cases), "cases": cases}

    async def get_data_status(self, args: dict[str, Any]) -> dict[str, Any]:
        snapshot = await self._snapshot()
        metadata_rows = await self.database.fetch_all("SELECT meta_key,meta_value FROM load_metadata")
        metadata = {row["meta_key"]: row["meta_value"] for row in metadata_rows}
        staff = await self.database.fetch_one("SELECT COUNT(*) AS count FROM staff")
        managed_club = self.web_state.managed_club if self.web_state is not None else None
        tactic = self.web_state.tactic if self.web_state is not None else None
        tactic_definition = dict(tactic.definition) if tactic and tactic.definition else None
        if tactic_definition is not None:
            tactic_definition.pop("title", None)
        snapshot.update(
            {
                "fm_pid": int(metadata["fm_pid"]) if str(metadata.get("fm_pid", "")).isdigit() else None,
                "fm_build": (
                    int(metadata["fm_build"])
                    if str(metadata.get("fm_build", "")).isdigit()
                    else int(str(metadata.get("fm_build", "0")).split(".")[0]) * 100
                ),
                "staff": staff["count"] if staff else 0,
                "managed_club": managed_club.club_name if managed_club and managed_club.available() else None,
                "managed_club_state": "available" if managed_club and managed_club.available() else "unavailable",
                "tactic": tactic.title if tactic and tactic.active else None,
                "tactic_fingerprint": tactic.fingerprint if tactic and tactic.active else None,
                "tactic_version": tactic.version if tactic and tactic.active else None,
                "tactic_definition": tactic_definition if tactic and tactic.active else None,
            }
        )
        if not args.get("probeLive", True):
            snapshot["live_probe"] = "not_requested"
            return snapshot
        snapshot["live_probe"] = "unavailable"
        snapshot["stale"] = None
        snapshot["freshness"] = "unverified"
        snapshot["stale_reasons"] = ["live_probe_unavailable"]
        return snapshot

    async def refresh_data(self, _args: dict[str, Any]) -> dict[str, Any]:
        raise ValueError("fm.exe process not found")

    async def create_shortlist_file(self, args: dict[str, Any]) -> dict[str, Any]:
        from fm_ai.tactic.shortlist import write_shortlist

        unique_ids = list(dict.fromkeys(args["playerUniqueIds"]))
        placeholders = ",".join(f":id{index}" for index in range(len(unique_ids)))
        params = {f"id{index}": value for index, value in enumerate(unique_ids)}
        rows = await self.database.fetch_all(
            f"SELECT unique_id,name FROM players WHERE unique_id IN ({placeholders})", params
        )
        by_id = {row["unique_id"]: row for row in rows}
        missing = [value for value in unique_ids if value not in by_id]
        if missing:
            raise ValueError(f"Unknown FM26 player unique IDs in the loaded save: {missing}")
        directory = self.data_directory / "shortlists"
        directory.mkdir(parents=True, exist_ok=True)
        stem = self._safe_name(args["shortlistName"])
        output = directory / f"{stem}.fmf"
        suffix = 2
        while output.exists():
            output = directory / f"{stem}-{suffix}.fmf"
            suffix += 1
        write_shortlist(output, args["shortlistName"], unique_ids)
        return {
            "name": args["shortlistName"].strip(),
            "file_path": str(output.resolve()),
            "file_size": output.stat().st_size,
            "player_count": len(unique_ids),
            "players": [by_id[value]["name"] for value in unique_ids],
            "player_unique_ids": unique_ids,
            "next_step": "In FM26, open Scouting > Shortlists and import this .fmf file.",
            "snapshot": await self._snapshot(),
        }

    @staticmethod
    def _safe_name(value: str) -> str:
        safe = re.sub(r"[\\/:*?\"<>|\x00-\x1f\x7f]", "_", value.strip())
        safe = re.sub(r"\s+", " ", safe)
        if safe in {"", ".", ".."}:
            return "fm-ai-shortlist"
        return safe[:120].strip()

    async def transfer_shortlist(self, args: dict[str, Any]) -> dict[str, Any]:
        from fm_ai.mcp.algorithms.recruitment import (
            Willingness,
            decision_score,
            decision_score_components,
            effective_potential,
            estimate_willingness,
            excludes_candidate,
            parse_period,
            parse_willingness,
            price_fit_label,
            timedelta_to_iso_period,
            verified_interest,
        )

        club_name = args["managingClub"]
        club = await self._require_club(club_name)
        position = args.get("position")
        role_name = args.get("roleName")
        phase = args.get("phase")
        minimum_position_score = max(1, min(20, int(args.get("minimumPositionScore") or 15))) if position else 1
        max_age = args.get("maxAge")
        min_ca = args.get("minCurrentAbility")
        min_pa = args.get("minPotentialAbility")
        max_price = args.get("maxAskingPrice")
        max_salary = args.get("maxWeeklySalary")
        reputation_margin = max(0, int(args.get("reputationMargin") or 750))
        min_time = parse_period(args.get("minimumTimeAtCurrentClub"), 1)
        min_willingness = parse_willingness(args.get("minimumEstimatedWillingness"), Willingness.LOW)
        transfer_listed_filter = args.get("transferListed")
        loan_listed_filter = args.get("listedForLoan")
        transfer_agreed = args.get("transferAgreed", False)
        injured_filter = args.get("injured")
        limit = max(1, min(30, int(args.get("limit") or 8)))

        all_players = await self.database.fetch_all("SELECT * FROM players")
        clubs = {row["name"].lower(): row for row in await self.database.fetch_all("SELECT * FROM clubs")}
        squad = [
            p for p in all_players if str(p.get("playing_club") or p.get("club") or "").lower() == club_name.lower()
        ]
        position_squad = squad
        if position:
            position_squad = [p for p in squad if position_score(p, position) >= minimum_position_score]
        budget = max(0, int(club.get("transfer_budget") or 0))
        price_cap = max(0, int(max_price)) if max_price is not None else budget
        wage_ceiling = (
            max(0, int(max_salary))
            if max_salary is not None
            else self._infer_wage_ceiling(squad, int(club.get("payroll_budget") or 0))
        )
        benchmark_ca = self._first_team_average_ca(position_squad)
        evidence_rows = await self.database.fetch_all("SELECT * FROM recruitment_case")
        evidence = {row["player_unique_id"]: row for row in evidence_rows}

        position_spec = position
        excluded_by_price = 0
        excluded_by_willingness = 0
        excluded_by_evidence = 0
        scored: list[dict[str, Any]] = []
        for player in all_players:
            if str(player.get("playing_club") or player.get("club") or "").lower() == club_name.lower():
                continue
            if (
                club.get("gender")
                and player.get("gender")
                and str(club["gender"]).lower() != str(player["gender"]).lower()
            ):
                continue
            try:
                age = int(player["age"]) if player.get("age") is not None else None
            except (TypeError, ValueError):
                age = None
            if max_age is not None and age is not None and age > int(max_age):
                continue
            if min_ca is not None and int(player.get("ca") or 0) < int(min_ca):
                continue
            if min_pa is not None and int(player.get("pa") or 0) < int(min_pa):
                continue
            tl = bool(player.get("transfer_listed"))
            if transfer_listed_filter is not None and tl != bool(transfer_listed_filter):
                continue
            ll = bool(player.get("listed_for_loan"))
            if loan_listed_filter is not None and ll != bool(loan_listed_filter):
                continue
            if bool(player.get("transfer_agreed")) != bool(transfer_agreed):
                continue
            if injured_filter is not None and bool(player.get("injured")) != bool(injured_filter):
                continue
            candidate_pos = (
                position_score(player, position_spec) if position_spec else self._best_position_score(player)
            )
            if candidate_pos < minimum_position_score:
                continue
            asking = int(player.get("asking_price") or 0)
            price_known = asking > 0
            free_agent = not str(player.get("club") or "").strip()
            if price_known and asking > price_cap:
                excluded_by_price += 1
                continue
            if max_salary is not None and int(player.get("salary_weekly_raw") or 0) > int(max_salary):
                continue
            source_club = clubs.get(str(player.get("club") or "").lower())
            ev = evidence.get(player["unique_id"])
            if excludes_candidate(ev):
                excluded_by_evidence += 1
                continue
            if verified_interest(ev):
                will = Willingness.HIGH
            else:
                will = estimate_willingness(
                    player,
                    club,
                    source_club,
                    reputation_margin,
                    min_time,
                )
            if will > min_willingness:
                excluded_by_willingness += 1
                continue
            score = decision_score(
                player,
                candidate_pos,
                benchmark_ca,
                price_known,
                free_agent,
                price_cap,
                wage_ceiling,
                will,
                None,
            )
            scored.append(
                {
                    "player": player,
                    "source_club": source_club,
                    "position_score": candidate_pos,
                    "role_fit": None,
                    "willingness": will,
                    "price_known": price_known,
                    "free_agent": free_agent,
                    "evidence": ev,
                    "score": score,
                }
            )
        scored.sort(key=lambda c: (-c["score"], -int(c["player"].get("pa") or 0)))

        def _age_curve(p: dict[str, Any]) -> str:
            try:
                a = int(p.get("age") or 0)
            except (TypeError, ValueError):
                return "unknown"
            if a <= 23:
                return "developing"
            if a <= 28:
                return "prime"
            if a <= 31:
                return "experienced"
            return "declining"

        def _signals(c: dict[str, Any]) -> list[str]:
            p = c["player"]
            signals: list[str] = []
            signals.append("natural_position" if c["position_score"] >= 18 else "accomplished_position")
            ca_diff = int(p.get("ca") or 0) - benchmark_ca
            if benchmark_ca > 0:
                sign = "+" if ca_diff >= 0 else ""
                signals.append(f"ca_vs_squad:{sign}{ca_diff}")
            up = effective_potential(p) - int(p.get("ca") or 0)
            sign = "+" if up >= 0 else ""
            signals.append(f"development_upside:{sign}{up}")
            if c["free_agent"]:
                signals.append("free_agent")
            elif c["price_known"]:
                signals.append("price_known")
            else:
                signals.append("price_unknown")
            if p.get("transfer_listed"):
                signals.append("transfer_listed")
            if p.get("listed_for_loan"):
                signals.append("loan_listed")
            if p.get("injured"):
                signals.append("injured")
            return signals

        def _recommendation(
            rank: int,
            c: dict[str, Any],
        ) -> dict[str, Any]:
            p = c["player"]
            ev = c["evidence"]
            source_club = c["source_club"]
            try:
                age_val = int(p["age"]) if p.get("age") is not None else None
            except (TypeError, ValueError):
                age_val = None
            ep = effective_potential(p)
            components = decision_score_components(
                p,
                c["position_score"],
                benchmark_ca,
                price_cap,
                wage_ceiling,
                c["willingness"],
                c["free_agent"],
                c["price_known"],
                c["role_fit"],
            )
            verified = verified_interest(ev)
            return {
                "rank": rank,
                "score": c["score"],
                "score_components": components,
                "player_unique_id": p.get("unique_id"),
                "name": p.get("name"),
                "age": age_val,
                "nationality": p.get("nationality"),
                "club": p.get("club"),
                "position_score": c["position_score"],
                "ca": p.get("ca"),
                "pa": p.get("pa"),
                "development_upside": ep - int(p.get("ca") or 0),
                "age_curve": _age_curve(p),
                "ca_vs_squad_position_avg": int(p.get("ca") or 0) - benchmark_ca,
                "asking_price": int(p.get("asking_price") or 0) or None,
                "price_fit": price_fit_label(p, budget, price_cap),
                "salary_weekly": int(p.get("salary_weekly_raw") or 0) or None,
                "wage_fit": (int(p.get("salary_weekly_raw") or 0) <= wage_ceiling),
                "estimated_willingness": c["willingness"].name.lower(),
                "willingness": c["willingness"].name.lower(),
                "willingness_source": ("verified_recruitment_case" if verified else "heuristic"),
                "willingness_confidence": "high" if verified else "low",
                "recruitment_evidence": self._evidence_map(ev),
                "player_reputation": self._highest_reputation(p),
                "reputation_gap": (self._highest_reputation(p) - int(club.get("reputation") or 0)),
                "source_club_reputation": (int(source_club.get("reputation") or 0) if source_club else None),
                "joined_club": p.get("joined_club_date"),
                "contract_end": p.get("contract_end_date"),
                "transfer_listed": bool(p.get("transfer_listed")),
                "loan_listed": bool(p.get("listed_for_loan")),
                "injured": bool(p.get("injured")),
                "signals": _signals(c),
            }

        candidates = [_recommendation(i + 1, c) for i, c in enumerate(scored[:limit])]
        position_benchmark: dict[str, Any] = {
            "position": position or "any",
            "players": len(position_squad),
            "average_ca": (
                int(round(sum(int(p.get("ca") or 0) for p in position_squad) / max(1, len(position_squad))))
                if position_squad
                else 0
            ),
            "first_team_average_ca": benchmark_ca,
            "best_ca": max((int(p.get("ca") or 0) for p in position_squad), default=0),
            "current_options": [],
        }
        sorted_squad = sorted(
            position_squad,
            key=lambda p: -int(p.get("ca") or 0),
        )
        for p in sorted_squad[:6]:
            opt: dict[str, Any] = {
                "name": p.get("name"),
                "age": (int(p["age"]) if p.get("age") is not None else None),
                "ca": p.get("ca"),
                "pa": p.get("pa"),
                "salary_weekly": int(p.get("salary_weekly_raw") or 0) or None,
            }
            if position:
                opt["position_score"] = position_score(p, position)
            position_benchmark["current_options"].append(opt)

        club_map = {
            "name": club.get("name"),
            "competition": club.get("competition"),
            "nation": club.get("nation"),
            "gender": club.get("gender"),
            "reputation": club.get("reputation"),
            "balance": club.get("balance"),
            "transfer_budget": club.get("transfer_budget"),
            "payroll_budget_weekly": club.get("payroll_budget"),
        }
        criteria: dict[str, Any] = {
            "position": position,
            "minimum_position_score": (minimum_position_score if position else None),
            "role": role_name,
            "phase": phase,
            "max_age": max_age,
            "min_ca": min_ca,
            "min_pa": min_pa,
            "max_asking_price": price_cap,
            "club_transfer_budget": budget,
            "weekly_wage_ceiling": wage_ceiling,
            "reputation_margin": reputation_margin,
            "minimum_time_at_current_club": timedelta_to_iso_period(min_time),
            "minimum_estimated_willingness": min_willingness.name.lower(),
            "transfer_listed": transfer_listed_filter,
            "listed_for_loan": loan_listed_filter,
            "transfer_agreed": bool(transfer_agreed),
            "injured": injured_filter,
        }
        criteria = {k: v for k, v in criteria.items() if v is not None}
        return {
            "club": club_map,
            "criteria": criteria,
            "position_benchmark": position_benchmark,
            "candidate_pool_count": len(scored),
            "exclusions": {
                "over_price_ceiling": excluded_by_price,
                "below_estimated_willingness": excluded_by_willingness,
                "verified_recruitment_blocker": excluded_by_evidence,
            },
            "returned": len(candidates),
            "candidates": candidates,
            "guidance": TRANSFER_GUIDANCE,
            "snapshot": await self._snapshot(),
        }

    @staticmethod
    def _infer_wage_ceiling(
        squad: list[dict[str, Any]],
        payroll_budget: int = 0,
    ) -> int:
        """Mirror Java inferredWeeklyWageCeiling."""
        if not squad:
            return 0
        current_max = max(
            (int(p.get("salary_weekly_raw") or 0) for p in squad),
            default=0,
        )
        squad_structure = round(current_max * 1.25)
        payroll_structure = 0 if not squad else (payroll_budget // len(squad)) * 2
        return max(squad_structure, payroll_structure)

    @staticmethod
    def _first_team_average_ca(squad: list[dict[str, Any]]) -> int:
        cas = sorted((int(p.get("ca") or 0) for p in squad), reverse=True)[:5]
        return int(round(sum(cas) / len(cas))) if cas else 0

    @staticmethod
    def _highest_reputation(player: dict[str, Any]) -> int:
        return max(
            int(player.get("current_reputation") or 0),
            int(player.get("home_reputation") or 0),
            int(player.get("world_reputation") or 0),
        )

    async def compare_players(self, args: dict[str, Any]) -> dict[str, Any]:
        ids = args["playerUniqueIds"]
        if len(ids) < 2 or len(ids) > 8:
            raise ValueError("between 2 and 8 playerUniqueIds are required")
        params = {f"id{i}": value for i, value in enumerate(ids)}
        rows = await self.database.fetch_all(
            f"SELECT * FROM players WHERE unique_id IN ({','.join(':' + key for key in params)})", params
        )
        ordered = {row["unique_id"]: row for row in rows}
        missing = [value for value in ids if value not in ordered]
        if missing:
            raise ValueError(f"player not found for UNIQUE_ID: {missing[0]}")
        club_name = args.get("managingClub") or self._managed_club_name()
        if not club_name:
            raise ValueError("managingClub is required because the current managed club is unavailable")
        club = await self._require_club(club_name)
        squad = await self.database.fetch_all(
            "SELECT * FROM players WHERE LOWER(COALESCE(playing_club,club))=LOWER(:club)", {"club": club_name}
        )
        first_team = sorted((int(row.get("ca") or 0) for row in squad), reverse=True)[:11]
        benchmark = int(round(sum(first_team) / len(first_team))) if first_team else 0
        tactic = self.web_state.tactic if self.web_state is not None else None
        if tactic is not None and (not tactic.active or tactic.definition is None):
            tactic = None
        weights, attributes = await self._role_fit_context()
        definition = tactic.definition if tactic is not None else None
        raw_slots = cast(list[dict[str, Any]], definition.get("slots", [])) if definition else []
        requested = args.get("tacticSlot")
        if requested is not None:
            raw_slots = [slot for slot in raw_slots if int(slot["slot"]) == int(requested)]
            if not raw_slots:
                raise ValueError(f"tacticSlot is outside the loaded tactic: {requested}")
        source_clubs = {row["name"].lower(): row for row in await self.database.fetch_all("SELECT * FROM clubs")}
        budget = max(0, int(club.get("transfer_budget") or 0))
        comparisons: list[dict[str, Any]] = []
        for player_id in ids:
            player = ordered[player_id]
            fits = [
                slot_fit(player, slot, role_weights=weights, role_attributes=attributes).to_map() for slot in raw_slots
            ]
            fit = max(fits, key=lambda value: float(value["overall"])) if fits else None
            fit_score = float(fit["overall"]) if fit else self._best_position_score(player) / 20.0 * 100
            development = self._development(player, source_clubs)
            affordability_score = self._affordability_score(player, budget)
            decision = self._round1(
                fit_score * 0.55
                + min(100, int(player.get("ca") or 0) / 2.0) * 0.25
                + float(development["score"]) * 0.10
                + affordability_score * 0.10
            )
            row = self._decision_compact(player)
            row.update(
                {
                    "decision_score": decision,
                    "score_components": {
                        "tactic_or_position_fit": self._round1(fit_score),
                        "current_ability": self._round1(min(100, int(player.get("ca") or 0) / 2.0)),
                        "development_outlook": development["score"],
                        "affordability": affordability_score,
                    },
                    "ca_vs_squad_first_team": int(player.get("ca") or 0) - benchmark,
                    "tactic_fit": fit,
                    "affordability": self._affordability(player, budget),
                    "development": development,
                    "risks": self._decision_risks(player),
                    "recruitment_evidence": {"available": False},
                }
            )
            comparisons.append(row)
        comparisons.sort(key=lambda row: -float(row["decision_score"]))
        return {
            "snapshot": await self._snapshot(),
            "club": club_name,
            "tactic": definition.get("name") if definition else None,
            "tactic_fingerprint": tactic.fingerprint if tactic else None,
            "requested_slot": requested,
            "players": comparisons,
            "recommendation": comparisons[0]["name"] if comparisons else None,
            "guidance": (
                "Scores are deterministic comparisons. Expected transfer fees, wage demands and willingness "
                "remain unknown unless verified evidence is present."
            ),
        }

    def _managed_club_name(self) -> str | None:
        managed = self.web_state.managed_club if self.web_state is not None else None
        return managed.club_name if managed is not None and managed.available() else None

    async def _role_fit_context(self) -> tuple[dict[Any, dict[str, int]], tuple[RoleAttributeRow, ...]]:
        rows = await self.database.fetch_all(
            "SELECT r.position_group,r.role_name,r.phase,a.attribute_name,ra.attribute_priority "
            "FROM fm_role r JOIN fm_role_attribute ra ON ra.role_id=r.id "
            "JOIN fm_attribute a ON a.id=ra.attribute_id"
        )
        attributes = tuple(
            RoleAttributeRow(
                str(row["position_group"]),
                str(row["role_name"]),
                str(row["phase"]),
                str(row["attribute_priority"]),
                str(row["attribute_name"]),
            )
            for row in rows
        )
        return build_role_weights(attributes), attributes

    @staticmethod
    def _round1(value: float) -> float:
        return math.floor(value * 10.0 + 0.5) / 10.0

    @staticmethod
    def _best_position_score(player: dict[str, Any]) -> int:
        return max((int(player.get(column) or 0) for column in POSITION_COLUMNS.values()), default=0)

    @staticmethod
    def _decision_compact(player: dict[str, Any]) -> dict[str, Any]:
        from fm_ai.web.filters import position_text

        try:
            age = int(player["age"]) if player.get("age") is not None else None
        except (TypeError, ValueError):
            age = None
        asking_price = int(player.get("asking_price") or 0)
        return {
            "player_unique_id": player.get("unique_id"),
            "name": player.get("name"),
            "age": age,
            "nationality": player.get("nationality"),
            "club": player.get("club"),
            "playing_club": player.get("playing_club"),
            "position_text": position_text(player),
            "ca": player.get("ca"),
            "pa": player.get("pa"),
            "asking_price": asking_price or None,
            "salary_weekly": player.get("salary_weekly_raw"),
            "contract_end": player.get("contract_end_date"),
            "injured": bool(player.get("injured")),
            "transfer_agreed": bool(player.get("transfer_agreed")),
        }

    def _development(self, player: dict[str, Any], clubs: dict[str, dict[str, Any]]) -> dict[str, Any]:
        try:
            age = int(player["age"])
        except (KeyError, TypeError, ValueError):
            age = None
        age_score = (
            50
            if age is None
            else 100
            if age <= 20
            else 85
            if age <= 23
            else 55
            if age <= 26
            else 25
            if age <= 29
            else 5
        )
        personality = (
            sum(int(player.get(key) or 0) for key in ("professionalism", "determination", "ambition")) // 3 * 5
        )
        gap = int(player.get("pa") or 0) - int(player.get("ca") or 0)
        source = clubs.get(str(player.get("club") or "").lower())
        facilities = 50
        if source is not None:
            facilities = (
                sum(int(source.get(key) or 0) for key in ("training_facilities", "youth_facilities", "youth_coaching"))
                // 3
                * 5
            )
        score = self._round1(
            age_score * 0.35 + personality * 0.30 + min(100, max(0, gap) * 2) * 0.25 + facilities * 0.10
        )
        return {
            "score": score,
            "band": "strong" if score >= 75 else "moderate" if score >= 50 else "limited",
            "ca_pa_gap": gap,
            "components": {"age": age_score, "personality": personality, "facilities": facilities},
            "confidence": "medium",
            "source": "heuristic",
            "limitations": "Does not include minutes played, training performance or coaching assignment.",
        }

    def _affordability_score(self, player: dict[str, Any], budget: int) -> float:
        if not str(player.get("club") or "").strip():
            return 100.0
        price = int(player.get("asking_price") or 0)
        if price == 0:
            return 35.0
        if budget <= 0:
            return 0.0
        return self._round1(max(0.0, min(100.0, (1.0 - price / budget) * 100.0)))

    @staticmethod
    def _affordability(player: dict[str, Any], budget: int) -> dict[str, Any]:
        price = int(player.get("asking_price") or 0)
        return {
            "asking_price": price or None,
            "transfer_budget": budget,
            "status": "unknown" if price == 0 else "within_budget" if price <= budget else "requires_sales",
        }

    @staticmethod
    def _decision_risks(player: dict[str, Any]) -> list[str]:
        risks: list[str] = []
        if player.get("injured"):
            risks.append("currently_injured")
        if int(player.get("injury_proneness") or 0) >= 15:
            risks.append("high_injury_proneness")
        consistency = int(player.get("consistency") or 0)
        if 0 < consistency <= 10:
            risks.append("low_consistency")
        important = int(player.get("important_matches") or 0)
        if 0 < important <= 10:
            risks.append("low_important_matches")
        if player.get("transfer_agreed"):
            risks.append("future_transfer_agreed")
        if int(player.get("asking_price") or 0) == 0 and str(player.get("club") or "").strip():
            risks.append("asking_price_unknown")
        return risks

    async def find_replacements(self, args: dict[str, Any]) -> dict[str, Any]:
        has_position = bool(args.get("actualPosition"))
        has_slot = args.get("tacticSlot") is not None
        if has_position == has_slot:
            raise ValueError("supply exactly one of actualPosition or tacticSlot")
        club_name = args.get("managingClub") or self._managed_club_name()
        if not club_name:
            raise ValueError("managingClub is required because the current managed club is unavailable")
        club = await self._require_club(club_name)
        players = await self.database.fetch_all("SELECT * FROM players")
        by_id = {row["unique_id"]: row for row in players}
        reference = by_id.get(args["referencePlayerUniqueId"])
        if reference is None:
            raise ValueError(f"player not found for UNIQUE_ID: {args['referencePlayerUniqueId']}")
        tactic = self.web_state.tactic if self.web_state is not None else None
        definition = tactic.definition if tactic is not None and tactic.active else None
        slot: dict[str, Any] | None = None
        if args.get("tacticSlot") is not None:
            slot = (
                next(
                    (
                        value
                        for value in cast(list[dict[str, Any]], definition.get("slots", []))
                        if int(value["slot"]) == int(args["tacticSlot"])
                    ),
                    None,
                )
                if definition
                else None
            )
            if slot is None:
                raise ValueError(f"tacticSlot is outside the loaded tactic: {args['tacticSlot']}")
        position = (
            normalized_position(str(args["actualPosition"])) if slot is None else self._slot_primary_position(slot)
        )
        minimum = max(1, min(20, int(args.get("minimumPositionScore") or 15)))
        limit = max(1, min(30, int(args.get("limit") or 8)))
        budget = max(0, int(club.get("transfer_budget") or 0))
        source_clubs = {row["name"].lower(): row for row in await self.database.fetch_all("SELECT * FROM clubs")}
        evidence_rows = await self.database.fetch_all("SELECT * FROM recruitment_case")
        evidence = {row["player_unique_id"]: row for row in evidence_rows}
        weights, attributes = await self._role_fit_context()
        candidates: list[dict[str, Any]] = []
        for player in players:
            if player["unique_id"] == reference["unique_id"]:
                continue
            if (
                club.get("gender")
                and player.get("gender")
                and str(club["gender"]).lower() != str(player["gender"]).lower()
            ):
                continue
            if str(player.get("playing_club") or player.get("club") or "").lower() == club_name.lower():
                continue
            try:
                age = int(player["age"]) if player.get("age") is not None else None
            except (TypeError, ValueError):
                age = None
            if args.get("maxAge") is not None and age is not None and age > int(args["maxAge"]):
                continue
            if args.get("minCurrentAbility") is not None and int(player.get("ca") or 0) < int(
                args["minCurrentAbility"]
            ):
                continue
            fit = slot_fit(player, slot, role_weights=weights, role_attributes=attributes).to_map() if slot else None
            viable = (
                position_score(player, position) >= minimum if slot is None else fit is not None and bool(fit["viable"])
            )
            if not viable:
                continue
            price = int(player.get("asking_price") or 0)
            if args.get("maxAskingPrice") is not None and price > 0 and price > max(0, int(args["maxAskingPrice"])):
                continue
            if player.get("transfer_agreed"):
                continue
            case = evidence.get(player["unique_id"])
            if case and (
                case.get("interest_status") == "not_interested"
                or case.get("deal_stage") in {"contract_rejected", "joining_other_club", "joined", "dismissed"}
            ):
                continue
            similarity = profile_similarity(reference, player, slot=slot, position=None if slot else position)
            ca_score = (
                max(0.0, min(1.0, (int(player.get("ca") or 0) - int(reference.get("ca") or 0) + 40.0) / 80.0)) * 100
            )
            potential = min(100.0, int(player.get("pa") or 0) / 2.0)
            candidate_age = age
            try:
                reference_age = int(reference["age"]) if reference.get("age") is not None else None
            except (TypeError, ValueError):
                reference_age = None
            age_score = (
                50.0
                if candidate_age is None or reference_age is None
                else 100.0
                if candidate_age <= reference_age
                else max(0.0, 100.0 - (candidate_age - reference_age) * 10.0)
            )
            score = self._round1(
                similarity * 0.50
                + ca_score * 0.20
                + potential * 0.15
                + self._affordability_score(player, budget) * 0.10
                + age_score * 0.05
            )
            row = self._decision_compact(player)
            row.update(
                {
                    "replacement_score": score,
                    "attribute_similarity": self._round1(similarity),
                    "position": position,
                    "position_score": position_score(player, position),
                    "ca_vs_reference": int(player.get("ca") or 0) - int(reference.get("ca") or 0),
                    "pa_vs_reference": int(player.get("pa") or 0) - int(reference.get("pa") or 0),
                    "affordability": self._affordability(player, budget),
                    "development": self._development(player, source_clubs),
                    "risks": self._decision_risks(player),
                    "recruitment_evidence": self._evidence_map(case),
                }
            )
            if fit is not None:
                row["tactic_fit"] = fit
            candidates.append(row)
        candidates.sort(key=lambda row: -float(row["replacement_score"]))
        candidates = candidates[:limit]
        return {
            "snapshot": await self._snapshot(),
            "club": club_name,
            "reference": self._decision_compact(reference),
            "actual_position": position if slot is None else None,
            "tactic_slot": int(slot["slot"]) if slot else None,
            "paired_roles": None
            if slot is None
            else {
                "in_possession": self._phase_role_map(slot.get("in_possession")),
                "out_of_possession": self._phase_role_map(slot.get("out_of_possession")),
            },
            "criteria": {
                "minimum_position_score": minimum,
                "max_age": args.get("maxAge") if args.get("maxAge") is not None else "none",
                "max_asking_price": args.get("maxAskingPrice") if args.get("maxAskingPrice") is not None else "none",
                "min_current_ability": args.get("minCurrentAbility")
                if args.get("minCurrentAbility") is not None
                else "none",
            },
            "returned": len(candidates),
            "candidates": candidates,
        }

    @staticmethod
    def _slot_primary_position(slot: dict[str, Any] | None) -> str | None:
        if slot is None:
            return None
        for key in ("in_possession", "out_of_possession"):
            phase = slot.get(key)
            if phase and phase.get("position"):
                return normalized_position(str(phase["position"]))
        return None

    @staticmethod
    def _phase_role_map(phase: Any) -> dict[str, Any]:
        if not isinstance(phase, dict):
            return {}
        return {"position": phase.get("position"), "role": phase.get("role"), "duty": phase.get("duty")}

    @staticmethod
    def _evidence_map(case: dict[str, Any] | None) -> dict[str, Any]:
        if case is None:
            return {"available": False}
        return {
            "available": True,
            "interest_status": case.get("interest_status"),
            "deal_stage": case.get("deal_stage"),
            "quoted_fee": case.get("quoted_fee"),
            "quoted_weekly_wage": case.get("quoted_weekly_wage"),
            "source": case.get("source"),
            "observed_game_date": case.get("observed_game_date"),
            "valid_until_game_date": case.get("valid_until_game_date"),
            "career_key": case.get("career_key"),
            "updated_at": case.get("updated_at"),
        }

    async def analyze_squad(self, args: dict[str, Any]) -> dict[str, Any]:
        club = args.get("managingClub")
        if not club and self.web_state is not None and self.web_state.managed_club.available():
            club = self.web_state.managed_club.club_name
        if not club:
            raise ValueError("managingClub is required because the current managed club is unavailable")
        rows = await self.database.fetch_all(
            "SELECT * FROM players WHERE LOWER(COALESCE(playing_club,club))=LOWER(:club) ORDER BY ca DESC",
            {"club": club},
        )
        from fm_ai.web.filters import position_text

        def age_value(row: dict[str, Any]) -> int | None:
            value = row.get("age")
            try:
                return int(value) if value is not None else None
            except (TypeError, ValueError):
                return None

        def compact(row: dict[str, Any]) -> dict[str, Any]:
            return {
                "player_unique_id": row.get("unique_id"),
                "name": row.get("name"),
                "age": age_value(row),
                "nationality": row.get("nationality"),
                "club": row.get("club"),
                "playing_club": row.get("playing_club"),
                "position_text": position_text(row),
                "ca": row.get("ca"),
                "pa": row.get("pa"),
                "asking_price": row.get("asking_price"),
                "salary_weekly": row.get("salary_weekly_raw"),
                "contract_end": row.get("contract_end_date"),
                "injured": bool(row.get("injured")),
                "transfer_agreed": bool(row.get("transfer_agreed")),
            }

        minimum = max(1, min(int(args.get("minimumPositionScore") or 15), 20))
        position_depth: list[dict[str, Any]] = []
        for label, column in POSITION_COLUMNS.items():
            candidates = [row for row in rows if int(row.get(column) or 0) >= minimum]
            available = [row for row in candidates if not row.get("injured")]
            ranked = sorted(
                candidates, key=lambda row: (int(row.get(column) or 0), int(row.get("ca") or 0)), reverse=True
            )
            viable_count = len(candidates)
            position_depth.append(
                {
                    "position": label,
                    "viable_options": viable_count,
                    "available_options": len(available),
                    "coverage": "healthy" if viable_count >= 3 else "thin" if viable_count else "gap",
                    "availability": "healthy" if len(available) >= 3 else "thin" if available else "gap",
                    "best_options": [
                        {**compact(row), "position_score": int(row.get(column) or 0)} for row in ranked[:3]
                    ],
                }
            )

        tactic = self.web_state.tactic if self.web_state is not None else None
        tactic_loaded = bool(tactic and tactic.active and tactic.definition and tactic.definition.get("slots"))
        optimized: dict[str, Any] | None = None
        optimized_core: dict[str, Any] | None = None
        tactic_slots: list[dict[str, Any]] = []
        priorities: list[dict[str, Any]] = []
        if tactic_loaded:
            optimized = await self.optimize_lineup({**args, "managingClub": club, "alternativeLimit": 3})
            assert tactic is not None and tactic.definition is not None
            role_rows = await self.database.fetch_all(
                "SELECT r.position_group,r.role_name,r.phase,ra.attribute_priority,a.attribute_name "
                "FROM fm_role r JOIN fm_role_attribute ra ON ra.role_id=r.id "
                "JOIN fm_attribute a ON a.id=ra.attribute_id"
            )
            attributes = tuple(
                RoleAttributeRow(
                    str(row["position_group"]),
                    str(row["role_name"]),
                    str(row["phase"]),
                    str(row["attribute_priority"]),
                    str(row["attribute_name"]),
                )
                for row in role_rows
            )
            weights = build_role_weights(attributes)
            for raw_slot in cast(list[dict[str, Any]], tactic.definition["slots"]):
                fits = [
                    (row, slot_fit(row, raw_slot, role_weights=weights, role_attributes=attributes).to_map())
                    for row in rows
                ]
                viable = [(row, fit) for row, fit in fits if fit["viable"]]
                available_fits = [(row, fit) for row, fit in viable if not row.get("injured")]
                viable.sort(key=lambda value: float(value[1]["overall"]), reverse=True)
                tactic_slots.append(
                    {
                        "slot": raw_slot["slot"],
                        "in_possession": raw_slot.get("in_possession"),
                        "out_of_possession": raw_slot.get("out_of_possession"),
                        "viable_options": len(viable),
                        "available_viable_options": len(available_fits),
                        "coverage": "healthy" if len(viable) >= 3 else "thin" if viable else "gap",
                        "availability": "healthy" if len(available_fits) >= 3 else "thin" if available_fits else "gap",
                        "best_options": [
                            {
                                "player_unique_id": row.get("unique_id"),
                                "name": row.get("name"),
                                "age": age_value(row),
                                "ca": row.get("ca"),
                                "pa": row.get("pa"),
                                "contract_end": row.get("contract_end_date"),
                                "injured": bool(row.get("injured")),
                                "fit": fit,
                            }
                            for row, fit in viable[:3]
                        ],
                    }
                )
            for slot_number in optimized["bottleneck_slots"]:
                source = next(row for row in tactic_slots if row["slot"] == slot_number)
                assignment = next((row for row in optimized["lineup"] if row["tactic_slot"] == slot_number), None)
                priorities.append(
                    {
                        "slot": slot_number,
                        "coverage": source["coverage"],
                        "in_possession": source["in_possession"],
                        "out_of_possession": source["out_of_possession"],
                        "optimized_starter_fit": assignment["fit"]["overall"] if assignment else None,
                        "reason": "globally selected starter has a sub-70 two-phase fit"
                        if assignment
                        else "no unique viable player can fill this slot",
                    }
                )
            optimized_core = {
                key: optimized[key]
                for key in (
                    "filled_slots",
                    "team_score_total",
                    "team_score_average",
                    "lineup",
                    "unfilled_slots",
                    "bottleneck_slots",
                    "warnings",
                )
            }

        return {
            "snapshot": await self._snapshot(),
            "club": club,
            "squad_size": len(rows),
            "position_depth": position_depth,
            "age_risks": [compact(row) for row in rows if (age_value(row) or 0) >= 33],
            "contract_risks": [],
            "injuries": [compact(row) for row in rows if row.get("injured")],
            "loaned_in": [],
            "loaned_out": [],
            "future_arrivals": [compact(row) for row in rows if row.get("future_transfer_club")],
            "youth_pathways": [],
            "tactic_loaded": tactic_loaded,
            "tactic": tactic.title if tactic_loaded and tactic else None,
            "tactic_fingerprint": tactic.fingerprint if tactic_loaded and tactic else None,
            "tactic_slots": tactic_slots,
            "optimized_lineup": optimized_core,
            "recruitment_priorities": priorities,
            "limitations": [
                "No condition, morale, match sharpness, suspension or match-performance data is loaded.",
                "Best-XI suggestions are attribute and availability estimates, not match-day selections.",
            ],
        }

    async def optimize_lineup(self, args: dict[str, Any]) -> dict[str, Any]:
        tactic = self.web_state.tactic if self.web_state is not None else None
        definition = tactic.definition if tactic is not None and tactic.active else None
        if not definition or not definition.get("slots"):
            raise ValueError("no structured tactic is loaded; upload a tactic .fmf first")
        assert tactic is not None
        club_name = args.get("managingClub")
        if not club_name:
            managed = self.web_state.managed_club if self.web_state is not None else None
            club_name = managed.club_name if managed is not None and managed.available() else None
        if not club_name:
            raise ValueError("managingClub is required because the current managed club is unavailable")

        rows = await self.database.fetch_all(
            "SELECT * FROM players WHERE LOWER(COALESCE(playing_club,club))=LOWER(:club)",
            {"club": club_name},
        )
        role_rows = await self.database.fetch_all(
            "SELECT r.position_group,r.role_name,r.phase,ra.attribute_priority,a.attribute_name "
            "FROM fm_role r JOIN fm_role_attribute ra ON ra.role_id=r.id "
            "JOIN fm_attribute a ON a.id=ra.attribute_id"
        )
        attributes = tuple(
            RoleAttributeRow(
                str(row["position_group"]),
                str(row["role_name"]),
                str(row["phase"]),
                str(row["attribute_priority"]),
                str(row["attribute_name"]),
            )
            for row in role_rows
        )
        weights = build_role_weights(attributes)
        slots = tuple(
            SlotDefinition(
                index=int(raw["slot"]),
                in_possession=cast(dict[str, Any] | None, raw.get("in_possession")),
                out_of_possession=cast(dict[str, Any] | None, raw.get("out_of_possession")),
            )
            for raw in cast(list[dict[str, Any]], definition["slots"])
        )
        players = tuple(
            PlayerSnapshot(
                uniqueId=int(row["unique_id"]),
                name=row.get("name"),
                injured=bool(row.get("injured")),
                ca=row.get("ca"),
                worldReputation=row.get("world_reputation"),
            )
            for row in rows
            if row.get("unique_id") is not None
        )
        by_id = {int(row["unique_id"]): row for row in rows if row.get("unique_id") is not None}

        def fit_for(player: PlayerSnapshot, slot: SlotDefinition) -> dict[str, Any]:
            value = slot_fit(
                by_id[player.uniqueId],
                {
                    "slot": slot.index,
                    "in_possession": slot.in_possession,
                    "out_of_possession": slot.out_of_possession,
                },
                role_weights=weights,
                role_attributes=attributes,
            )
            return value.to_map()

        constraints = constraints_from_arguments(
            {
                **args,
                "snapshotId": (await self._snapshot()).get("snapshot_id"),
                "tacticFingerprint": tactic.fingerprint,
            }
        )
        result = optimize(players, slots, constraints, fit_for)

        def phase_map(phase: Any) -> Any:
            return dict(phase) if phase is not None else None

        def compact(player: PlayerSnapshot) -> dict[str, Any]:
            from fm_ai.web.filters import position_text

            row = by_id[player.uniqueId]
            age = row.get("age")
            return {
                "player_unique_id": player.uniqueId,
                "name": row.get("name"),
                "age": int(age) if isinstance(age, str) and age.isdigit() else age,
                "nationality": row.get("nationality"),
                "club": row.get("club"),
                "playing_club": row.get("playing_club"),
                "ca": row.get("ca"),
                "pa": row.get("pa"),
                "asking_price": row.get("asking_price"),
                "salary_weekly": row.get("salary_weekly_raw"),
                "contract_end": row.get("contract_end_date"),
                "injured": bool(row.get("injured")),
                "transfer_agreed": bool(row.get("transfer_agreed")),
                "position_text": position_text(row),
            }

        def alternative(value: Any) -> dict[str, Any]:
            return {
                **compact(value.player),
                "fit": dict(value.fit),
                "assigned_tactic_slot": value.assignedTacticSlot,
                "disrupts_another_slot": value.disruptsAnotherSlot(),
            }

        lineup = []
        for assignment in result.assignments:
            lineup.append(
                {
                    "tactic_slot": assignment.slot.index,
                    "in_possession": phase_map(assignment.slot.in_possession),
                    "out_of_possession": phase_map(assignment.slot.out_of_possession),
                    "player": compact(assignment.player),
                    "fit": dict(assignment.fit),
                    "locked": assignment.locked,
                    "alternatives": [alternative(value) for value in result.alternatives[assignment.slot.index]],
                }
            )
        unfilled = [
            {
                "tactic_slot": slot.index,
                "in_possession": phase_map(slot.in_possession),
                "out_of_possession": phase_map(slot.out_of_possession),
                "alternatives": [alternative(value) for value in result.alternatives[slot.index]],
            }
            for slot in result.unfilledSlots
        ]
        return {
            "snapshot": await self._snapshot(),
            "club": club_name,
            "tactic": tactic.title,
            "tactic_fingerprint": tactic.fingerprint,
            "constraints": {
                "minimum_position_score": constraints.minimumPositionScore,
                "include_injured": constraints.includeInjured,
                "unavailable_player_unique_ids": sorted(constraints.unavailablePlayerUniqueIds),
                "locked_assignments": [
                    {"tacticSlot": value.tacticSlot, "playerUniqueId": value.playerUniqueId}
                    for value in constraints.lockedAssignments
                ],
                "alternative_limit": constraints.alternativeLimit,
            },
            "filled_slots": len(result.assignments),
            "team_score_total": result.totalScore,
            "team_score_average": result.averageScore,
            "lineup": lineup,
            "unfilled_slots": unfilled,
            "bottleneck_slots": list(result.bottleneckSlots),
            "warnings": list(result.warnings),
            "limitations": [
                "Condition, morale, match sharpness and suspensions are not available.",
                "This is an attribute-and-availability XI, not a match-day prediction.",
            ],
        }

    async def recruit_for_tactic_slot(self, args: dict[str, Any]) -> dict[str, Any]:
        from fm_ai.mcp.algorithms.recruitment import (
            Willingness,
            estimate_willingness,
            excludes_candidate,
            parse_period,
            parse_willingness,
            verified_interest,
        )
        from fm_ai.mcp.algorithms.role_fit import (
            position_score,
            slot_fit,
        )

        slot_index = int(args["tacticSlot"])
        if slot_index < 1:
            raise ValueError("tacticSlot must be one-based")
        club_name = args.get("managingClub") or self._managed_club_name()
        if not club_name:
            raise ValueError("managingClub is required because the current managed club is unavailable")
        club = await self._require_club(club_name)
        tactic = self.web_state.tactic if self.web_state is not None else None
        definition = tactic.definition if tactic is not None and tactic.active and tactic.definition else None
        if not definition:
            raise ValueError("no structured tactic is loaded; upload an FM26 tactic first")
        raw_slots = cast(list[dict[str, Any]], definition.get("slots", []))
        target_slot = next((s for s in raw_slots if int(s["slot"]) == slot_index), None)
        if target_slot is None:
            raise ValueError(f"tacticSlot is outside the loaded tactic: {slot_index}")
        minimum = max(1, min(20, int(args.get("minimumPositionScore") or 15)))
        limit = max(1, min(30, int(args.get("limit") or 8)))
        max_age = args.get("maxAge")
        min_ca = args.get("minCurrentAbility")
        min_pa = args.get("minPotentialAbility")
        max_price = args.get("maxAskingPrice")
        max_salary = args.get("maxWeeklySalary")
        reputation_margin = max(0, int(args.get("reputationMargin") or 750))
        min_time = parse_period(args.get("minimumTimeAtCurrentClub"), 1)
        min_willingness = parse_willingness(args.get("minimumEstimatedWillingness"), Willingness.LOW)
        transfer_listed_filter = args.get("transferListed")
        loan_listed_filter = args.get("listedForLoan")

        all_players = await self.database.fetch_all("SELECT * FROM players")
        by_id = {row["unique_id"]: row for row in all_players}
        squad = [
            p for p in all_players if str(p.get("playing_club") or p.get("club") or "").lower() == club_name.lower()
        ]
        clubs = {row["name"].lower(): row for row in await self.database.fetch_all("SELECT * FROM clubs")}
        evidence_rows = await self.database.fetch_all("SELECT * FROM recruitment_case")
        evidence = {row["player_unique_id"]: row for row in evidence_rows}
        weights, attributes = await self._role_fit_context()
        snapshot = await self._snapshot()

        # Baseline lineup
        slot_defs = [
            SlotDefinition(
                index=int(raw["slot"]),
                in_possession=cast(dict[str, Any] | None, raw.get("in_possession")),
                out_of_possession=cast(dict[str, Any] | None, raw.get("out_of_possession")),
            )
            for raw in raw_slots
        ]
        baseline = self._run_lineup(squad, slot_defs, minimum, snapshot, weights, attributes)
        incumbent = None
        for a in baseline.assignments:
            if a.slot.index == slot_index:
                incumbent = a
                break

        # Hard filter candidates
        excluded_by_evidence = 0
        viable_seeds: list[dict[str, Any]] = []
        for player in all_players:
            pid = player.get("unique_id")
            if pid is None:
                continue
            if str(player.get("playing_club") or player.get("club") or "").lower() == club_name.lower():
                continue
            if (
                club.get("gender")
                and player.get("gender")
                and str(club["gender"]).lower() != str(player["gender"]).lower()
            ):
                continue
            try:
                age = int(player["age"]) if player.get("age") is not None else None
            except (TypeError, ValueError):
                age = None
            if max_age is not None and age is not None and age > int(max_age):
                continue
            if min_ca is not None and int(player.get("ca") or 0) < int(min_ca):
                continue
            if min_pa is not None and int(player.get("pa") or 0) < int(min_pa):
                continue
            if player.get("transfer_agreed"):
                continue
            if player.get("injured"):
                continue
            tl = bool(player.get("transfer_listed"))
            if transfer_listed_filter is not None and tl != bool(transfer_listed_filter):
                continue
            ll = bool(player.get("listed_for_loan"))
            if loan_listed_filter is not None and ll != bool(loan_listed_filter):
                continue
            if (
                max_price is not None
                and int(player.get("asking_price") or 0) > 0
                and int(player.get("asking_price") or 0) > max(0, int(max_price))
            ):
                continue
            if max_salary is not None and int(player.get("salary_weekly_raw") or 0) > max(0, int(max_salary)):
                continue

            # Paired position average
            in_ph = target_slot.get("in_possession")
            out_ph = target_slot.get("out_of_possession")
            phases = [ph for ph in [in_ph, out_ph] if ph]
            if not phases:
                continue
            phase_scores = [position_score(player, ph.get("position")) for ph in phases]
            if any(s < minimum for s in phase_scores):
                continue
            paired_avg = sum(phase_scores) / len(phase_scores)

            ev = evidence.get(pid)
            if excludes_candidate(ev):
                excluded_by_evidence += 1
                continue
            if verified_interest(ev):
                will = Willingness.HIGH
            else:
                will = estimate_willingness(
                    player,
                    club,
                    clubs.get(str(player.get("club") or "").lower()),
                    reputation_margin,
                    min_time,
                )
            if will > min_willingness:
                continue

            # Preliminary upper bound
            budget = max(0, int(club.get("transfer_budget") or 0))
            ca = int(player.get("ca") or 0)
            pa = int(player.get("pa") or 0)
            max_slot_fit = paired_avg / 20.0 * 35.0 + 45.0 + min(1.0, ca / 200.0) * 20.0
            will_score = 100.0 if will == Willingness.HIGH else 60.0 if will == Willingness.MEDIUM else 25.0
            upper_bound = self._round1(
                max_slot_fit * 0.75
                + min(100, ca / 2.0) * 0.10
                + min(100, pa / 2.0) * 0.05
                + self._affordability_score(player, budget) * 0.05
                + will_score * 0.05
            )
            viable_seeds.append(
                {
                    "player": player,
                    "paired_avg": paired_avg,
                    "evidence": ev,
                    "willingness": will,
                    "upper_bound": upper_bound,
                }
            )

        # Sort by upper bound descending
        viable_seeds.sort(key=lambda s: (-s["upper_bound"], s["player"]["unique_id"]))

        # Beam search (top 30)
        pool: list[dict[str, Any]] = []
        for seed in viable_seeds:
            if len(pool) >= 30 and seed["upper_bound"] < pool[-1].get("_upper_bound", 0):
                break
            fit_map = slot_fit(
                seed["player"],
                target_slot,
                role_weights=weights,
                role_attributes=attributes,
            ).to_map()
            ca = int(seed["player"].get("ca") or 0)
            budget = max(0, int(club.get("transfer_budget") or 0))
            will = seed["willingness"]
            will_score = 100.0 if will == Willingness.HIGH else 60.0 if will == Willingness.MEDIUM else 25.0
            prelim = self._round1(
                float(fit_map["overall"]) / 100.0 * 55
                + min(100, ca / 2.0) * 0.10
                + min(100, int(seed["player"].get("pa") or 0) / 2.0) * 0.05
                + self._affordability_score(seed["player"], budget) * 0.05
                + will_score * 0.05
            )
            entry = {
                "player": seed["player"],
                "fit": fit_map,
                "evidence": seed["evidence"],
                "willingness": seed["willingness"],
                "preliminary_score": prelim,
                "_upper_bound": seed["upper_bound"],
            }
            if len(pool) < 30:
                pool.append(entry)
            else:
                # Replace worst if better
                pool.sort(key=lambda c: (-c["preliminary_score"], c["player"]["unique_id"]))
                if prelim > pool[-1]["preliminary_score"]:
                    pool[-1] = entry

        pool.sort(key=lambda c: (-c["preliminary_score"], c["player"]["unique_id"]))

        # Simulate finalists
        finalists: list[dict[str, Any]] = []
        for candidate in pool:
            # Add candidate to squad and lock to slot
            sim_squad = list(squad)
            cand_id = int(candidate["player"]["unique_id"])
            if cand_id not in {int(p["unique_id"]) for p in sim_squad}:
                sim_squad.append(candidate["player"])
            sim_players = tuple(
                PlayerSnapshot(
                    uniqueId=int(p["unique_id"]),
                    name=p.get("name"),
                    injured=bool(p.get("injured")),
                    ca=p.get("ca"),
                    worldReputation=p.get("world_reputation"),
                )
                for p in sim_squad
                if p.get("unique_id") is not None
            )
            sim_constraints = Constraints(
                minimumPositionScore=minimum,
                includeInjured=False,
                unavailablePlayerUniqueIds=frozenset(),
                lockedAssignments=(
                    LockedAssignment(tacticSlot=slot_index, playerUniqueId=int(candidate["player"]["unique_id"])),
                ),
                alternativeLimit=0,
                snapshotId=snapshot.get("snapshot_id"),
                tacticFingerprint=definition.get("fingerprint"),
            )
            sim_result = optimize(
                sim_players,
                slot_defs,
                sim_constraints,
                fit_for=lambda p, s: slot_fit(
                    by_id.get(int(p.uniqueId), {}),
                    {
                        "slot": s.index,
                        "in_possession": s.in_possession,
                        "out_of_possession": s.out_of_possession,
                    },
                    role_weights=weights,
                    role_attributes=attributes,
                ).to_map(),
            )
            delta = self._round1(float(sim_result.totalScore) - float(baseline.totalScore))
            projected_score = float(sim_result.totalScore)

            # Tactical recruitment score
            fit_overall = float(candidate["fit"]["overall"])
            ca = int(candidate["player"].get("ca") or 0)
            pa = int(candidate["player"].get("pa") or 0)
            budget = max(0, int(club.get("transfer_budget") or 0))
            will = candidate["willingness"]
            will_score = 100.0 if will == Willingness.HIGH else 60.0 if will == Willingness.MEDIUM else 25.0
            score = self._round1(
                fit_overall / 100.0 * 55
                + self._round1(max(0.0, min(1.0, max(0, delta) / 30.0)) * 20)
                + self._round1(min(1.0, ca / 200.0) * 10)
                + self._round1(min(1.0, pa / 200.0) * 5)
                + self._round1(self._affordability_score(candidate["player"], budget) / 100.0 * 5)
                + self._round1(will_score / 100.0 * 5)
            )

            # Starter changes
            changes = self._starter_changes(
                self._format_lineup_result(baseline, slot_defs, by_id),
                self._format_lineup_result(sim_result, slot_defs, by_id),
            )

            player_dict = by_id.get(int(candidate["player"]["unique_id"]), candidate["player"])
            ev = candidate["evidence"]
            verified = verified_interest(ev)
            price = int(candidate["player"].get("asking_price") or 0)
            club_budget = max(0, int(club.get("transfer_budget") or 0))
            price_fit = (
                "free_agent"
                if not str(candidate["player"].get("club") or "").strip()
                else "unknown"
                if price == 0
                else "within_budget"
                if price <= club_budget
                else "requires_sales"
            )
            incumbent_player = None
            if incumbent and int(incumbent.player.uniqueId) in by_id:
                incumbent_player = self._decision_compact(by_id[int(incumbent.player.uniqueId)])
            row = self._decision_compact(player_dict)
            row.update(
                {
                    "decision_score": score,
                    "paired_slot_fit": candidate["fit"],
                    "optimized_team_score_delta": delta,
                    "projected_team_score": projected_score,
                    "displaced_player": incumbent_player,
                    "starter_changes": changes,
                    "price_fit": price_fit,
                    "estimated_willingness": will.name.lower(),
                    "willingness_source": ("verified_recruitment_case" if verified else "heuristic"),
                    "willingness_confidence": "high" if verified else "low",
                    "recruitment_evidence": self._evidence_map(ev),
                    "score_components": {
                        "paired_slot_fit": self._round1(fit_overall / 100.0 * 55),
                        "global_xi_improvement": self._round1(max(0.0, min(1.0, max(0, delta) / 30.0)) * 20),
                        "current_ability": self._round1(min(1.0, ca / 200.0) * 10),
                        "potential_and_development": self._round1(min(1.0, pa / 200.0) * 5),
                        "affordability": self._round1(
                            self._affordability_score(candidate["player"], budget) / 100.0 * 5
                        ),
                        "willingness": self._round1(will_score / 100.0 * 5),
                    },
                }
            )
            finalists.append(row)

        finalists.sort(key=lambda r: -float(r["decision_score"]))
        finalists = finalists[:limit]

        in_ph = target_slot.get("in_possession")
        out_ph = target_slot.get("out_of_possession")
        criteria: dict[str, Any] = {
            "tactic_slot": slot_index,
            "minimum_position_score": minimum,
            "max_age": max_age,
            "min_ca": min_ca,
            "min_pa": min_pa,
            "max_asking_price": max_price,
            "max_weekly_salary": max_salary,
            "preferred_foot": args.get("preferredFoot"),
            "minimum_attributes": args.get("minimumAttributes") or {},
            "minimum_estimated_willingness": min_willingness.name.lower(),
            "transfer_listed": transfer_listed_filter,
            "listed_for_loan": loan_listed_filter,
        }
        return {
            "snapshot": snapshot,
            "club": club_name,
            "tactic": tactic.title if tactic else None,
            "tactic_fingerprint": tactic.fingerprint if tactic else None,
            "slot": {
                "tactic_slot": slot_index,
                "in_possession": self._phase_role_map(in_ph),
                "out_of_possession": self._phase_role_map(out_ph),
            },
            "baseline_lineup": self._format_lineup_result(baseline, slot_defs, by_id),
            "criteria": criteria,
            "candidate_pool_count": len(viable_seeds),
            "simulated_finalists": len(pool),
            "excluded_by_effective_recruitment_evidence": excluded_by_evidence,
            "returned": len(finalists),
            "candidates": finalists,
            "hard_constraints_relaxed": False,
            "guidance": (
                "Both tactic phases and all supplied filters are hard requirements. "
                "Willingness is heuristic unless current-career evidence says otherwise; "
                "obtain an agent enquiry before bidding."
            ),
        }

    def _run_lineup(
        self,
        squad: list[dict[str, Any]],
        slot_defs: list[SlotDefinition],
        minimum: int,
        snapshot: dict[str, Any],
        weights: dict[Any, dict[str, int]],
        attributes: tuple[RoleAttributeRow, ...],
    ) -> Any:
        by_id = {int(row["unique_id"]): row for row in squad if row.get("unique_id") is not None}
        players = tuple(
            PlayerSnapshot(
                uniqueId=int(row["unique_id"]),
                name=row.get("name"),
                injured=bool(row.get("injured")),
                ca=row.get("ca"),
                worldReputation=row.get("world_reputation"),
            )
            for row in squad
            if row.get("unique_id") is not None
        )

        def fit_for(player: PlayerSnapshot, slot: SlotDefinition) -> dict[str, Any]:
            return slot_fit(
                by_id[player.uniqueId],
                {
                    "slot": slot.index,
                    "in_possession": slot.in_possession,
                    "out_of_possession": slot.out_of_possession,
                },
                role_weights=weights,
                role_attributes=attributes,
            ).to_map()

        constraints = constraints_from_arguments(
            {
                "minimumPositionScore": minimum,
                "includeInjured": False,
                "unavailablePlayerUniqueIds": [],
                "lockedAssignments": [],
                "alternativeLimit": 0,
                "snapshotId": snapshot.get("snapshot_id"),
                "tacticFingerprint": (
                    self.web_state.tactic.fingerprint if self.web_state and self.web_state.tactic else None
                ),
            }
        )
        return optimize(players, slot_defs, constraints, fit_for)

    async def plan_squad_moves(self, args: dict[str, Any]) -> dict[str, Any]:
        incoming_ids = [int(x) for x in (args.get("incomingPlayerUniqueIds") or [])]
        outgoing_ids = [int(x) for x in (args.get("outgoingPlayerUniqueIds") or [])]
        if not incoming_ids and not outgoing_ids:
            raise ValueError("supply at least one incoming or outgoing player UNIQUE_ID")
        overlap = set(incoming_ids) & set(outgoing_ids)
        if overlap:
            raise ValueError(f"players cannot be both incoming and outgoing: {overlap}")
        club_name = args.get("managingClub") or self._managed_club_name()
        if not club_name:
            raise ValueError("managingClub is required because the current managed club is unavailable")
        club = await self._require_club(club_name)
        all_players = await self.database.fetch_all("SELECT * FROM players")
        by_id = {row["unique_id"]: row for row in all_players}
        missing_in = [i for i in incoming_ids if i not in by_id]
        if missing_in:
            raise ValueError(f"player not found for UNIQUE_ID: {missing_in[0]}")
        missing_out = [i for i in outgoing_ids if i not in by_id]
        if missing_out:
            raise ValueError(f"player not found for UNIQUE_ID: {missing_out[0]}")
        squad_rows = [
            row
            for row in all_players
            if str(row.get("playing_club") or row.get("club") or "").lower() == club_name.lower()
        ]
        squad_ids = {row["unique_id"] for row in squad_rows}
        invalid_out = [i for i in outgoing_ids if i not in squad_ids]
        if invalid_out:
            raise ValueError(f"outgoing players are not in the current squad: {invalid_out}")
        invalid_in = [i for i in incoming_ids if i in squad_ids]
        if invalid_in:
            raise ValueError(f"incoming players are already in the current squad: {invalid_in}")
        incoming_players = [by_id[i] for i in incoming_ids]
        outgoing_players = [by_id[i] for i in outgoing_ids]
        before = list(squad_rows)
        after = [r for r in before if r["unique_id"] not in set(outgoing_ids)]
        for p in incoming_players:
            if p["unique_id"] not in {r["unique_id"] for r in after}:
                after.append(p)

        quote_map: dict[int, dict[str, Any]] = {}
        for q in args.get("quotes") or []:
            qid = int(q.get("playerUniqueId", 0))
            if qid:
                quote_map[qid] = q

        def q_fee(pid: int) -> int | None:
            q = quote_map.get(pid)
            return int(q["fee"]) if q and q.get("fee") is not None else None

        def q_wage(pid: int) -> int | None:
            q = quote_map.get(pid)
            if q and q.get("weeklyWage") is not None:
                return int(q["weeklyWage"])
            return None

        budget = max(0, int(club.get("transfer_budget") or 0))
        known_spend = 0
        unknown_in_fees: list[int] = []
        unknown_in_wages: list[int] = []
        for p in incoming_players:
            fee = q_fee(p["unique_id"])
            if fee is not None:
                known_spend += max(0, fee)
            elif int(p.get("asking_price") or 0) > 0:
                known_spend += int(p["asking_price"])
            else:
                unknown_in_fees.append(p["unique_id"])
            if q_wage(p["unique_id"]) is not None:
                pass  # counted below
            else:
                unknown_in_wages.append(p["unique_id"])
        known_receipts = 0
        unknown_out_fees: list[int] = []
        for p in outgoing_players:
            fee = q_fee(p["unique_id"])
            if fee is not None:
                known_receipts += max(0, fee)
            else:
                unknown_out_fees.append(p["unique_id"])
        wage_inc = sum(max(0, q_wage(p["unique_id"]) or 0) for p in incoming_players)
        wage_dec = sum(max(0, int(p.get("salary_weekly_raw") or 0)) for p in outgoing_players)
        finances = {
            "transfer_budget": budget,
            "known_spend": known_spend,
            "known_receipts": known_receipts,
            "known_remaining_budget": budget - known_spend + known_receipts,
            "budget_projection_exact": (not unknown_in_fees and not unknown_out_fees),
            "known_weekly_wage_increase": wage_inc,
            "known_weekly_wage_decrease": wage_dec,
            "known_weekly_wage_delta": wage_inc - wage_dec,
            "wage_projection_exact": not unknown_in_wages,
            "unknown_incoming_fees": unknown_in_fees,
            "unknown_outgoing_fees": unknown_out_fees,
            "unknown_incoming_wages": unknown_in_wages,
        }
        tactic = self.web_state.tactic if self.web_state is not None else None
        definition = tactic.definition if tactic is not None and tactic.active and tactic.definition else None
        weights, attributes = await self._role_fit_context()
        snapshot = await self._snapshot()

        def depth(squad: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return self._position_depth(squad, 15, weights, attributes)

        def coverage(squad: list[dict[str, Any]]) -> dict[str, Any]:
            return self._tactic_coverage(squad, definition, 15, weights, attributes)

        def lineup(squad: list[dict[str, Any]]) -> dict[str, Any]:
            return self._lineup_map(squad, definition, 15, snapshot, weights, attributes)

        out: dict[str, Any] = {
            "snapshot": snapshot,
            "club": club_name,
            "incoming": [self._decision_compact(p) for p in incoming_players],
            "outgoing": [self._decision_compact(p) for p in outgoing_players],
            "finances": finances,
            "position_depth_before": depth(before),
            "position_depth_after": depth(after),
        }
        if definition:
            out["tactic_coverage_before"] = coverage(before)
            out["tactic_coverage_after"] = coverage(after)
            before_lineup = lineup(before)
            after_lineup = lineup(after)
            out["optimized_lineup_before"] = before_lineup
            out["optimized_lineup_after"] = after_lineup
            out["optimized_team_score_delta"] = self._round1(
                float(after_lineup.get("team_score_total", 0)) - float(before_lineup.get("team_score_total", 0))
            )
            out["starter_changes"] = self._starter_changes(before_lineup, after_lineup)
        out["warnings"] = self._scenario_warnings(incoming_players, outgoing_players, finances)
        return out

    def _position_depth(
        self,
        squad: list[dict[str, Any]],
        minimum: int,
        weights: dict[Any, dict[str, int]],
        attributes: tuple[RoleAttributeRow, ...],
    ) -> list[dict[str, Any]]:
        from fm_ai.web.filters import position_text as fmt_pos

        positions = [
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
        ]
        rows: list[dict[str, Any]] = []
        for pos in positions:
            options = sorted(
                [p for p in squad if position_score(p, pos) >= minimum],
                key=lambda p: (-position_score(p, pos), -int(p.get("ca") or 0)),
            )
            viable = len(options)
            available = sum(1 for p in options if not p.get("injured"))
            coverage = "healthy" if viable >= 2 else "thin" if viable == 1 else "gap"
            avail_label = "healthy" if available >= 2 else "thin" if available == 1 else "gap"
            best = []
            for p in options[:3]:
                try:
                    age = int(p["age"]) if p.get("age") is not None else None
                except (TypeError, ValueError):
                    age = None
                asking = int(p.get("asking_price") or 0)
                best.append(
                    {
                        "player_unique_id": p.get("unique_id"),
                        "name": p.get("name"),
                        "age": age,
                        "nationality": p.get("nationality"),
                        "club": p.get("club"),
                        "playing_club": p.get("playing_club"),
                        "position_text": fmt_pos(p),
                        "ca": p.get("ca"),
                        "pa": p.get("pa"),
                        "asking_price": asking or None,
                        "salary_weekly": p.get("salary_weekly_raw"),
                        "contract_end": p.get("contract_end_date"),
                        "injured": bool(p.get("injured")),
                        "transfer_agreed": bool(p.get("transfer_agreed")),
                        "position_score": position_score(p, pos),
                    }
                )
            rows.append(
                {
                    "position": pos,
                    "coverage": coverage,
                    "viable_options": viable,
                    "availability": avail_label,
                    "available_options": available,
                    "best_options": best,
                }
            )
        return rows

    def _tactic_coverage(
        self,
        squad: list[dict[str, Any]],
        definition: Any,
        minimum: int,
        weights: dict[Any, dict[str, int]],
        attributes: tuple[RoleAttributeRow, ...],
    ) -> dict[str, Any]:

        raw_slots = cast(list[dict[str, Any]], definition.get("slots", []))
        slot_rows: list[dict[str, Any]] = []
        for raw_slot in raw_slots:
            fits = [
                slot_fit(
                    p,
                    raw_slot,
                    role_weights=weights,
                    role_attributes=attributes,
                ).to_map()
                for p in squad
            ]
            candidates = sorted(
                zip(squad, fits, strict=False),
                key=lambda x: -float(x[1]["overall"]),
            )
            viable = sum(1 for _, f in candidates if f["viable"] and float(f["position_fit"]) >= minimum)
            available = sum(
                1 for p, f in candidates if not p.get("injured") and f["viable"] and float(f["position_fit"]) >= minimum
            )
            best = []
            for p, f in candidates[:3]:
                best.append(
                    {
                        "player_unique_id": p.get("unique_id"),
                        "name": p.get("name"),
                        "age": (int(p["age"]) if p.get("age") is not None else None),
                        "ca": p.get("ca"),
                        "pa": p.get("pa"),
                        "contract_end": p.get("contract_end_date"),
                        "injured": bool(p.get("injured")),
                        "fit": f,
                    }
                )
            in_ph = raw_slot.get("in_possession") or {}
            out_ph = raw_slot.get("out_of_possession") or {}
            slot_rows.append(
                {
                    "slot": int(raw_slot["slot"]),
                    "in_possession": self._phase_role_map(in_ph),
                    "out_of_possession": self._phase_role_map(out_ph),
                    "coverage": ("healthy" if viable >= 2 else "thin" if viable == 1 else "gap"),
                    "viable_options": viable,
                    "availability": ("healthy" if available >= 2 else "thin" if available == 1 else "gap"),
                    "available_viable_options": available,
                    "best_options": best,
                }
            )
        healthy = sum(1 for s in slot_rows if s["coverage"] == "healthy")
        thin = sum(1 for s in slot_rows if s["coverage"] == "thin")
        gaps = sum(1 for s in slot_rows if s["coverage"] == "gap")
        return {
            "healthy": healthy,
            "thin": thin,
            "gaps": gaps,
            "slots": slot_rows,
        }

    def _lineup_map(
        self,
        squad: list[dict[str, Any]],
        definition: Any,
        minimum: int,
        snapshot: dict[str, Any],
        weights: dict[Any, dict[str, int]],
        attributes: tuple[RoleAttributeRow, ...],
    ) -> dict[str, Any]:
        raw_slots = cast(list[dict[str, Any]], definition.get("slots", []))
        slot_defs = [
            SlotDefinition(
                index=int(raw["slot"]),
                in_possession=cast(
                    dict[str, Any] | None,
                    raw.get("in_possession"),
                ),
                out_of_possession=cast(
                    dict[str, Any] | None,
                    raw.get("out_of_possession"),
                ),
            )
            for raw in raw_slots
        ]
        by_id = {int(row["unique_id"]): row for row in squad if row.get("unique_id") is not None}
        players = tuple(
            PlayerSnapshot(
                uniqueId=int(row["unique_id"]),
                name=row.get("name"),
                injured=bool(row.get("injured")),
                ca=row.get("ca"),
                worldReputation=row.get("world_reputation"),
            )
            for row in squad
            if row.get("unique_id") is not None
        )

        def fit_for(player: PlayerSnapshot, slot: SlotDefinition) -> dict[str, Any]:
            return slot_fit(
                by_id[player.uniqueId],
                {
                    "slot": slot.index,
                    "in_possession": slot.in_possession,
                    "out_of_possession": slot.out_of_possession,
                },
                role_weights=weights,
                role_attributes=attributes,
            ).to_map()

        constraints = constraints_from_arguments(
            {
                "minimumPositionScore": minimum,
                "includeInjured": False,
                "unavailablePlayerUniqueIds": [],
                "lockedAssignments": [],
                "alternativeLimit": 0,
                "snapshotId": snapshot.get("snapshot_id"),
                "tacticFingerprint": definition.get("fingerprint"),
            }
        )
        result = optimize(players, slot_defs, constraints, fit_for)
        return self._format_lineup_result(result, slot_defs, by_id)

    def _format_lineup_result(
        self,
        result: Any,
        slot_defs: list[SlotDefinition],
        player_lookup: dict[int, dict[str, Any]],
    ) -> dict[str, Any]:
        assignments = result.assignments
        total = result.totalScore
        count = len(assignments)
        avg = result.averageScore
        alt_map = result.alternatives
        unfilled = result.unfilledSlots
        bottleneck = result.bottleneckSlots
        warns = result.warnings
        lineup_list: list[dict[str, Any]] = []
        for a in assignments:
            slot_idx = a.slot.index
            player = a.player
            pid = player.uniqueId if hasattr(player, "uniqueId") else None
            player_dict = (
                player_lookup.get(int(pid))
                if pid is not None
                else (vars(player) if hasattr(player, "__dict__") else player)
            ) or ({"unique_id": pid, "name": player.name} if pid is not None else None)
            fit = a.fit if isinstance(a.fit, dict) else a.fit.to_map() if hasattr(a.fit, "to_map") else a.fit
            locked = a.locked
            slot_raw = next(
                (s for s in slot_defs if s.index == slot_idx),
                None,
            )
            in_ph = slot_raw.in_possession if slot_raw else None
            out_ph = slot_raw.out_of_possession if slot_raw else None
            compact = self._decision_compact(player_dict) if player_dict else {}
            alts_raw = alt_map.get(slot_idx, ())
            alts = []
            for alt in alts_raw:
                ap = alt.player
                af = (
                    alt.fit
                    if isinstance(alt.fit, dict)
                    else alt.fit.to_map()
                    if hasattr(alt.fit, "to_map")
                    else alt.fit
                )
                alts.append(
                    {
                        **(
                            self._decision_compact(
                                (player_lookup.get(int(ap.uniqueId)) if int(ap.uniqueId) in player_lookup else None)
                                or (vars(ap) if hasattr(ap, "__dict__") else ap)
                            )
                            if ap
                            else {}
                        ),
                        "fit": af,
                        "assigned_tactic_slot": alt.assignedTacticSlot,
                        "disrupts_another_slot": alt.disruptsAnotherSlot(),
                    }
                )
            lineup_list.append(
                {
                    "tactic_slot": slot_idx,
                    "in_possession": self._phase_role_map(in_ph),
                    "out_of_possession": self._phase_role_map(out_ph),
                    "player": compact,
                    "fit": fit,
                    "locked": locked,
                    "alternatives": alts,
                }
            )
        unfilled_list = []
        for us in unfilled:
            idx = us.index
            in_ph = us.in_possession
            out_ph = us.out_of_possession
            if hasattr(in_ph, "__dict__"):
                in_ph = vars(in_ph)
            if hasattr(out_ph, "__dict__"):
                out_ph = vars(out_ph)
            alts_raw = alt_map.get(idx, ())
            alts = []
            for alt in alts_raw:
                ap = alt.player
                af = (
                    alt.fit
                    if isinstance(alt.fit, dict)
                    else alt.fit.to_map()
                    if hasattr(alt.fit, "to_map")
                    else alt.fit
                )
                alts.append(
                    {
                        **(
                            self._decision_compact(
                                (player_lookup.get(int(ap.uniqueId)) if int(ap.uniqueId) in player_lookup else None)
                                or (vars(ap) if hasattr(ap, "__dict__") else ap)
                            )
                            if ap
                            else {}
                        ),
                        "fit": af,
                        "assigned_tactic_slot": alt.assignedTacticSlot,
                        "disrupts_another_slot": alt.disruptsAnotherSlot(),
                    }
                )
            unfilled_list.append(
                {
                    "tactic_slot": idx,
                    "in_possession": self._phase_role_map(in_ph),
                    "out_of_possession": self._phase_role_map(out_ph),
                    "alternatives": alts,
                }
            )
        return {
            "filled_slots": count,
            "team_score_total": total,
            "team_score_average": avg,
            "lineup": lineup_list,
            "unfilled_slots": unfilled_list,
            "bottleneck_slots": list(bottleneck),
            "warnings": list(warns),
        }

    @staticmethod
    def _starter_changes(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
        before_map = {row["tactic_slot"]: row for row in before.get("lineup", [])}
        after_map = {row["tactic_slot"]: row for row in after.get("lineup", [])}
        all_slots = sorted(set(before_map) | set(after_map))
        changes: list[dict[str, Any]] = []
        for slot in all_slots:
            bp = before_map.get(slot, {}).get("player", {})
            ap = after_map.get(slot, {}).get("player", {})
            bid = bp.get("player_unique_id")
            aid = ap.get("player_unique_id")
            if bid == aid:
                continue
            changes.append(
                {
                    "tactic_slot": slot,
                    "before_player_unique_id": bid,
                    "before_name": bp.get("name"),
                    "after_player_unique_id": aid,
                    "after_name": ap.get("name"),
                }
            )
        return changes

    @staticmethod
    def _scenario_warnings(
        incoming: list[dict[str, Any]],
        outgoing: list[dict[str, Any]],
        finances: dict[str, Any],
    ) -> list[str]:
        warnings: list[str] = []
        if finances["unknown_incoming_fees"]:
            warnings.append("incoming_fees_unknown")
        if finances["unknown_outgoing_fees"]:
            warnings.append("outgoing_sale_proceeds_unknown")
        if finances["unknown_incoming_wages"]:
            warnings.append("incoming_wage_demands_unknown")
        if finances["known_remaining_budget"] < 0:
            warnings.append("known_spend_exceeds_transfer_budget")
        for p in incoming:
            if p.get("transfer_agreed"):
                warnings.append("incoming_player_has_future_transfer")
        for p in outgoing:
            if p.get("injured"):
                warnings.append("outgoing_player_currently_injured")
        return warnings
