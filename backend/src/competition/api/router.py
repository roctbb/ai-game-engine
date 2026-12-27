from __future__ import annotations

import asyncio
from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.auth import get_current_session, require_roles
from execution.api.access import visible_result_payload
from app.dependencies import ServiceContainer, get_container
from identity.domain.model import AppSession, UserRole
from shared.api.sse import sse_envelope, sse_event, sse_payload_hash
from shared.kernel import ForbiddenError, InvariantViolationError, NotFoundError, utc_now
from training_lobby.domain.model import Lobby, LobbyAccess
from competition.application.presentation import as_utc
from competition.api.projection import Projector
from competition.api.show_feed import show_feed
from competition.api.schemas import (
    AdvanceCompetitionRequest,
    BanEntrantRequest,
    ChooseProgram,
    PersonalLineup,
    CompetitionMatchResponse,
    CompetitionResponse,
    HostedShowResponse,
    ShowCommand,
    CompetitionRoundResponse,
    CompetitionRunItemResponse,
    CreateCompetitionRequest,
    PatchCompetitionRequest,
    RegisterTeamRequest,
    ResolveMatchTieRequest,
    RequestedByRequest,
    SetEntrantReadyRequest,
)
from competition.application.service import CreateCompetitionInput, ResolveTieInput
from competition.domain.model import Competition, CompetitionCodePolicy, CompetitionFormat, CompetitionMatchStatus, CompetitionPresentationMode, CompetitionStatus, TieBreakPolicy

router = APIRouter(prefix="/competitions", tags=["competition"])
_TERMINAL_COMPETITION_STATUSES = {CompetitionStatus.FINISHED}


def _published_run_times(competitions: list[Competition], container: ServiceContainer) -> dict[str, datetime]:
    run_ids = {
        rid for competition in competitions for round_item in competition.rounds
        for match in round_item.matches if not match.show_started_at and not round_item.unpublished(match)
        for rid in match.run_ids_by_team.values()
    }
    return container.execution.run_times(run_ids)


def _match_response(match, *, unpublished: bool, times: dict[str, datetime]) -> CompetitionMatchResponse:
    runs = {} if unpublished else dict(match.run_ids_by_team)
    return CompetitionMatchResponse(
        match_id=match.match_id,
        round_index=match.round_index,
        team_ids=list(match.team_ids),
        status=match.status,
        selection=match.selection.public() if match.selection else None,
        run_ids_by_team=runs,
        played_at=None if unpublished else (
            as_utc(match.show_started_at) if match.show_started_at
            else min((as_utc(times[rid]) for rid in runs.values() if rid in times), default=None)
        ),
        scores_by_team=dict(match.scores_by_team),
        placements_by_team=dict(match.placements_by_team),
        advanced_team_ids=list(match.advanced_team_ids),
        tie_break_reason=match.tie_break_reason,
        series_scores_by_team=dict(match.series_scores_by_team),
        replay_of_match_id=match.replay_of_match_id,
        replay_match_id=match.replay_match_id,
        attempt_number=match.attempt_number,
    )


def _round_response(round_item, times: dict[str, datetime]) -> CompetitionRoundResponse:
    return CompetitionRoundResponse(
        round_index=round_item.round_index,
        status=round_item.status,
        matches=[_match_response(match, unpublished=round_item.unpublished(match), times=times) for match in round_item.matches],
    )


def _show_response(competition: Competition) -> HostedShowResponse | None:
    from competition.domain.series import match_points, standings
    show = competition.hosted_show
    if not show:
        return None
    current = competition.rounds[-1]
    match = next(item for item in current.matches if item.match_id == show.match_id)
    series = competition.format is CompetitionFormat.BALANCED_SERIES
    previous = standings(competition, before_match=show.match_id) if series else []
    return HostedShowResponse(
        **show.snapshot(),
        round_index=current.round_index,
        member_names={key: list(entrant.member_names) for key, entrant in competition.entrants.items()
                      if entrant.member_names},
        points_by_team=match_points(match) if series else {},
        previous_ranks={row["team_id"]: row["rank"] for row in previous} if any(
            row["played"] for row in previous) else {},
    )


def _to_response(
    competition: Competition, *, container: ServiceContainer, times: dict[str, datetime] | None = None,
) -> CompetitionResponse:
    from competition.domain.series import standings
    if times is None:
        times = _published_run_times([competition], container)
    published = competition.published_run_ids()
    return CompetitionResponse(
        created_at=as_utc(competition.created_at),
        lineup_rules=competition.lineup_rules,
        participant_crests={key: entrant.crest for key, entrant in competition.entrants.items() if entrant.crest},
        standings=standings(competition) if competition.format.value == "balanced_series" else [],
        participant_names={key: entrant.display_name or container.team_workspace.get_team(key).name
                           for key, entrant in competition.entrants.items()},
        competition_id=competition.competition_id,
        game_id=competition.game_id,
        game_version_id=competition.game_version_id,
        lobby_id=competition.lobby_id,
        title=competition.title,
        format=competition.format,
        tie_break_policy=competition.tie_break_policy,
        code_policy=competition.code_policy,
        presentation_mode=competition.presentation_mode,
        broadcast=container.competition.broadcast(competition),
        hosted_show=_show_response(competition),
        advancement_top_k=competition.advancement_top_k,
        min_match_size=competition.min_match_size,
        match_size=competition.match_size,
        status=competition.status,
        entrants=[
            {
                "team_id": entrant.team_id,
                "ready": entrant.ready,
                "banned": entrant.banned,
                "blocker_reason": entrant.blocker_reason,
            }
            for entrant in competition.entrants.values()
        ],
        rounds=[_round_response(round_item, times) for round_item in competition.rounds],
        current_round_index=competition.current_round_index,
        winner_team_ids=list(competition.winner_team_ids),
        pending_reason=competition.pending_reason,
        last_scheduled_run_ids=[rid for rid in competition.last_scheduled_run_ids if published is None or rid in published],
    )


def _lobby_viewer(lobby: Lobby | None, session: AppSession) -> bool:
    return lobby is not None and (
        lobby.access is LobbyAccess.PUBLIC or session.subject in (lobby.roster or {}).get("members", {})
    )


def _can_view_competition(
    *,
    container: ServiceContainer,
    session: AppSession,
    competition: Competition,
) -> bool:
    if session.role in {UserRole.TEACHER, UserRole.ADMIN}:
        return True
    user_teams = container.team_workspace.list_teams_by_game_and_captain(
        game_id=competition.game_id,
        captain_user_id=session.nickname,
    )
    if any(team.team_id in competition.entrants for team in user_teams):
        return True
    if competition.lobby_id:
        lobby = container.training_lobby.get_lobby(competition.lobby_id)
        if _lobby_viewer(lobby, session):
            return True
        return (
            container.training_lobby.find_user_team_in_lobby(
                lobby_id=competition.lobby_id,
                user_id=session.nickname,
            )
            is not None
        )
    return False


def _ensure_can_view_competition(
    *,
    container: ServiceContainer,
    session: AppSession,
    competition: Competition,
) -> None:
    if not _can_view_competition(container=container, session=session, competition=competition):
        raise ForbiddenError("Просматривать соревнование может только участник, преподаватель или админ")


def _reconcile_competition_if_ready(
    *,
    container: ServiceContainer,
    competition: Competition,
) -> Competition:
    waiting_on_tie = competition.status is CompetitionStatus.PAUSED and competition.presentation_mode is CompetitionPresentationMode.SEQUENTIAL and any(
        match.status is CompetitionMatchStatus.AWAITING_TIEBREAK
        for round_item in competition.rounds for match in round_item.matches
    )
    show = competition.hosted_show
    if show:
        if competition.awaiting_selection or ((show.frame_count or show.duration_ms) and not show.due(utc_now())):
            return competition
        if competition.status not in {CompetitionStatus.RUNNING, CompetitionStatus.COMPLETED}:
            return competition
    elif competition.status is not CompetitionStatus.RUNNING and not waiting_on_tie:
        return competition
    try:
        return container.competition.advance_competition(
            competition_id=competition.competition_id,
            requested_by="system",
            start_next_round=False,
        )
    except InvariantViolationError:
        return competition


@router.get("", response_model=list[CompetitionResponse])
def list_competitions(
    lobby_id: str | None = None,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> list[CompetitionResponse]:
    visible: list[Competition] = []
    for item in container.competition.list_competitions(lobby_id=lobby_id):
        if not _can_view_competition(container=container, session=session, competition=item):
            continue
        visible.append(_reconcile_competition_if_ready(container=container, competition=item))
    times = _published_run_times(visible, container)
    return [_to_response(item, container=container, times=times) for item in visible]


@router.post("", response_model=CompetitionResponse)
def create_competition(
    request: CreateCompetitionRequest,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    if request.lobby_id is not None:
        raise InvariantViolationError("Соревнование для лобби запускается через endpoint лобби")
    competition = container.competition.create_competition(
        CreateCompetitionInput(
            game_id=request.game_id,
            lobby_id=None,
            title=request.title,
            format=CompetitionFormat(request.format),
            tie_break_policy=TieBreakPolicy(request.tie_break_policy),
            code_policy=CompetitionCodePolicy(request.code_policy),
            advancement_top_k=request.advancement_top_k,
            match_size=request.match_size,
            presentation_mode=request.presentation_mode,
        )
    )
    return _to_response(competition, container=container)


@router.get("/{competition_id}", response_model=CompetitionResponse)
def get_competition(
    competition_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    competition = container.competition.get_competition(competition_id)
    _ensure_can_view_competition(container=container, session=session, competition=competition)
    competition = _reconcile_competition_if_ready(container=container, competition=competition)
    return _to_response(competition, container=container)


@router.patch("/{competition_id}", response_model=CompetitionResponse)
def patch_competition(
    competition_id: str,
    request: PatchCompetitionRequest,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    competition = container.competition.update_competition(
        competition_id=competition_id,
        title=request.title,
        tie_break_policy=TieBreakPolicy(request.tie_break_policy) if request.tie_break_policy is not None else None,
        code_policy=CompetitionCodePolicy(request.code_policy) if request.code_policy is not None else None,
        advancement_top_k=request.advancement_top_k,
        match_size=request.match_size,
        presentation_mode=request.presentation_mode,
    )
    return _to_response(competition, container=container)


def _screen_data(container: ServiceContainer, competition: Competition, projector: Projector) -> dict | None:
    payload = projector.read(container, competition, utc_now())
    if payload is not None and "game" in payload:
        payload["competition"] = _to_response(competition, container=container).model_dump(mode="json")
    return payload


def _show_for_viewer(
    competition_id: str, session: AppSession, container: ServiceContainer,
) -> Competition:
    competition = container.competition.get_competition(competition_id)
    _ensure_can_view_competition(container=container, session=session, competition=competition)
    if competition.hosted_show is None:
        raise InvariantViolationError("Турнир проходит без ведущего")
    return competition


@router.get("/{competition_id}/show")
def get_show(
    competition_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> dict:
    competition = _show_for_viewer(competition_id, session, container)
    competition = _reconcile_competition_if_ready(container=container, competition=competition)
    return _screen_data(container, competition, Projector()) or {}


def _my_team(container: ServiceContainer, competition: Competition, session: AppSession) -> str | None:
    if not competition.lineup_rules or not competition.lobby_id:
        return None
    return container.training_lobby.get_lobby(competition.lobby_id).member_team(session.subject)


@router.get("/{competition_id}/lineup", response_model=PersonalLineup | None)
def personal_lineup(
    competition_id: str,
    response: Response,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
):
    # This information must never be embedded in the shared projector feed.
    response.headers["Cache-Control"] = "private, no-store"
    competition = _show_for_viewer(competition_id, session, container)
    competition = _reconcile_competition_if_ready(container=container, competition=competition)
    return container.competition.personal_lineup(
        competition, team_id=_my_team(container, competition, session), subject=session.subject,
    )


@router.post("/{competition_id}/lineup", response_model=PersonalLineup)
async def choose_program(
    competition_id: str,
    request: ChooseProgram,
    response: Response,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
):
    def choose():
        competition = _show_for_viewer(competition_id, session, container)
        return container.competition.choose_program(
            competition_id, team_id=_my_team(container, competition, session),
            subject=session.subject, **request.model_dump(),
        )

    response.headers["Cache-Control"] = "private, no-store"
    result = await run_in_threadpool(choose)
    if request.confirm:
        show_feed(container.competition, competition_id).wake()
    return result


@router.get("/{competition_id}/show/stream")
def stream_show(
    request: Request,
    competition_id: str,
    max_events: int = 0,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> StreamingResponse:
    # Validate access before opening a stream. Only public screen data is shared.
    _show_for_viewer(competition_id, session, container)

    def read(projector: Projector) -> tuple[Competition, Lobby | None, dict | None]:
        competition = container.competition.get_competition(competition_id)
        competition = _reconcile_competition_if_ready(container=container, competition=competition)
        lobby = None
        if competition.lobby_id:
            try:
                lobby = container.training_lobby.get_lobby(competition.lobby_id)
            except NotFoundError:
                pass  # A standalone tournament may outlive its lobby.
        return competition, lobby, _screen_data(container, competition, projector)

    async def _events():
        feed = show_feed(container.competition, competition_id)
        sequence = None
        emitted = 0
        last_message = utc_now()
        while not await request.is_disconnected():
            update = await feed.after(sequence, read)
            # Check every viewer on every update using the same fresh lobby snapshot.
            if session.role not in {UserRole.ADMIN, UserRole.TEACHER} and not _lobby_viewer(update.lobby, session):
                if not await run_in_threadpool(
                    _can_view_competition, container=container, session=session, competition=update.competition,
                ):
                    break
            message = update.message(sequence)
            sequence = update.sequence
            if message is not None:
                yield message
                last_message = utc_now()
                emitted += 1
                if update.competition.status is CompetitionStatus.FINISHED or (0 < max_events <= emitted):
                    break
            elif (utc_now() - last_message).total_seconds() >= 5:
                yield ": keepalive\n\n"
                last_message = utc_now()

    return StreamingResponse(
        _events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/{competition_id}/show", response_model=CompetitionResponse)
async def control_show(
    competition_id: str,
    request: ShowCommand,
    session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    competition = await run_in_threadpool(
        container.competition.control_show, competition_id, requested_by=session.nickname, **request.model_dump(),
    )
    show_feed(container.competition, competition_id).wake()
    return await run_in_threadpool(_to_response, competition, container=container)


@router.get("/{competition_id}/stream")
def stream_competition(
    request: Request,
    competition_id: str,
    poll_interval_ms: int = 1000,
    max_events: int = 0,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> StreamingResponse:
    competition = container.competition.get_competition(competition_id)
    _ensure_can_view_competition(container=container, session=session, competition=competition)
    interval = max(50, min(poll_interval_ms, 10_000)) / 1000
    max_events_bounded = max(0, min(max_events, 10_000))

    async def _events():
        emitted = 0
        last_signature = ""

        def _build_payload() -> dict[str, object]:
            competition = container.competition.get_competition(competition_id)
            _ensure_can_view_competition(container=container, session=session, competition=competition)
            competition = _reconcile_competition_if_ready(container=container, competition=competition)
            return _to_response(competition, container=container).model_dump(mode="json")

        while True:
            if await request.is_disconnected():
                break
            competition_payload = await run_in_threadpool(_build_payload)
            signature = sse_payload_hash(competition_payload)
            if signature != last_signature:
                last_signature = signature
                status = str(competition_payload.get("status", ""))
                yield sse_event(
                    "agp.update",
                    sse_envelope(
                        channel="competition",
                        entity_id=competition_id,
                        kind="snapshot",
                        payload=competition_payload,
                        status=status,
                    ),
                )
                emitted += 1
                if max_events_bounded > 0 and emitted >= max_events_bounded:
                    break
                if status in {item.value for item in _TERMINAL_COMPETITION_STATUSES}:
                    yield sse_event(
                        "agp.terminal",
                        sse_envelope(
                            channel="competition",
                            entity_id=competition_id,
                            kind="terminal",
                            payload={"competition_id": competition_id},
                            status=status,
                        ),
                    )
                    break
            else:
                yield sse_event(
                    "agp.keepalive",
                    sse_envelope(channel="competition", entity_id=competition_id, kind="keepalive"),
                )
            await asyncio.sleep(interval)

    return StreamingResponse(
        _events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{competition_id}/register", response_model=CompetitionResponse)
def register_team(
    competition_id: str,
    request: RegisterTeamRequest,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    competition = container.competition.get_competition(competition_id)
    state = None
    if competition.lobby_id:
        lobby = container.training_lobby.get_lobby(competition.lobby_id)
        state = lobby.teams.get(request.team_id)
    return _to_response(
        container.competition.register_team(
            competition_id=competition_id,
            team_id=request.team_id,
            crest=state.crest if state else None,
        ),
        container=container,
    )


@router.post("/{competition_id}/unregister", response_model=CompetitionResponse)
def unregister_team(
    competition_id: str,
    request: RegisterTeamRequest,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    return _to_response(
        container.competition.unregister_team(
            competition_id=competition_id,
            team_id=request.team_id,
        ),
        container=container,
    )


@router.post("/{competition_id}/start", response_model=CompetitionResponse)
def start_competition(
    competition_id: str,
    request: RequestedByRequest,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    return _to_response(
        container.competition.start_competition(
            competition_id=competition_id,
            requested_by=request.requested_by,
        ),
        container=container,
    )


@router.post("/{competition_id}/pause", response_model=CompetitionResponse)
def pause_competition(
    competition_id: str,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    return _to_response(container.competition.pause_competition(competition_id), container=container)


@router.post("/{competition_id}/finish", response_model=CompetitionResponse)
def finish_competition(
    competition_id: str,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    return _to_response(container.competition.finish_competition(competition_id), container=container)


@router.post("/{competition_id}/advance", response_model=CompetitionResponse)
def advance_competition(
    competition_id: str,
    request: AdvanceCompetitionRequest,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    return _to_response(
        container.competition.advance_competition(
            competition_id=competition_id,
            requested_by=request.requested_by,
        ),
        container=container,
    )


@router.post("/{competition_id}/matches/{match_id}/retry", response_model=CompetitionResponse)
def retry_failed_match(
    competition_id: str,
    match_id: str,
    session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    return _to_response(container.competition.retry_failed_match(competition_id, match_id, session.nickname), container=container)


@router.post("/{competition_id}/matches/resolve", response_model=CompetitionResponse)
def resolve_match_tie(
    competition_id: str,
    request: ResolveMatchTieRequest,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    return _to_response(
        container.competition.resolve_match_tiebreak(
            competition_id=competition_id,
            data=ResolveTieInput(
                round_index=request.round_index,
                match_id=request.match_id,
                advanced_team_ids=request.advanced_team_ids,
            ),
        ),
        container=container,
    )


@router.post("/{competition_id}/moderation/not-ready", response_model=CompetitionResponse)
def set_entrant_not_ready(
    competition_id: str,
    request: SetEntrantReadyRequest,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    return _to_response(
        container.competition.set_not_ready(
            competition_id=competition_id,
            team_id=request.team_id,
            reason=request.reason,
        ),
        container=container,
    )


@router.post("/{competition_id}/moderation/ban", response_model=CompetitionResponse)
def set_entrant_ban(
    competition_id: str,
    request: BanEntrantRequest,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> CompetitionResponse:
    return _to_response(
        container.competition.set_ban(
            competition_id=competition_id,
            team_id=request.team_id,
            banned=request.banned,
            reason=request.reason,
        ),
        container=container,
    )


@router.get("/{competition_id}/runs", response_model=list[CompetitionRunItemResponse])
def list_competition_runs(
    competition_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> list[CompetitionRunItemResponse]:
    competition = container.competition.get_competition(competition_id)
    _ensure_can_view_competition(container=container, session=session, competition=competition)
    items = container.competition.list_competition_runs(competition_id=competition_id)
    for item in items:
        payload = item.get("result_payload")
        if isinstance(payload, dict):
            run = container.execution.get_run(str(item["run_id"]), include_result_payload=False)
            item["result_payload"] = visible_result_payload(container, session, run, payload)
    return [CompetitionRunItemResponse(**item) for item in items]


@router.get("/{competition_id}/bracket", response_model=list[CompetitionRoundResponse], name="get_competition_bracket")
@router.get("/{competition_id}/rounds", response_model=list[CompetitionRoundResponse])
def get_competition_rounds(
    competition_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> list[CompetitionRoundResponse]:
    competition = container.competition.get_competition(competition_id)
    _ensure_can_view_competition(container=container, session=session, competition=competition)
    times = _published_run_times([competition], container)
    return [_round_response(round_item, times) for round_item in competition.rounds]


@router.get("/{competition_id}/matches", response_model=list[CompetitionMatchResponse])
def get_competition_matches(
    competition_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> list[CompetitionMatchResponse]:
    rounds = get_competition_rounds(competition_id, session, container)
    return [match for round_item in rounds for match in round_item.matches]
