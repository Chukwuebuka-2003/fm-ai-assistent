"""FastMCP tool surface — Java ``@Tool``-equivalent Python functions.

Each method is a properly-annotated ``async`` function so FastMCP renders
``inputSchema`` with required/typed fields matching Java ``@ToolParam``.
The dispatcher (``ToolSet``) routes each invocation to the matching
``ToolBackend`` method.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any, Literal

from pydantic import Field

from fm_ai.mcp.algorithms.staff_ratings import ROLES
from fm_ai.mcp.schema import (
    DealStage,
    DetailLevel,
    EvidenceSource,
    Gender,
    InterestStatus,
    LockedAssignment,
    PhaseFilter,
    PlayerQuote,
    PreferredFoot,
    SortColumn,
    SortDirection,
    StaffSortColumn,
    WillingnessLevel,
)

# ---------------------------------------------------------------------------
# Literal aliases — exported so FastMCP emits a closed enum in the JSON Schema.
# ---------------------------------------------------------------------------

ClubName = Annotated[
    str, Field(min_length=1, description="Club name (exact match, case-insensitive).")
]

ShortListName = Annotated[
    str,
    Field(
        min_length=1,
        max_length=120,
        description="Name shown for the shortlist in FM26 and used for the output filename.",
    ),
]

Name = Annotated[str, Field(description="Name contains filter (case-insensitive).")]

Nation = Annotated[str, Field(description="Nation exact filter (case-insensitive).")]
Competition = Annotated[str, Field(description="Competition exact filter (case-insensitive).")]
ReputationMin = Annotated[
    int, Field(ge=0, le=20_000, description="Minimum club reputation.")
]
FacilitiesMin = Annotated[
    int,
    Field(ge=0, le=20, description="Minimum facility rating on the FM 0-20 scale."),
]
PositiveInt = Annotated[int, Field(ge=0)]
LimitDefault = Annotated[
    int,
    Field(
        default=50,
        ge=1,
        le=250,
        description="Maximum number of items to return.",
    ),
]
SquadLimit = Annotated[
    int,
    Field(
        default=50,
        ge=1,
        le=250,
        description="Maximum squad players to return.",
    ),
]
PlayerUniqueId = Annotated[
    int, Field(ge=1, description="FM26 player UNIQUE_ID (player_unique_id).")
]
StaffUniqueId = Annotated[
    int, Field(ge=1, description="FM26 staff UNIQUE_ID (staff_unique_id).")
]
AgeMin = Annotated[int, Field(ge=10, le=60, description="Minimum age.")]
AgeMax = Annotated[int, Field(ge=10, le=60, description="Maximum age.")]
CaMin = Annotated[int, Field(ge=0, le=200, description="Minimum current ability.")]
PaMin = Annotated[int, Field(ge=0, le=200, description="Minimum potential ability.")]
CaMax = Annotated[int, Field(ge=0, le=200, description="Maximum current ability.")]
PaMax = Annotated[int, Field(ge=0, le=200, description="Maximum potential ability.")]
AskingPriceMax = Annotated[
    int, Field(ge=0, description="Maximum known asking price in pounds.")
]
SalaryWeeklyMax = Annotated[
    int, Field(ge=0, description="Maximum weekly salary in pounds.")
]
ReputationRange = Annotated[
    int, Field(ge=0, le=20_000, description="Reputation threshold on the FM scale.")
]
IsoDate = Annotated[str, Field(description="ISO-8601 date in yyyy-MM-dd.")]
CoachingRole = Annotated[
    str,
    Field(
        description="FM26 coaching assignment key. One of: "
        + ", ".join(role.key for role in ROLES)
        + ".",
    ),
]
MinimumCoachingStars = Annotated[
    float,
    Field(
        ge=0.5,
        le=5.0,
        description="Minimum calculated coaching rating from 0.5 to 5 stars.",
    ),
]
StaffAttributes = Annotated[
    dict[str, int],
    Field(
        description=(
            "Minimum staff attributes keyed by English snake_case name, "
            "for example {judging_player_ability:16, judging_player_potential:17}."
        ),
    ),
]
PlayerAttributes = Annotated[
    dict[str, int],
    Field(
        description=(
            "Minimum player attributes keyed by MCP column name, "
            "for example {PASSING:14, DECISIONS:13}."
        ),
    ),
]
Offset = Annotated[
    int, Field(default=0, ge=0, description="Number of matches to skip.")
]
TransferShortlistLimit = Annotated[
    int,
    Field(
        default=8,
        ge=1,
        le=30,
        description="Maximum candidates. Defaults to 8, maximum 30.",
    ),
]
GenericLimit = Annotated[
    int, Field(default=8, ge=1, le=30, description="Maximum items to return.")
]
AlternativeLimit = Annotated[
    int,
    Field(
        default=3,
        ge=0,
        le=10,
        description="Alternatives per tactic slot. Defaults to 3, maximum 10.",
    ),
]
ContractHorizon = Annotated[
    int, Field(default=12, ge=1, le=60, description="Contract-risk horizon in months.")
]
PlayerUniqueIdsArg = Annotated[
    list[int],
    Field(
        min_length=1,
        description="Two to eight FM26 player UNIQUE_ID values for compare, or any order list for shortlist creation.",
    ),
]
LockedAssignmentsArg = Annotated[
    list[LockedAssignment],
    Field(
        description="Assignments that must be used, each containing tacticSlot and playerUniqueId."
    ),
]
QuotesArg = Annotated[
    list[PlayerQuote],
    Field(
        description="Optional verified fee and weekly-wage quotes keyed by player UNIQUE_ID."
    ),
]
PositionLiteral = Literal[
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
PositionCode = Annotated[
    PositionLiteral,
    Field(
        description=(
            "Position code such as GK, DL, DC, DR, WBL, DMC, MC, AML, AMR or ST. Full names also work."
        )
    ),
]
MinimumPositionScore = Annotated[
    int, Field(default=15, ge=1, le=20, description="Minimum positional ability 1-20.")
]
TacticSlot = Annotated[
    int, Field(ge=1, description="One-based slot in the loaded tactic.")
]
Period = Annotated[
    str,
    Field(
        description=(
            "ISO-8601 period like P1Y or plain days like 365. Defaults to P1Y when omitted."
        )
    ),
]
FutureTransferClub = Annotated[
    str, Field(description="Future transfer destination club exact filter.")
]
PlayingNation = Annotated[
    str, Field(description="Playing nation exact filter (case-insensitive).")
]
PlayingCompetition = Annotated[
    str, Field(description="Playing competition exact filter (case-insensitive).")
]
ClubOrPlayingClub = Annotated[
    str, Field(description="Club or playing club exact filter (case-insensitive).")
]
Note = Annotated[str, Field(description="Short supporting note.", max_length=2048)]


# ---------------------------------------------------------------------------
# Tool backend protocol + dispatcher.
# ---------------------------------------------------------------------------


class ToolBackend:
    """Protocol for MCP tool handlers.

    Each ``async def`` method mirrors one Java ``@Tool`` annotation. The
    FastMCP layer wraps the dispatcher (``ToolSet``) and forwards the raw
    JSON arguments.
    """

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"tool": name, "arguments": arguments, "status": "no_snapshot_loaded"}


def _drop_none(arguments: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in arguments.items() if value is not None}


class ToolSet:
    def __init__(self, backend: ToolBackend | None = None) -> None:
        self.backend = backend or ToolBackend()

    async def fm26_find_clubs(
        self,
        name: Name | None = None,
        nation: Nation | None = None,
        competition: Competition | None = None,
        reputationMin: ReputationMin | None = None,
        trainingFacilitiesMin: FacilitiesMin | None = None,
        youthFacilitiesMin: FacilitiesMin | None = None,
        youthCoachingMin: FacilitiesMin | None = None,
        youthRecruitmentMin: FacilitiesMin | None = None,
        limit: LimitDefault = 50,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_find_clubs",
            _drop_none(
                {
                    "name": name,
                    "nation": nation,
                    "competition": competition,
                    "reputationMin": reputationMin,
                    "trainingFacilitiesMin": trainingFacilitiesMin,
                    "youthFacilitiesMin": youthFacilitiesMin,
                    "youthCoachingMin": youthCoachingMin,
                    "youthRecruitmentMin": youthRecruitmentMin,
                    "limit": limit,
                }
            ),
        )

    async def fm26_get_club_context(
        self,
        clubName: ClubName,
        squadLimit: SquadLimit = 50,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_get_club_context",
            _drop_none({"clubName": clubName, "squadLimit": squadLimit}),
        )

    async def fm26_find_players(
        self,
        name: Name | None = None,
        gender: Gender | None = None,
        nationality: Nation | None = None,
        playingNation: PlayingNation | None = None,
        playingCompetition: PlayingCompetition | None = None,
        club: ClubOrPlayingClub | None = None,
        ageMin: AgeMin | None = None,
        ageMax: AgeMax | None = None,
        caMin: CaMin | None = None,
        caMax: CaMax | None = None,
        paMin: PaMin | None = None,
        paMax: PaMax | None = None,
        askingPriceMax: AskingPriceMax | None = None,
        salaryWeeklyMax: SalaryWeeklyMax | None = None,
        worldReputationMin: ReputationRange | None = None,
        worldReputationMax: ReputationRange | None = None,
        transferListed: bool | None = None,
        listedForLoan: bool | None = None,
        transferAgreed: bool | None = None,
        futureTransferClub: FutureTransferClub | None = None,
        injured: bool | None = None,
        position: PositionCode | None = None,
        minimumPositionScore: MinimumPositionScore = 15,
        preferredFoot: PreferredFoot | None = None,
        minimumAttributes: PlayerAttributes | None = None,
        sortBy: SortColumn = "pa",
        sortDirection: SortDirection = "desc",
        offset: Offset = 0,
        detailLevel: DetailLevel = "compact",
        limit: LimitDefault = 50,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_find_players",
            _drop_none(
                {
                    "name": name,
                    "gender": gender,
                    "nationality": nationality,
                    "playingNation": playingNation,
                    "playingCompetition": playingCompetition,
                    "club": club,
                    "ageMin": ageMin,
                    "ageMax": ageMax,
                    "caMin": caMin,
                    "caMax": caMax,
                    "paMin": paMin,
                    "paMax": paMax,
                    "askingPriceMax": askingPriceMax,
                    "salaryWeeklyMax": salaryWeeklyMax,
                    "worldReputationMin": worldReputationMin,
                    "worldReputationMax": worldReputationMax,
                    "transferListed": transferListed,
                    "listedForLoan": listedForLoan,
                    "transferAgreed": transferAgreed,
                    "futureTransferClub": futureTransferClub,
                    "injured": injured,
                    "position": position,
                    "minimumPositionScore": minimumPositionScore,
                    "preferredFoot": preferredFoot,
                    "minimumAttributes": minimumAttributes,
                    "sortBy": sortBy,
                    "sortDirection": sortDirection,
                    "offset": offset,
                    "detailLevel": detailLevel,
                    "limit": limit,
                }
            ),
        )

    async def fm26_get_player_details(
        self,
        name: Name | None = None,
        playerUniqueId: PlayerUniqueId | None = None,
        limit: LimitDefault = 50,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_get_player_details",
            _drop_none({"name": name, "playerUniqueId": playerUniqueId, "limit": limit}),
        )

    async def fm26_find_staff(
        self,
        name: Name | None = None,
        gender: Gender | None = None,
        nationality: Nation | None = None,
        club: Nation | None = None,
        division: Nation | None = None,
        job: Name | None = None,
        ageMin: AgeMin | None = None,
        ageMax: AgeMax | None = None,
        caMin: CaMin | None = None,
        caMax: CaMax | None = None,
        paMin: PaMin | None = None,
        paMax: PaMax | None = None,
        currentReputationMin: ReputationRange | None = None,
        worldReputationMin: ReputationRange | None = None,
        salaryWeeklyMax: SalaryWeeklyMax | None = None,
        contractEndFrom: IsoDate | None = None,
        contractEndTo: IsoDate | None = None,
        minimumAttributes: StaffAttributes | None = None,
        coachingRole: CoachingRole | None = None,
        minimumCoachingStars: MinimumCoachingStars | None = None,
        sortBy: StaffSortColumn = "ca",
        sortDirection: SortDirection = "desc",
        offset: Offset = 0,
        limit: LimitDefault = 50,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_find_staff",
            _drop_none(
                {
                    "name": name,
                    "gender": gender,
                    "nationality": nationality,
                    "club": club,
                    "division": division,
                    "job": job,
                    "ageMin": ageMin,
                    "ageMax": ageMax,
                    "caMin": caMin,
                    "caMax": caMax,
                    "paMin": paMin,
                    "paMax": paMax,
                    "currentReputationMin": currentReputationMin,
                    "worldReputationMin": worldReputationMin,
                    "salaryWeeklyMax": salaryWeeklyMax,
                    "contractEndFrom": contractEndFrom,
                    "contractEndTo": contractEndTo,
                    "minimumAttributes": minimumAttributes,
                    "coachingRole": coachingRole,
                    "minimumCoachingStars": minimumCoachingStars,
                    "sortBy": sortBy,
                    "sortDirection": sortDirection,
                    "offset": offset,
                    "limit": limit,
                }
            ),
        )

    async def fm26_get_staff_details(
        self,
        name: Name | None = None,
        staffUniqueId: StaffUniqueId | None = None,
        limit: LimitDefault = 50,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_get_staff_details",
            _drop_none({"name": name, "staffUniqueId": staffUniqueId, "limit": limit}),
        )

    async def fm26_get_staff_coaching_roles(self) -> dict[str, Any]:
        return await self.backend.call("fm26_get_staff_coaching_roles", {})

    async def fm26_create_shortlist_file(
        self,
        shortlistName: ShortListName,
        playerUniqueIds: PlayerUniqueIdsArg,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_create_shortlist_file",
            {"shortlistName": shortlistName, "playerUniqueIds": list(playerUniqueIds)},
        )

    async def fm26_get_role_attributes(
        self,
        phase: PhaseFilter | None = None,
        positionGroup: Name | None = None,
        roleName: Name | None = None,
        limit: LimitDefault = 50,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_get_role_attributes",
            _drop_none(
                {"phase": phase, "positionGroup": positionGroup, "roleName": roleName, "limit": limit}
            ),
        )

    async def fm26_transfer_shortlist(
        self,
        managingClub: ClubName,
        position: PositionCode | None = None,
        roleName: Name | None = None,
        phase: PhaseFilter | None = None,
        minimumPositionScore: MinimumPositionScore = 15,
        maxAge: AgeMax | None = None,
        minCurrentAbility: CaMin | None = None,
        minPotentialAbility: PaMin | None = None,
        maxAskingPrice: AskingPriceMax | None = None,
        maxWeeklySalary: SalaryWeeklyMax | None = None,
        reputationMargin: ReputationRange | None = None,
        minimumTimeAtCurrentClub: Period | None = None,
        minimumEstimatedWillingness: WillingnessLevel = "low",
        transferListed: bool | None = None,
        listedForLoan: bool | None = None,
        transferAgreed: bool | None = None,
        injured: bool | None = None,
        limit: TransferShortlistLimit = 8,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_transfer_shortlist",
            _drop_none(
                {
                    "managingClub": managingClub,
                    "position": position,
                    "roleName": roleName,
                    "phase": phase,
                    "minimumPositionScore": minimumPositionScore,
                    "maxAge": maxAge,
                    "minCurrentAbility": minCurrentAbility,
                    "minPotentialAbility": minPotentialAbility,
                    "maxAskingPrice": maxAskingPrice,
                    "maxWeeklySalary": maxWeeklySalary,
                    "reputationMargin": reputationMargin,
                    "minimumTimeAtCurrentClub": minimumTimeAtCurrentClub,
                    "minimumEstimatedWillingness": minimumEstimatedWillingness,
                    "transferListed": transferListed,
                    "listedForLoan": listedForLoan,
                    "transferAgreed": transferAgreed,
                    "injured": injured,
                    "limit": limit,
                }
            ),
        )

    async def fm26_optimize_lineup(
        self,
        managingClub: ClubName | None = None,
        minimumPositionScore: MinimumPositionScore = 15,
        includeInjured: bool = False,
        unavailablePlayerUniqueIds: list[PlayerUniqueId] | None = None,
        lockedAssignments: LockedAssignmentsArg | None = None,
        alternativeLimit: AlternativeLimit = 3,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_optimize_lineup",
            _drop_none(
                {
                    "managingClub": managingClub,
                    "minimumPositionScore": minimumPositionScore,
                    "includeInjured": includeInjured,
                    "unavailablePlayerUniqueIds": (
                        list(unavailablePlayerUniqueIds) if unavailablePlayerUniqueIds else None
                    ),
                    "lockedAssignments": (
                        [item.model_dump() for item in lockedAssignments]
                        if lockedAssignments
                        else None
                    ),
                    "alternativeLimit": alternativeLimit,
                }
            ),
        )

    async def fm26_recruit_for_tactic_slot(
        self,
        tacticSlot: TacticSlot,
        managingClub: ClubName | None = None,
        minimumPositionScore: MinimumPositionScore = 15,
        maxAge: AgeMax | None = None,
        minCurrentAbility: CaMin | None = None,
        minPotentialAbility: PaMin | None = None,
        maxAskingPrice: AskingPriceMax | None = None,
        maxWeeklySalary: SalaryWeeklyMax | None = None,
        preferredFoot: PreferredFoot | None = None,
        minimumAttributes: PlayerAttributes | None = None,
        minimumEstimatedWillingness: WillingnessLevel = "low",
        reputationMargin: ReputationRange | None = None,
        minimumTimeAtCurrentClub: Period | None = None,
        transferListed: bool | None = None,
        listedForLoan: bool | None = None,
        limit: TransferShortlistLimit = 8,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_recruit_for_tactic_slot",
            _drop_none(
                {
                    "tacticSlot": tacticSlot,
                    "managingClub": managingClub,
                    "minimumPositionScore": minimumPositionScore,
                    "maxAge": maxAge,
                    "minCurrentAbility": minCurrentAbility,
                    "minPotentialAbility": minPotentialAbility,
                    "maxAskingPrice": maxAskingPrice,
                    "maxWeeklySalary": maxWeeklySalary,
                    "preferredFoot": preferredFoot,
                    "minimumAttributes": minimumAttributes,
                    "minimumEstimatedWillingness": minimumEstimatedWillingness,
                    "reputationMargin": reputationMargin,
                    "minimumTimeAtCurrentClub": minimumTimeAtCurrentClub,
                    "transferListed": transferListed,
                    "listedForLoan": listedForLoan,
                    "limit": limit,
                }
            ),
        )

    async def fm26_analyze_squad(
        self,
        managingClub: ClubName | None = None,
        minimumPositionScore: MinimumPositionScore = 15,
        contractHorizonMonths: ContractHorizon = 12,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_analyze_squad",
            _drop_none(
                {
                    "managingClub": managingClub,
                    "minimumPositionScore": minimumPositionScore,
                    "contractHorizonMonths": contractHorizonMonths,
                }
            ),
        )

    async def fm26_compare_players(
        self,
        playerUniqueIds: PlayerUniqueIdsArg,
        managingClub: ClubName | None = None,
        tacticSlot: TacticSlot | None = None,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_compare_players",
            _drop_none(
                {
                    "playerUniqueIds": list(playerUniqueIds),
                    "managingClub": managingClub,
                    "tacticSlot": tacticSlot,
                }
            ),
        )

    async def fm26_find_replacements(
        self,
        referencePlayerUniqueId: PlayerUniqueId,
        managingClub: ClubName | None = None,
        maxAge: AgeMax | None = None,
        maxAskingPrice: AskingPriceMax | None = None,
        minCurrentAbility: CaMin | None = None,
        actualPosition: PositionCode | None = None,
        tacticSlot: TacticSlot | None = None,
        minimumPositionScore: MinimumPositionScore = 15,
        limit: GenericLimit = 8,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_find_replacements",
            _drop_none(
                {
                    "referencePlayerUniqueId": referencePlayerUniqueId,
                    "managingClub": managingClub,
                    "maxAge": maxAge,
                    "maxAskingPrice": maxAskingPrice,
                    "minCurrentAbility": minCurrentAbility,
                    "actualPosition": actualPosition,
                    "tacticSlot": tacticSlot,
                    "minimumPositionScore": minimumPositionScore,
                    "limit": limit,
                }
            ),
        )

    async def fm26_plan_squad_moves(
        self,
        incomingPlayerUniqueIds: list[PlayerUniqueId] | None = None,
        outgoingPlayerUniqueIds: list[PlayerUniqueId] | None = None,
        quotes: QuotesArg | None = None,
        managingClub: ClubName | None = None,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_plan_squad_moves",
            _drop_none(
                {
                    "incomingPlayerUniqueIds": (
                        list(incomingPlayerUniqueIds) if incomingPlayerUniqueIds else None
                    ),
                    "outgoingPlayerUniqueIds": (
                        list(outgoingPlayerUniqueIds) if outgoingPlayerUniqueIds else None
                    ),
                    "quotes": [quote.model_dump() for quote in quotes] if quotes else None,
                    "managingClub": managingClub,
                }
            ),
        )

    async def fm26_update_recruitment_case(
        self,
        playerUniqueId: PlayerUniqueId,
        interestStatus: InterestStatus | None = None,
        dealStage: DealStage | None = None,
        quotedFee: Annotated[int, Field(ge=0)] | None = None,
        quotedWeeklyWage: Annotated[int, Field(ge=0)] | None = None,
        note: Note | None = None,
        source: EvidenceSource = "user",
        observedGameDate: IsoDate | None = None,
        validUntilGameDate: IsoDate | None = None,
    ) -> dict[str, Any]:
        return await self.backend.call(
            "fm26_update_recruitment_case",
            _drop_none(
                {
                    "playerUniqueId": playerUniqueId,
                    "interestStatus": interestStatus,
                    "dealStage": dealStage,
                    "quotedFee": quotedFee,
                    "quotedWeeklyWage": quotedWeeklyWage,
                    "note": note,
                    "source": source,
                    "observedGameDate": observedGameDate,
                    "validUntilGameDate": validUntilGameDate,
                }
            ),
        )

    async def fm26_get_recruitment_board(self) -> dict[str, Any]:
        return await self.backend.call("fm26_get_recruitment_board", {})

    async def fm26_get_data_status(
        self,
        probeLive: bool = True,
    ) -> dict[str, Any]:
        return await self.backend.call("fm26_get_data_status", {"probeLive": probeLive})

    async def fm26_refresh_data(self) -> dict[str, Any]:
        return await self.backend.call("fm26_refresh_data", {})


__all__ = [
    "ClubName",
    "ToolBackend",
    "ToolSet",
]
