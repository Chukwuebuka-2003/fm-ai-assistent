from typing import Any

from fm_ai.mcp.schema import LockedAssignment, PlayerQuote


class ToolBackend:
    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"tool": name, "arguments": arguments, "status": "no_snapshot_loaded"}


class ToolSet:
    def __init__(self, backend: ToolBackend | None = None) -> None:
        self.backend = backend or ToolBackend()

    async def fm26_find_clubs(
        self,
        name: str | None = None,
        nation: str | None = None,
        competition: str | None = None,
        reputationMin: int | None = None,
        trainingFacilitiesMin: int | None = None,
        youthFacilitiesMin: int | None = None,
        youthCoachingMin: int | None = None,
        youthRecruitmentMin: int | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_find_clubs", locals())

    async def fm26_get_club_context(self, clubName: str, squadLimit: int | None = None) -> dict[str, Any]:
        return await self._call("fm26_get_club_context", locals())

    async def fm26_find_players(
        self,
        name: str | None = None,
        gender: str | None = None,
        nationality: str | None = None,
        playingNation: str | None = None,
        playingCompetition: str | None = None,
        club: str | None = None,
        ageMin: int | None = None,
        ageMax: int | None = None,
        caMin: int | None = None,
        caMax: int | None = None,
        paMin: int | None = None,
        paMax: int | None = None,
        askingPriceMax: int | None = None,
        salaryWeeklyMax: int | None = None,
        worldReputationMin: int | None = None,
        worldReputationMax: int | None = None,
        transferListed: bool | None = None,
        listedForLoan: bool | None = None,
        transferAgreed: bool | None = None,
        futureTransferClub: str | None = None,
        injured: bool | None = None,
        position: str | None = None,
        minimumPositionScore: int | None = None,
        preferredFoot: str | None = None,
        minimumAttributes: dict[str, int] | None = None,
        sortBy: str | None = None,
        sortDirection: str | None = None,
        offset: int | None = None,
        detailLevel: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_find_players", locals())

    async def fm26_get_player_details(
        self,
        name: str | None = None,
        playerUniqueId: int | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_get_player_details", locals())

    async def fm26_find_staff(
        self,
        name: str | None = None,
        gender: str | None = None,
        nationality: str | None = None,
        club: str | None = None,
        division: str | None = None,
        job: str | None = None,
        ageMin: int | None = None,
        ageMax: int | None = None,
        caMin: int | None = None,
        caMax: int | None = None,
        paMin: int | None = None,
        paMax: int | None = None,
        currentReputationMin: int | None = None,
        worldReputationMin: int | None = None,
        salaryWeeklyMax: int | None = None,
        contractEndFrom: str | None = None,
        contractEndTo: str | None = None,
        minimumAttributes: dict[str, int] | None = None,
        coachingRole: str | None = None,
        minimumCoachingStars: float = None,  # type: ignore[assignment]
        sortBy: str | None = None,
        sortDirection: str | None = None,
        offset: int | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_find_staff", locals())

    async def fm26_get_staff_details(
        self,
        name: str | None = None,
        staffUniqueId: int | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_get_staff_details", locals())

    async def fm26_get_staff_coaching_roles(self) -> dict[str, Any]:
        return await self._call("fm26_get_staff_coaching_roles", locals())

    async def fm26_create_shortlist_file(self, shortlistName: str, playerUniqueIds: list[int]) -> dict[str, Any]:
        return await self._call("fm26_create_shortlist_file", locals())

    async def fm26_get_role_attributes(
        self,
        phase: str | None = None,
        positionGroup: str | None = None,
        roleName: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_get_role_attributes", locals())

    async def fm26_transfer_shortlist(
        self,
        managingClub: str,
        position: str | None = None,
        roleName: str | None = None,
        phase: str | None = None,
        minimumPositionScore: int | None = None,
        maxAge: int | None = None,
        minCurrentAbility: int | None = None,
        minPotentialAbility: int | None = None,
        maxAskingPrice: int | None = None,
        maxWeeklySalary: int | None = None,
        reputationMargin: int | None = None,
        minimumTimeAtCurrentClub: str | None = None,
        minimumEstimatedWillingness: str | None = None,
        transferListed: bool | None = None,
        listedForLoan: bool | None = None,
        transferAgreed: bool | None = None,
        injured: bool | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_transfer_shortlist", locals())

    async def fm26_optimize_lineup(
        self,
        managingClub: str | None = None,
        minimumPositionScore: int | None = None,
        includeInjured: bool | None = None,
        unavailablePlayerUniqueIds: list[int] | None = None,
        lockedAssignments: list[LockedAssignment] | None = None,
        alternativeLimit: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_optimize_lineup", locals())

    async def fm26_recruit_for_tactic_slot(
        self,
        tacticSlot: int,
        managingClub: str | None = None,
        minimumPositionScore: int | None = None,
        maxAge: int | None = None,
        minCurrentAbility: int | None = None,
        minPotentialAbility: int | None = None,
        maxAskingPrice: int | None = None,
        maxWeeklySalary: int | None = None,
        preferredFoot: str | None = None,
        minimumAttributes: dict[str, int] | None = None,
        minimumEstimatedWillingness: str | None = None,
        reputationMargin: int | None = None,
        minimumTimeAtCurrentClub: str | None = None,
        transferListed: bool | None = None,
        listedForLoan: bool | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_recruit_for_tactic_slot", locals())

    async def fm26_analyze_squad(
        self,
        managingClub: str | None = None,
        minimumPositionScore: int | None = None,
        contractHorizonMonths: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_analyze_squad", locals())

    async def fm26_compare_players(
        self,
        playerUniqueIds: list[int],
        managingClub: str | None = None,
        tacticSlot: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_compare_players", locals())

    async def fm26_find_replacements(
        self,
        referencePlayerUniqueId: int,
        managingClub: str | None = None,
        maxAge: int | None = None,
        maxAskingPrice: int | None = None,
        minCurrentAbility: int | None = None,
        actualPosition: str | None = None,
        tacticSlot: int | None = None,
        minimumPositionScore: int | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_find_replacements", locals())

    async def fm26_plan_squad_moves(
        self,
        incomingPlayerUniqueIds: list[int] | None = None,
        outgoingPlayerUniqueIds: list[int] | None = None,
        quotes: list[PlayerQuote] = None,  # type: ignore[assignment]
        managingClub: str | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_plan_squad_moves", locals())

    async def fm26_update_recruitment_case(
        self,
        playerUniqueId: int,
        interestStatus: str | None = None,
        dealStage: str | None = None,
        quotedFee: int | None = None,
        quotedWeeklyWage: int | None = None,
        note: str | None = None,
        source: str | None = None,
        observedGameDate: str | None = None,
        validUntilGameDate: str | None = None,
    ) -> dict[str, Any]:
        return await self._call("fm26_update_recruitment_case", locals())

    async def fm26_get_recruitment_board(self) -> dict[str, Any]:
        return await self._call("fm26_get_recruitment_board", locals())

    async def fm26_get_data_status(self, probeLive: bool | None = None) -> dict[str, Any]:
        return await self._call("fm26_get_data_status", locals())

    async def fm26_refresh_data(self) -> dict[str, Any]:
        return await self._call("fm26_refresh_data", locals())

    async def _call(self, name: str, local_arguments: dict[str, Any]) -> dict[str, Any]:
        arguments = {key: value for key, value in local_arguments.items() if key != "self" and value is not None}
        return await self.backend.call(name, arguments)
