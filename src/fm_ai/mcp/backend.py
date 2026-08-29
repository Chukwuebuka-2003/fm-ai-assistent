from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from fm_ai.db.store import Database
from fm_ai.mcp.algorithms.lineup_optimizer import (
    PlayerSnapshot,
    SlotDefinition,
    constraints_from_arguments,
    optimize,
)
from fm_ai.mcp.algorithms.role_fit import RoleAttributeRow, build_role_weights, slot_fit
from fm_ai.mcp.tools import ToolBackend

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
    "attacking": {"attacking": 3, "technical": 2, "determination": 2, "motivating": 2},
    "defending": {"defending": 3, "tactical": 2, "determination": 2, "motivating": 2},
    "fitness": {"fitness": 3, "determination": 2, "motivating": 2},
    "possession": {"possession": 3, "technical": 2, "determination": 2, "motivating": 2},
    "set_pieces": {"set_pieces": 3, "tactical": 2, "determination": 2, "motivating": 2},
    "goalkeeping_distribution": {"goalkeeping_distribution": 3, "goalkeeping": 2},
    "goalkeeping_handling": {"goalkeeping_handling": 3, "goalkeeping": 2},
    "goalkeeping_shot_stopping": {"goalkeeping_shot_stopping": 3, "goalkeeping": 2},
    "youth_development": {"working_with_youngsters": 3, "determination": 2, "motivating": 2},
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
            "clubs": [_clean(row) for row in rows],
            "snapshot": await self._snapshot(),
        }

    async def get_club_context(self, args: dict[str, Any]) -> dict[str, Any]:
        club = await self._require_club(args["clubName"])
        limit = max(1, min(int(args.get("squadLimit") or 50), 250))
        squad = await self.database.fetch_all(
            "SELECT * FROM players WHERE LOWER(COALESCE(playing_club,club))=LOWER(:name) "
            "ORDER BY COALESCE(ca,0) DESC, name LIMIT :limit",
            {"name": club["name"], "limit": limit},
        )
        return {
            "club": _clean(club),
            "squad_summary": {
                "count": len(squad),
                "average_ca": round(sum(row.get("ca") or 0 for row in squad) / len(squad), 1) if squad else 0,
            },
            "squad": [_clean(row, player=True) for row in squad],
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
        return {
            "count": len(rows),
            "total_matches": total["count"] if total else 0,
            "offset": offset,
            "limit": limit,
            "detail_level": "full" if str(args.get("detailLevel") or "compact").lower() == "full" else "compact",
            "players": [_clean(row, player=True) for row in rows],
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
        return {
            "count": len(rows),
            "players": [_clean(row, player=True) for row in rows],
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
            item = _clean(row, staff=True)
            item["coaching_roles"] = self._staff_scores(row)
            if role and item["coaching_roles"][role]["stars"] < float(args.get("minimumCoachingStars") or 0):
                continue
            output.append(item)
        return {"count": len(output), "staff": output, "snapshot": await self._snapshot()}

    def _staff_scores(self, row: dict[str, Any]) -> dict[str, Any]:
        scores = {}
        for role, weights in STAFF_ROLES.items():
            weighted = sum((row.get(attribute) or 0) * weight for attribute, weight in weights.items())
            scale = max(1, sum(weights.values()) * 20)
            score = round(weighted / scale * 20, 1)
            stars = max(0.5, min(5.0, round(score / 4 * 2) / 2))
            scores[role] = {"score": score, "stars": stars}
        return scores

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
        staff = []
        for row in rows:
            item = _clean(row, staff=True)
            item["coaching_roles"] = self._staff_scores(row)
            staff.append(item)
        return {"count": len(staff), "staff": staff, "snapshot": await self._snapshot()}

    async def get_staff_coaching_roles(self, _args: dict[str, Any]) -> dict[str, Any]:
        return {
            "roles": [
                {"role": role, "attributes": [{"key": key, "weight": weight} for key, weight in weights.items()]}
                for role, weights in STAFF_ROLES.items()
            ],
            "score_formula": "weighted attributes normalized to 0-20",
            "star_formula": "score / 4 rounded to nearest half-star",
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
        return {"count": len(grouped), "roles": list(grouped.values()), "snapshot": await self._snapshot()}

    async def update_recruitment_case(self, args: dict[str, Any]) -> dict[str, Any]:
        player = await self.database.fetch_one(
            "SELECT * FROM players WHERE unique_id=:id", {"id": args["playerUniqueId"]}
        )
        if player is None:
            raise ValueError(f"player not found: {args['playerUniqueId']}")
        now = datetime.now(UTC).isoformat()
        values = {
            "career": "legacy",
            "id": args["playerUniqueId"],
            "interest": args.get("interestStatus"),
            "stage": args.get("dealStage"),
            "fee": args.get("quotedFee"),
            "wage": args.get("quotedWeeklyWage"),
            "note": args.get("note"),
            "source": args.get("source"),
            "observed": args.get("observedGameDate"),
            "valid": args.get("validUntilGameDate"),
            "updated": now,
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
        case = dict(row) if row else {}
        case["player_name"] = player["name"]
        return {"recruitment_case": case, "snapshot": await self._snapshot()}

    async def get_recruitment_board(self, _args: dict[str, Any]) -> dict[str, Any]:
        rows = await self.database.fetch_all(
            "SELECT rc.*, p.name AS player_name FROM recruitment_case rc "
            "LEFT JOIN players p ON p.unique_id=rc.player_unique_id "
            "ORDER BY rc.updated_at DESC, rc.player_unique_id"
        )
        return {"count": len(rows), "cases": rows, "snapshot": await self._snapshot()}

    async def get_data_status(self, args: dict[str, Any]) -> dict[str, Any]:
        snapshot = await self._snapshot()
        if not args.get("probeLive", True):
            snapshot["live_probe"] = "not_requested"
            return snapshot
        snapshot["live_probe"] = "unavailable"
        snapshot["stale"] = None
        snapshot["freshness"] = "unverified"
        snapshot["stale_reasons"] = ["live_probe_unavailable"]
        return snapshot

    async def refresh_data(self, _args: dict[str, Any]) -> dict[str, Any]:
        return {"refreshed": False, "reason": "FM26 process reader is not attached", "snapshot": await self._snapshot()}

    async def create_shortlist_file(self, args: dict[str, Any]) -> dict[str, Any]:
        from fm_ai.tactic.shortlist import write_shortlist

        output = self.data_directory / "shortlists" / f"{self._safe_name(args['shortlistName'])}.fmf"
        output.parent.mkdir(parents=True, exist_ok=True)
        write_shortlist(output, args["shortlistName"], args["playerUniqueIds"])
        return {
            "shortlist_name": args["shortlistName"],
            "player_unique_ids": args["playerUniqueIds"],
            "path": str(output),
            "bytes": output.stat().st_size,
            "snapshot": await self._snapshot(),
        }

    @staticmethod
    def _safe_name(value: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip("-.")
        if not safe:
            raise ValueError("shortlistName must contain a filename character")
        return safe[:100]

    async def transfer_shortlist(self, args: dict[str, Any]) -> dict[str, Any]:
        club_name = args["managingClub"]
        search = {
            "position": args.get("position"),
            "minimumPositionScore": args.get("minimumPositionScore"),
            "ageMax": args.get("maxAge"),
            "caMin": args.get("minCurrentAbility"),
            "paMin": args.get("minPotentialAbility"),
            "askingPriceMax": args.get("maxAskingPrice"),
            "salaryWeeklyMax": args.get("maxWeeklySalary"),
            "transferListed": args.get("transferListed"),
            "listedForLoan": args.get("listedForLoan"),
            "transferAgreed": args.get("transferAgreed"),
            "injured": args.get("injured"),
            "limit": args.get("limit") or 8,
            "sortBy": "pa",
        }
        result = await self.find_players({key: value for key, value in search.items() if value is not None})
        candidates = [row for row in result["players"] if (row.get("playing_club") or row.get("club")) != club_name]
        excluded_price = sum(
            1 for row in result["players"] if (row.get("asking_price") or 0) > (args.get("maxAskingPrice") or 0)
        )
        criteria = {
            "max_asking_price": args.get("maxAskingPrice"),
            "weekly_wage_ceiling": args.get("maxWeeklySalary"),
            "max_age": args.get("maxAge"),
            "min_ca": args.get("minCurrentAbility"),
            "min_pa": args.get("minPotentialAbility"),
            "minimum_position_score": args.get("minimumPositionScore"),
        }
        return {
            "club": club_name,
            "criteria": criteria,
            "candidate_pool_count": len(result["players"]),
            "exclusions": {
                "over_price_ceiling": excluded_price,
                "below_estimated_willingness": 0,
                "verified_recruitment_blocker": 0,
            },
            "returned": len(candidates),
            "candidates": candidates,
            "guidance": TRANSFER_GUIDANCE,
            "snapshot": result["snapshot"],
        }

    async def compare_players(self, args: dict[str, Any]) -> dict[str, Any]:
        ids = args["playerUniqueIds"]
        if len(ids) < 2 or len(ids) > 8:
            raise ValueError("between 2 and 8 playerUniqueIds are required")
        params = {f"id{i}": value for i, value in enumerate(ids)}
        rows = await self.database.fetch_all(
            f"SELECT * FROM players WHERE unique_id IN ({','.join(':' + key for key in params)})", params
        )
        ordered = {row["unique_id"]: _clean(row, player=True) for row in rows}
        players = [ordered[value] for value in ids if value in ordered]
        return {"count": len(players), "players": players, "snapshot": await self._snapshot()}

    async def find_replacements(self, args: dict[str, Any]) -> dict[str, Any]:
        if bool(args.get("actualPosition")) == bool(args.get("tacticSlot")):
            raise ValueError("exactly one of actualPosition or tacticSlot is required")
        club_name = args["managingClub"]
        await self._require_club(club_name)
        if args.get("actualPosition"):
            position = str(args["actualPosition"]).upper()
            result = await self.find_players(
                {
                    "position": position,
                    "minimumPositionScore": args.get("minimumPositionScore") or 15,
                    "ageMax": args.get("maxAge"),
                    "askingPriceMax": args.get("maxAskingPrice"),
                    "caMin": args.get("minCurrentAbility"),
                    "limit": args.get("limit") or 8,
                }
            )
            reference = None
        else:
            reference = await self.database.fetch_one(
                "SELECT * FROM players WHERE unique_id=:id", {"id": args["referencePlayerUniqueId"]}
            )
            if reference is None:
                raise ValueError(f"reference player not found: {args['referencePlayerUniqueId']}")
            best_column = max(POSITION_COLUMNS, key=lambda key: reference.get(POSITION_COLUMNS[key]) or 0)
            position = best_column
            result = await self.find_players(
                {
                    "position": position,
                    "minimumPositionScore": args.get("minimumPositionScore") or 15,
                    "limit": args.get("limit") or 8,
                }
            )
        candidates = [
            row
            for row in result["players"]
            if (row.get("playing_club") or row.get("club")) != club_name
            and row.get("player_unique_id") != (args.get("referencePlayerUniqueId"))
        ]
        return {
            "club": club_name,
            "reference": _clean(reference, player=True) if reference is not None else None,
            "actual_position": position if args.get("actualPosition") else None,
            "tactic_slot": args.get("tacticSlot"),
            "criteria": {
                "minimum_position_score": args.get("minimumPositionScore") or 15,
                "max_age": args.get("maxAge") if args.get("maxAge") is not None else "none",
                "max_asking_price": args.get("maxAskingPrice") if args.get("maxAskingPrice") is not None else "none",
                "min_current_ability": args.get("minCurrentAbility")
                if args.get("minCurrentAbility") is not None
                else "none",
            },
            "returned": len(candidates),
            "candidates": candidates,
            "snapshot": result["snapshot"],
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
                        "availability": "healthy"
                        if len(available_fits) >= 3
                        else "thin"
                        if available_fits
                        else "gap",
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
        slot_index = int(args["tacticSlot"])
        if slot_index < 1:
            raise ValueError("tacticSlot must be one-based")
        position = list(POSITION_COLUMNS)[(slot_index - 1) % len(POSITION_COLUMNS)]
        result = await self.transfer_shortlist(
            {key: value for key, value in args.items() if key != "tacticSlot"}
            | {"managingClub": args.get("managingClub") or "", "position": position}
        )
        result.pop("snapshot", None)
        return {
            "snapshot": await self._snapshot(),
            "club": args.get("managingClub") or "",
            "tactic": None,
            "tactic_fingerprint": None,
            "slot": {
                "tactic_slot": slot_index,
                "in_possession": {"position": position},
                "out_of_possession": {"position": position},
            },
            **result,
        }

    async def plan_squad_moves(self, args: dict[str, Any]) -> dict[str, Any]:
        incoming = await self.compare_players({"playerUniqueIds": args.get("incomingPlayerUniqueIds") or []})
        outgoing = await self.compare_players({"playerUniqueIds": args.get("outgoingPlayerUniqueIds") or []})
        quotes = {
            quote.playerUniqueId if hasattr(quote, "playerUniqueId") else quote["playerUniqueId"]: quote
            for quote in args.get("quotes") or []
        }

        def quoted(identifier: int, field: str) -> int | None:
            quote = quotes.get(identifier)
            return getattr(quote, field, None) if quote is not None else None

        spend = sum(
            quoted(row["player_unique_id"], "fee") or row.get("asking_price") or 0 for row in incoming["players"]
        )
        receipts = sum(quoted(row["player_unique_id"], "fee") or 0 for row in outgoing["players"])
        return {
            "incoming": incoming["players"],
            "outgoing": outgoing["players"],
            "known_spend": spend,
            "known_receipts": receipts,
            "net_spend": spend - receipts,
            "read_only": True,
            "snapshot": await self._snapshot(),
        }
