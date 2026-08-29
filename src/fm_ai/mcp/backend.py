from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from fm_ai.db.store import Database
from fm_ai.mcp.tools import ToolBackend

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
    def __init__(self, database: Database, data_directory: Path | None = None) -> None:
        self.database = database
        self.data_directory = data_directory or Path.home() / ".fm-ai-assistent"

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
            "loaded": bool(values),
            "snapshot_id": values.get("snapshot_id"),
            "game_date": values.get("game_date"),
            "loaded_at": values.get("loaded_at"),
        }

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
        club = await self.database.fetch_one(
            "SELECT * FROM clubs WHERE LOWER(name)=LOWER(:name) ORDER BY reputation DESC LIMIT 1",
            {"name": args["clubName"]},
        )
        if not club:
            raise ValueError(f"Club not found: {args['clubName']}")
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
        return {"recruitment_case": row, "snapshot": await self._snapshot()}

    async def get_recruitment_board(self, _args: dict[str, Any]) -> dict[str, Any]:
        rows = await self.database.fetch_all("SELECT * FROM recruitment_case ORDER BY updated_at DESC,player_unique_id")
        return {"count": len(rows), "cases": rows, "snapshot": await self._snapshot()}

    async def get_data_status(self, args: dict[str, Any]) -> dict[str, Any]:
        snapshot = await self._snapshot()
        snapshot["live_probe_requested"] = args.get("probeLive", True)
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
        search = {
            "club": None,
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
        candidates = [
            row for row in result["players"] if (row.get("playing_club") or row.get("club")) != args["managingClub"]
        ]
        return {
            "club": args["managingClub"],
            "count": len(candidates),
            "candidates": candidates,
            "snapshot": result["snapshot"],
        }

    async def compare_players(self, args: dict[str, Any]) -> dict[str, Any]:
        ids = args["playerUniqueIds"]
        if not ids:
            return {"players": [], "snapshot": await self._snapshot()}
        params = {f"id{i}": value for i, value in enumerate(ids)}
        rows = await self.database.fetch_all(
            f"SELECT * FROM players WHERE unique_id IN ({','.join(':' + key for key in params)})", params
        )
        ordered = {row["unique_id"]: _clean(row, player=True) for row in rows}
        return {"players": [ordered[value] for value in ids if value in ordered], "snapshot": await self._snapshot()}

    async def find_replacements(self, args: dict[str, Any]) -> dict[str, Any]:
        reference = await self.database.fetch_one(
            "SELECT * FROM players WHERE unique_id=:id", {"id": args["referencePlayerUniqueId"]}
        )
        if not reference:
            raise ValueError("Reference player not found")
        position = args.get("actualPosition") or max(
            POSITION_COLUMNS, key=lambda key: reference.get(POSITION_COLUMNS[key]) or 0
        )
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
        replacements = [row for row in result["players"] if row["player_unique_id"] != args["referencePlayerUniqueId"]]
        return {
            "reference_player": _clean(reference, player=True),
            "position": position,
            "replacements": replacements,
            "snapshot": result["snapshot"],
        }

    async def analyze_squad(self, args: dict[str, Any]) -> dict[str, Any]:
        club = args.get("managingClub")
        rows = (
            await self.database.fetch_all(
                "SELECT * FROM players WHERE LOWER(COALESCE(playing_club,club))=LOWER(:club) ORDER BY ca DESC",
                {"club": club or ""},
            )
            if club
            else []
        )
        depth = {
            position: sum(1 for row in rows if (row.get(column) or 0) >= int(args.get("minimumPositionScore") or 15))
            for position, column in POSITION_COLUMNS.items()
        }
        return {
            "club": club,
            "squad_count": len(rows),
            "position_depth": depth,
            "players": [_clean(row, player=True) for row in rows],
            "snapshot": await self._snapshot(),
        }

    async def optimize_lineup(self, args: dict[str, Any]) -> dict[str, Any]:
        analysis = await self.analyze_squad(args)
        available = analysis["players"]
        excluded = set(args.get("unavailablePlayerUniqueIds") or [])
        used: set[int] = set()
        assignments = []
        for slot, column in POSITION_COLUMNS.items():
            candidates = [
                row
                for row in available
                if row.get("player_unique_id") not in excluded | used
                and (row.get(column) or 0) >= int(args.get("minimumPositionScore") or 15)
                and (args.get("includeInjured") or not row.get("injured"))
            ]
            if candidates:
                player = max(
                    candidates,
                    key=lambda row: ((row.get(column) or 0), (row.get("ca") or 0), -(row.get("player_unique_id") or 0)),
                )
                used.add(player["player_unique_id"])
                assignments.append({"slot": slot, "player": player, "position_score": player.get(column)})
            if len(assignments) == 11:
                break
        return {
            "club": args.get("managingClub"),
            "assignments": assignments,
            "unfilled_slots": max(0, 11 - len(assignments)),
            "snapshot": analysis["snapshot"],
        }

    async def recruit_for_tactic_slot(self, args: dict[str, Any]) -> dict[str, Any]:
        position = list(POSITION_COLUMNS)[(int(args["tacticSlot"]) - 1) % len(POSITION_COLUMNS)]
        result = await self.transfer_shortlist(
            {**args, "managingClub": args.get("managingClub") or "", "position": position}
        )
        result["tactic_slot"] = args["tacticSlot"]
        result["position"] = position
        return result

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
