from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.auth import get_current_session, require_roles
from app.dependencies import ServiceContainer, get_container, get_games_root
from competition.application.service import CreateCompetitionInput
from competition.domain.lineups import LineupRules
from competition.domain.model import Competition, CompetitionCodePolicy, CompetitionFormat, CompetitionPresentationMode, CompetitionRoundStatus, CompetitionStatus, TieBreakPolicy
from game_catalog.infrastructure.manifest_loader import GameManifest, find_game_manifest_path, load_game_manifest
from identity.domain.model import AppSession, UserRole
from shared.api.sse import sse_envelope, sse_event, sse_payload_hash
from shared.config.settings import settings
from shared.kernel import ForbiddenError, InvariantViolationError, NotFoundError
from training_lobby.api.schemas import (
    CreateLobbyRequest,
    FairModeRequest,
    DuelRequest,
    DuelResponse,
    JoinLobbyRequest,
    LobbyCompetitionArchiveResponse,
    LobbyCompetitionResponse,
    LobbyCurrentRunResponse,
    LobbyParticipantStatsResponse,
    LobbyResponse,
    MatchmakingTickRequest,
    PatchLobbyRequest,
    PlayLobbyRequest,
    StartLobbyCompetitionRequest,
    SetReadyRequest,
    SetLobbyStatusRequest,
    SwitchGameVersionRequest,
)
from training_lobby.application.roster import RosterAction
from training_lobby.application.service import CreateLobbyInput, DuelBots, LobbyLiveView, LobbyMatchGroupView, LobbyNotFoundError, TrainingLobbyService
from training_lobby.domain.model import Lobby, LobbyAccess, LobbyKind, LobbyStatus

router = APIRouter(prefix="/lobbies", tags=["training_lobby"])
_TERMINAL_LOBBY_STATUSES = {LobbyStatus.CLOSED}
_LOBBY_LOCKING_COMPETITION_STATUSES = {
    CompetitionStatus.RUNNING,
    CompetitionStatus.PAUSED,
    CompetitionStatus.COMPLETED,
}
_DEMO_BOT_NAMES = (
    "Бот Евгений",
    "Бот Анна",
    "Бот Максим",
    "Бот София",
    "Бот Артем",
    "Бот Мария",
    "Бот Илья",
    "Бот Алиса",
    "Бот Кирилл",
    "Бот Полина",
    "Бот Даниил",
    "Бот Варвара",
    "Бот Никита",
    "Бот Ксения",
    "Бот Роман",
    "Бот Вера",
)


def _ensure_can_control_team(container: ServiceContainer, session: AppSession, team_id: str) -> None:
    if session.role in {UserRole.TEACHER, UserRole.ADMIN}:
        return
    team = container.team_workspace.get_team(team_id)
    if team.lobby_id or team.captain_user_id != session.nickname:
        raise ForbiddenError("Участник может управлять только своей командой")


def _to_response(live_view: LobbyLiveView, *, redact_private: bool = False) -> LobbyResponse:
    typed = live_view.lobby
    bot_team_ids = {item.team_id for item in live_view.participant_stats if item.captain_user_id.startswith("bot:")}
    return LobbyResponse(
        lobby_id=typed.lobby_id,
        team_play=typed.roster is not None,
        fair_mode=typed.fair_mode,
        tutor_mode=typed.tutor_mode,
        tutor_model=typed.tutor_model,
        guard_room_id=typed.guard_room_id,
        guard_room_name=typed.guard_room_name,
        game_id=typed.game_id,
        game_version_id=typed.game_version_id,
        title=typed.title,
        kind=typed.kind,
        access=typed.access,
        status=typed.status,
        max_teams=typed.max_teams,
        teams=[
            {
                "team_id": team_state.team_id,
                "training_only": team_state.training_only,
                "ready": team_state.ready,
                "blocker_reason": team_state.blocker_reason,
                "online": TrainingLobbyService.is_team_online(team_state),
                "last_seen_at": team_state.last_seen_at,
                "is_bot": team_state.team_id in bot_team_ids,
            }
            for team_state in ([] if redact_private else typed.teams.values())
        ],
        last_scheduled_run_ids=[] if redact_private else list(typed.last_scheduled_run_ids),
        my_team_id=live_view.my_team_id,
        my_status=live_view.my_status,
        current_run_id=None if redact_private else live_view.current_run_id,
        playing_team_ids=[] if redact_private else list(live_view.playing_team_ids),
        queued_team_ids=[] if redact_private else list(live_view.queued_team_ids),
        preparing_team_ids=[] if redact_private else list(live_view.preparing_team_ids),
        current_run_ids=[] if redact_private else list(live_view.current_run_ids),
        archived_run_ids=[] if redact_private else list(live_view.archived_run_ids),
        participant_stats=[
            LobbyParticipantStatsResponse(
                team_id=item.team_id,
                captain_user_id=item.captain_user_id,
                display_name=item.display_name,
                matches_total=item.matches_total,
                wins=item.wins,
                average_score=item.average_score,
                draws=item.draws,
                losses=item.losses,
                outcomes_unknown=item.outcomes_unknown,
            )
            for item in ([] if redact_private else live_view.participant_stats)
        ],
        cycle_phase=live_view.cycle_phase,
        cycle_phase_label=live_view.cycle_phase_label,
        cycle_message=live_view.cycle_message,
        cycle_started_at=live_view.cycle_started_at,
        replay_started_at=live_view.replay_started_at,
        replay_until=live_view.replay_until,
        result_until=live_view.result_until,
        cycle_frame_ms=live_view.cycle_frame_ms,
        cycle_replay_frame_index=live_view.cycle_replay_frame_index,
        cycle_replay_frame_count=live_view.cycle_replay_frame_count,
        cycle_winner_team_ids=[] if redact_private else list(live_view.cycle_winner_team_ids),
        current_match_groups=[] if redact_private else [_match_group_response(item) for item in live_view.current_match_groups],
        archived_match_groups=[] if redact_private else [_match_group_response(item) for item in live_view.archived_match_groups],
    )


def _match_group_response(item: LobbyMatchGroupView) -> dict[str, object]:
    return {
        "group_id": item.group_id,
        "kind": item.kind,
        "participant_names": item.participant_names,
        "batch_id": item.batch_id,
        "run_ids": list(item.run_ids),
        "team_ids": list(item.team_ids),
        "status": item.status,
        "started_at": item.started_at,
        "finished_at": item.finished_at,
        "replay_frame_count": item.replay_frame_count,
        "replay_frame_index": item.replay_frame_index,
        "winner_team_ids": list(item.winner_team_ids),
        "scores_by_team": dict(item.scores_by_team),
    }


def _to_summary_response(
    lobby: Lobby,
    *,
    container: ServiceContainer,
    session: AppSession,
    redact_private: bool = False,
) -> LobbyResponse:
    my_team_id = container.training_lobby.find_user_team_in_lobby(
        lobby_id=lobby.lobby_id,
        user_id=lobby.actor(session),
    )
    my_status = "joined" if session.subject in (lobby.roster or {}).get("members", {}) else "not_in_lobby"
    if my_team_id is not None:
        team_state = lobby.teams.get(my_team_id)
        my_status = "queued" if team_state is not None and team_state.ready else "preparing"

    return LobbyResponse(
        lobby_id=lobby.lobby_id,
        team_play=lobby.roster is not None,
        fair_mode=lobby.fair_mode,
        tutor_mode=lobby.tutor_mode,
        tutor_model=lobby.tutor_model,
        guard_room_id=lobby.guard_room_id,
        guard_room_name=lobby.guard_room_name,
        game_id=lobby.game_id,
        game_version_id=lobby.game_version_id,
        title=lobby.title,
        kind=lobby.kind,
        access=lobby.access,
        status=lobby.status,
        max_teams=lobby.max_teams,
        teams=[
            {
                "team_id": team_state.team_id,
                "training_only": team_state.training_only,
                "ready": team_state.ready,
                "blocker_reason": team_state.blocker_reason,
                "online": TrainingLobbyService.is_team_online(team_state),
                "last_seen_at": team_state.last_seen_at,
                "is_bot": container.training_lobby.is_demo_bot(team_state.team_id),
            }
            for team_state in ([] if redact_private else lobby.teams.values())
        ],
        last_scheduled_run_ids=[] if redact_private else list(lobby.last_scheduled_run_ids),
        my_team_id=my_team_id,
        my_status=my_status,
        current_run_id=None,
        playing_team_ids=[],
        queued_team_ids=[],
        preparing_team_ids=[],
        current_run_ids=[],
        archived_run_ids=[],
        participant_stats=[],
    )


def _is_lobby_competition(lobby_id: str, competition: Competition) -> bool:
    return competition.lobby_id == lobby_id


def _has_lobby_locking_competition(container: ServiceContainer, lobby_id: str) -> bool:
    return any(
        _is_lobby_competition(lobby_id=lobby_id, competition=item)
        and item.status in _LOBBY_LOCKING_COMPETITION_STATUSES
        for item in container.competition.list_competitions(lobby_id=lobby_id)
    )


def _reopen_lobby_after_finished_competition_if_needed(container: ServiceContainer, lobby_id: str) -> bool:
    lobby = container.training_lobby.get_lobby(lobby_id)
    if lobby.status is not LobbyStatus.PAUSED:
        return False
    competitions = [
        item
        for item in container.competition.list_competitions(lobby_id=lobby_id)
        if _is_lobby_competition(lobby_id=lobby_id, competition=item)
    ]
    if not competitions:
        return False
    if any(item.status in _LOBBY_LOCKING_COMPETITION_STATUSES for item in competitions):
        return False
    if not any(item.status is CompetitionStatus.FINISHED for item in competitions):
        return False
    try:
        container.training_lobby.set_status(lobby_id=lobby_id, status=LobbyStatus.OPEN)
        return True
    except InvariantViolationError:
        return False


def _kick_training_matchmaking_if_possible(container: ServiceContainer, lobby_id: str) -> None:
    lobby = container.training_lobby.get_lobby(lobby_id)
    if lobby.kind is not LobbyKind.TRAINING:
        return
    if lobby.status not in {LobbyStatus.OPEN, LobbyStatus.RUNNING}:
        return
    if _has_lobby_locking_competition(container=container, lobby_id=lobby_id):
        return
    try:
        container.training_lobby.run_matchmaking_cycle(lobby_id=lobby_id, requested_by="system")
    except InvariantViolationError:
        return


def _next_demo_bot_name(container: ServiceContainer, lobby: Lobby) -> str:
    existing_names: set[str] = set()
    for team_id in lobby.teams:
        try:
            team = container.team_workspace.get_team(team_id)
        except NotFoundError:
            continue
        if team.name:
            existing_names.add(team.name)

    for name in _DEMO_BOT_NAMES:
        if name not in existing_names:
            return name
    for round_index in range(2, 10_000):
        for name in _DEMO_BOT_NAMES:
            candidate = f"{name} {round_index}"
            if candidate not in existing_names:
                return candidate
    return f"Бот {uuid4().hex[:8]}"


def _demo_bot_code_by_slot(container: ServiceContainer, lobby: Lobby) -> dict[str, str]:
    return _duel_bots(container, lobby, "hard", practice=False).opponents


def _duel_bots(container: ServiceContainer, lobby: Lobby, difficulty: str, *, practice: bool) -> DuelBots:
    game = container.game_catalog.get_game(lobby.game_id)
    version = game.versions.get(lobby.game_version_id)
    if version is None:
        raise NotFoundError("Версия игры не найдена")
    try:
        manifest_path = find_game_manifest_path(games_root=get_games_root(), game_id=game.slug)
        manifest = load_game_manifest(manifest_path)
    except InvariantViolationError as exc:
        raise InvariantViolationError("Для игры не найден manifest с примерами") from exc

    root = Path(manifest_path).parent
    slots = version.required_slot_keys
    opponents = _bot_programs(manifest, root, slots, difficulty)
    allies = {}
    if practice:
        allies = opponents if difficulty == "hard" else _bot_programs(manifest, root, slots, "hard")
    return DuelBots(difficulty=difficulty, opponents=opponents, allies=allies)


def _bot_programs(manifest: GameManifest, package_root: Path, slot_keys: tuple[str, ...], difficulty: str) -> dict[str, str]:
    if difficulty != "hard":
        # One self-contained program chooses its strategy by the current role.
        filename = {"easy": "easy.py", "medium": "medium.py"}[difficulty]
        path = package_root / "bots" / filename
        if not path.is_file():
            raise InvariantViolationError("Для этой игры нет ботов выбранной сложности")
        return dict.fromkeys(slot_keys, path.read_text(encoding="utf-8"))
    codes: dict[str, str] = {}
    for slot_key in slot_keys:
        demo_strategy = next((item for item in manifest.demo_strategies if item.slot_key == slot_key), None)
        if demo_strategy is not None:
            demo_path = package_root / demo_strategy.path
            if demo_path.is_file():
                codes[slot_key] = demo_path.read_text(encoding="utf-8")
                continue
        template_path = package_root / "templates" / f"{slot_key}.py"
        if template_path.is_file():
            codes[slot_key] = template_path.read_text(encoding="utf-8")
            continue
        raise InvariantViolationError(f"Для роли {slot_key} нет примера или шаблона")
    return codes


def _cleanup_training_match_archive_if_possible(container: ServiceContainer, lobby_id: str) -> None:
    try:
        container.training_lobby.cleanup_training_match_archive(lobby_id=lobby_id)
    except InvariantViolationError:
        return


def _kick_training_matchmaking_from_live_view_if_needed(
    *,
    container: ServiceContainer,
    live_view: LobbyLiveView,
    viewer_user_id: str,
    requested_by: str,
) -> LobbyLiveView:
    if settings.training_lobby_auto_matchmaking_enabled:
        return live_view
    lobby = live_view.lobby
    if lobby.kind is not LobbyKind.TRAINING:
        return live_view
    if lobby.status not in {LobbyStatus.OPEN, LobbyStatus.RUNNING}:
        return live_view
    if live_view.current_run_ids or live_view.cycle_phase in {"simulation", "replay", "result"}:
        return live_view
    if not live_view.queued_team_ids:
        return live_view
    if _has_lobby_locking_competition(container=container, lobby_id=lobby.lobby_id):
        return live_view
    try:
        lobby = container.training_lobby.run_matchmaking_cycle(
            lobby_id=lobby.lobby_id,
            requested_by=requested_by,
            wait=False,
        )
    except InvariantViolationError:
        return live_view
    return container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=viewer_user_id)


def _has_lobby_detail_access(
    *,
    container: ServiceContainer,
    session: AppSession,
    lobby_id: str,
    lobby: Lobby | None = None,
) -> bool:
    if session.role in {UserRole.TEACHER, UserRole.ADMIN}:
        return True
    lobby = lobby or container.training_lobby.get_lobby(lobby_id)
    if lobby.fair_mode and lobby.status not in {LobbyStatus.STOPPED, LobbyStatus.CLOSED}:
        from training_lobby.application.guard import team_has_network
        binding = lobby.guard_bindings.get(lobby.actor(session), {})
        if binding.get("app_session_id") != session.session_id or not team_has_network(lobby, lobby.actor(session)):
            return False
    if lobby.roster is not None:
        return lobby.access is LobbyAccess.PUBLIC or session.subject in lobby.roster["members"]
    if lobby.access is not LobbyAccess.CODE:
        return True
    return (
        container.training_lobby.find_user_team_in_lobby(
            lobby_id=lobby_id,
            user_id=session.nickname,
        )
        is not None
    )


def _ensure_lobby_detail_access(
    *,
    container: ServiceContainer,
    session: AppSession,
    lobby_id: str,
) -> None:
    if not _has_lobby_detail_access(container=container, session=session, lobby_id=lobby_id):
        raise ForbiddenError("Для просмотра лобби нужен код входа или участие в лобби")


def _lobby_summaries(
    container: ServiceContainer, session: AppSession, game_id: str | None = None,
) -> list[LobbyResponse]:
    lobbies = container.training_lobby.list_lobbies()
    if game_id is not None and game_id.strip():
        lobbies = [item for item in lobbies if item.game_id == game_id.strip()]
    response: list[LobbyResponse] = []
    for item in lobbies:
        try:
            visible = _has_lobby_detail_access(container=container, session=session, lobby_id=item.lobby_id)
            response.append(_to_summary_response(item, container=container, session=session, redact_private=not visible))
        except LobbyNotFoundError:
            # A different user deleted this lobby after the list was read.
            continue
    return response


@router.get("", response_model=list[LobbyResponse])
def list_lobbies(
    game_id: str | None = None,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> list[LobbyResponse]:
    return _lobby_summaries(container, session, game_id)


@router.get("/stream")
def stream_lobbies(
    request: Request,
    poll_interval_ms: int = 1000,
    max_events: int = 0,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> StreamingResponse:
    interval = max(50, min(poll_interval_ms, 10_000)) / 1000
    max_events_bounded = max(0, min(max_events, 10_000))

    async def _events():
        emitted = 0
        last_signature = ""

        def _build_payload() -> list[dict[str, object]]:
            return [item.model_dump(mode="json") for item in _lobby_summaries(container, session)]

        while True:
            if await request.is_disconnected():
                break
            lobbies_payload = await run_in_threadpool(_build_payload)
            signature = sse_payload_hash(lobbies_payload)
            if signature != last_signature:
                last_signature = signature
                yield sse_event(
                    "agp.update",
                    sse_envelope(
                        channel="lobbies",
                        entity_id="collection",
                        kind="snapshot",
                        payload={"items": lobbies_payload},
                    ),
                )
                emitted += 1
                if max_events_bounded > 0 and emitted >= max_events_bounded:
                    break
            else:
                yield sse_event(
                    "agp.keepalive",
                    sse_envelope(channel="lobbies", entity_id="collection", kind="keepalive"),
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


@router.post("", response_model=LobbyResponse)
def create_lobby(
    request: CreateLobbyRequest,
    session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    if request.fair_mode:
        rooms = container.guard.rooms(session).get("items", [])
        if not any(item.get("id") == request.guard_room_id for item in rooms):
            raise ForbiddenError("Выберите доступный вам кабинет Guard")
    lobby = container.training_lobby.create_lobby(
        CreateLobbyInput(
            game_id=request.game_id,
            title=request.title,
            kind=LobbyKind(request.kind),
            access=request.access,
            access_code=request.access_code,
            max_teams=request.max_teams,
        )
    )
    if request.fair_mode:
        try:
            container.guard.configure(lobby.lobby_id, session, True, request.guard_room_id)
        except Exception:
            container.training_lobby.delete_lobby(lobby.lobby_id)
            raise
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))


@router.post("/matchmaking/tick", response_model=list[LobbyResponse])
def run_due_matchmaking_ticks(
    session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> list[LobbyResponse]:
    lobbies = container.training_lobby.run_due_matchmaking_cycles(requested_by="system")
    return [
        _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))
        for lobby in lobbies
    ]


@router.get("/guard/rooms")
def guard_rooms(session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
                container: ServiceContainer = Depends(get_container)) -> dict:
    return container.guard.rooms(session)


@router.put("/{lobby_id}/guard/settings", response_model=LobbyResponse)
def configure_guard(lobby_id: str, request: FairModeRequest,
                    session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
                    container: ServiceContainer = Depends(get_container)) -> LobbyResponse:
    container.guard.configure(lobby_id, session, request.fair_mode, request.guard_room_id)
    return _to_response(container.training_lobby.get_live_view(lobby_id, session.nickname))


@router.get("/{lobby_id}/guard/presence")
def guard_presence(lobby_id: str,
                   session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
                   container: ServiceContainer = Depends(get_container)) -> dict:
    return container.guard.presence(lobby_id)


@router.post("/{lobby_id}/guard/events/{event_id}/acknowledge", status_code=204)
def acknowledge_guard_event(lobby_id: str, event_id: str,
                            session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
                            container: ServiceContainer = Depends(get_container)) -> Response:
    container.guard.acknowledge(lobby_id, event_id)
    return Response(status_code=204)


@router.get("/{lobby_id}", response_model=LobbyResponse)
def get_lobby(
    lobby_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
    _reopen_lobby_after_finished_competition_if_needed(container=container, lobby_id=lobby_id)
    _cleanup_training_match_archive_if_possible(container=container, lobby_id=lobby_id)
    actor = container.training_lobby.get_lobby(lobby_id).actor(session)
    container.training_lobby.mark_viewer_online(lobby_id=lobby_id, user_id=actor)
    live_view = container.training_lobby.get_live_view(lobby_id=lobby_id, user_id=actor)
    live_view = _kick_training_matchmaking_from_live_view_if_needed(
        container=container,
        live_view=live_view,
        viewer_user_id=actor,
        requested_by="system",
    )
    return _to_response(live_view)


@router.patch("/{lobby_id}", response_model=LobbyResponse)
def patch_lobby(
    lobby_id: str,
    request: PatchLobbyRequest,
    session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    lobby = container.training_lobby.update_lobby_settings(
        lobby_id=lobby_id,
        tutor_mode=request.tutor_mode,
        tutor_model=request.tutor_model,
        title=request.title,
        access=request.access,
        access_code=request.access_code,
        max_teams=request.max_teams,
    )
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))


@router.delete("/{lobby_id}", status_code=204)
def delete_lobby(
    lobby_id: str,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> Response:
    if _has_lobby_locking_competition(container=container, lobby_id=lobby_id):
        raise InvariantViolationError("Нельзя удалить лобби, пока идет или ожидает завершения соревнование")
    container.training_lobby.delete_lobby(lobby_id=lobby_id)
    return Response(status_code=204)


@router.get("/{lobby_id}/stream")
def stream_lobby(
    request: Request,
    lobby_id: str,
    poll_interval_ms: int = 1000,
    max_events: int = 0,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> StreamingResponse:
    _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
    actor = container.training_lobby.get_lobby(lobby_id).actor(session)
    container.training_lobby.mark_viewer_online(lobby_id=lobby_id, user_id=actor)
    interval = max(50, min(poll_interval_ms, 10_000)) / 1000
    max_events_bounded = max(0, min(max_events, 10_000))

    async def _events():
        emitted = 0
        last_signature = ""
        _matchmaking_kicked = False

        def _build_payload() -> dict[str, object]:
            nonlocal _matchmaking_kicked
            _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
            container.training_lobby.mark_viewer_online(lobby_id=lobby_id, user_id=actor)
            live_view = container.training_lobby.get_live_view(lobby_id=lobby_id, user_id=actor)
            # Only attempt matchmaking once per state change, not every tick
            if not _matchmaking_kicked:
                live_view = _kick_training_matchmaking_from_live_view_if_needed(
                    container=container,
                    live_view=live_view,
                    viewer_user_id=actor,
                    requested_by="system",
                )
                _matchmaking_kicked = True
            return _to_response(live_view).model_dump(mode="json")

        while True:
            if await request.is_disconnected():
                break
            try:
                lobby_payload = await run_in_threadpool(_build_payload)
            except LobbyNotFoundError:
                yield sse_event("agp.terminal", sse_envelope(
                    channel="lobby", entity_id=lobby_id, kind="terminal", status="deleted",
                ))
                break
            except ForbiddenError:
                yield sse_event("agp.terminal", sse_envelope(channel="lobby", entity_id=lobby_id,
                                                          kind="terminal", status="guard_required"))
                break
            signature = sse_payload_hash(lobby_payload)
            if signature != last_signature:
                last_signature = signature
                _matchmaking_kicked = False  # state changed, allow matchmaking on next tick
                status = str(lobby_payload.get("status", ""))
                yield sse_event(
                    "agp.update",
                    sse_envelope(
                        channel="lobby",
                        entity_id=lobby_id,
                        kind="snapshot",
                        payload=lobby_payload,
                        status=status,
                    ),
                )
                emitted += 1
                if max_events_bounded > 0 and emitted >= max_events_bounded:
                    break
                if status in {item.value for item in _TERMINAL_LOBBY_STATUSES}:
                    yield sse_event(
                        "agp.terminal",
                        sse_envelope(
                            channel="lobby",
                            entity_id=lobby_id,
                            kind="terminal",
                            payload={"lobby_id": lobby_id},
                            status=status,
                        ),
                    )
                    break
            else:
                yield sse_event(
                    "agp.keepalive",
                    sse_envelope(channel="lobby", entity_id=lobby_id, kind="keepalive"),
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


@router.post("/{lobby_id}/join", response_model=LobbyResponse)
def join_lobby_as_user(
    lobby_id: str,
    request: JoinLobbyRequest,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    if container.training_lobby.get_lobby(lobby_id).roster is not None:
        with container.training_lobby.mutation(lobby_id):
            roster = container.training_lobby.roster(lobby_id, session)
            roster.join(session, request.access_code)
        return _to_response(container.training_lobby.get_live_view(lobby_id, session.subject))
    lobby, _team_id = container.training_lobby.ensure_user_joined(
        lobby_id=lobby_id,
        user_id=session.nickname,
        access_code=request.access_code,
        bypass_access_code=session.role in {UserRole.TEACHER, UserRole.ADMIN},
    )
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))


@router.post("/{lobby_id}/play", response_model=LobbyResponse)
def play_lobby_as_user(
    lobby_id: str,
    request: PlayLobbyRequest,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    lobby, team_id = container.training_lobby.ensure_user_joined(
        lobby_id=lobby_id,
        user_id=session.nickname,
        access_code=request.access_code,
    )
    lobby = container.training_lobby.set_ready(lobby_id=lobby_id, team_id=team_id, ready=True)
    container.training_lobby.mark_viewer_online(lobby_id=lobby_id, user_id=session.nickname)
    if lobby.kind.value == "training" and lobby.status in {LobbyStatus.OPEN, LobbyStatus.RUNNING}:
        try:
            lobby = container.training_lobby.run_matchmaking_cycle(
                lobby_id=lobby_id,
                requested_by=session.nickname,
            )
        except InvariantViolationError:
            pass
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))


@router.post("/{lobby_id}/duels", response_model=DuelResponse)
def create_duel(lobby_id: str, request: DuelRequest, session: AppSession = Depends(get_current_session), container: ServiceContainer = Depends(get_container)) -> DuelResponse:
    with container.training_lobby.mutation(lobby_id):
        if _has_lobby_locking_competition(container, lobby_id):
            raise InvariantViolationError("Дуэль недоступна до завершения соревнования")
        lobby = container.training_lobby.get_lobby(lobby_id)
        if (request.opponent_team_id is None) == (request.bot_difficulty is None):
            raise InvariantViolationError("Выберите либо команду соперника, либо сложность ботов")
        if lobby.roster is not None:
            own = lobby.member_team(session.subject)
            if not own:
                raise ForbiddenError("Для дуэли вступите в команду")
            if request.opponent_team_id is not None and not request.practice:
                if container.team_workspace.get_team(own).captain_user_id != session.subject:
                    raise ForbiddenError("Другую команду может вызвать только капитан")
        bots = None
        if request.bot_difficulty:
            if lobby.roster is None:
                raise InvariantViolationError("Выбор сложности доступен в командных играх")
            bots = _duel_bots(container, lobby, request.bot_difficulty, practice=request.practice)
        runs = container.training_lobby.create_duel(
            lobby_id, lobby.actor(session), request.opponent_team_id, practice=request.practice,
            practice_character=request.practice_character, practice_slot=request.practice_slot, bots=bots,
        )
    return DuelResponse(run_id=runs[0], run_ids=runs)


@router.post("/{lobby_id}/stop", response_model=LobbyResponse)
def stop_lobby_as_user(
    lobby_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    lobby = container.training_lobby.stop_for_user(lobby_id=lobby_id, user_id=session.nickname)
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))


@router.get("/{lobby_id}/current-run", response_model=LobbyCurrentRunResponse)
def get_lobby_current_run(
    lobby_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> LobbyCurrentRunResponse:
    _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
    live_view = container.training_lobby.get_live_view(lobby_id=lobby_id, user_id=container.training_lobby.get_lobby(lobby_id).actor(session))
    return LobbyCurrentRunResponse(
        lobby_id=lobby_id,
        team_id=live_view.my_team_id,
        run_id=live_view.current_run_id,
        status=live_view.my_status,
    )


def _competition_response(competition: Competition) -> LobbyCompetitionResponse:
    return LobbyCompetitionResponse(
        competition_id=competition.competition_id,
        created_at=competition.created_at,
        participant_count=len(competition.entrants),
        rounds_played=sum(item.status is CompetitionRoundStatus.FINISHED for item in competition.rounds),
        title=competition.title,
        status=competition.status.value,
        winner_team_ids=list(competition.winner_team_ids),
    )


def _competition_teams_with_code(container: ServiceContainer, lobby: Lobby) -> set[str]:
    version = container.game_catalog.get_version(lobby.game_id, lobby.game_version_id)
    return {
        team_id
        for team_id, team in container.team_workspace.lobby_teams(lobby).items()
        if not lobby.teams[team_id].training_only
        and team.compatibility(version.required_slot_keys).compatible
    }


@router.get("/{lobby_id}/competitions/eligible-teams")
def list_eligible_competition_teams(
    lobby_id: str,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> list[str]:
    lobby = container.training_lobby.get_lobby(lobby_id)
    return sorted(_competition_teams_with_code(container, lobby))


@router.post("/{lobby_id}/competitions/start", response_model=LobbyCompetitionResponse)
def start_lobby_competition(
    lobby_id: str,
    request: StartLobbyCompetitionRequest,
    session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> LobbyCompetitionResponse:
    with container.training_lobby.mutation(lobby_id):
        return _start_locked(lobby_id, request, session, container)


def _start_locked(lobby_id, request, session, container):
    if request.format == "balanced_series" and (
        request.tie_break_policy != "shared_advancement" or request.code_policy != "locked_on_start"
    ):
        raise InvariantViolationError("Серия требует фиксации кода и разделения мест")
    container.training_lobby.mark_viewer_online(lobby_id, session.nickname)
    lobby = container.training_lobby.get_lobby(lobby_id=lobby_id)
    if lobby.kind.value != "training":
        raise InvariantViolationError("Соревнование можно запускать только в training-лобби")
    active_competition = next(
        (
            item
            for item in container.competition.list_competitions(lobby_id=lobby_id)
            if _is_lobby_competition(lobby_id=lobby_id, competition=item)
            and item.status is not CompetitionStatus.FINISHED
        ),
        None,
    )
    if active_competition is not None:
        raise InvariantViolationError("В лобби уже есть активное соревнование")
    available = {tid for tid, state in lobby.teams.items() if not state.training_only}
    if request.participant_selection == "selected":
        selected = set(request.team_ids)
        if not selected or not selected.issubset(available):
            raise InvariantViolationError("Выберите команды этого лобби, допущенные к зачёту")
    elif request.participant_selection == "queue":
        selected = {tid for tid in available if lobby.teams[tid].ready}
    else:
        selected = available
    ready_team_ids = sorted(selected & _competition_teams_with_code(container, lobby))
    if request.participant_selection != "queue" and set(ready_team_ids) != selected:
        raise InvariantViolationError("У выбранных участников должен быть заполнен код")
    if not all(container.training_lobby.team_has_network(lobby, team_id) for team_id in ready_team_ids):
        raise InvariantViolationError("Все выбранные участники должны подтвердить учебную сеть")
    game = container.game_catalog.get_game(lobby.game_id)
    minimum, maximum = game.match_player_bounds
    if not minimum <= request.match_size <= maximum or request.advancement_top_k > request.match_size:
        raise InvariantViolationError("Проверьте размер матча и число проходящих участников")
    if len(ready_team_ids) < minimum:
        raise InvariantViolationError("Недостаточно участников с заполненным кодом для матча")

    if request.closed_lineups:
        LineupRules.from_version(
            container.game_catalog.get_version(lobby.game_id, lobby.game_version_id),
            hosted_series=request.presentation_mode == "hosted" and request.format == "balanced_series",
        )
    lobby = container.training_lobby.stop_current_training_games_for_competition(lobby_id=lobby_id)
    competition = container.competition.create_competition(
        CreateCompetitionInput(
            game_id=lobby.game_id,
            lobby_id=lobby_id,
            title=request.title,
            version_id=lobby.game_version_id,
            format=CompetitionFormat(request.format),
            tie_break_policy=TieBreakPolicy(request.tie_break_policy),
            code_policy=CompetitionCodePolicy(request.code_policy),
            advancement_top_k=request.advancement_top_k,
            match_size=request.match_size,
            presentation_mode=CompetitionPresentationMode(request.presentation_mode),
            closed_lineups=request.closed_lineups,
        )
    )
    for team_id in ready_team_ids:
        members = (lobby.roster or {}).get("members", {}).values()
        container.competition.register_team(
            competition_id=competition.competition_id, team_id=team_id,
            member_names=tuple(member["name"] for member in members if member.get("team_id") == team_id),
            crest=lobby.teams[team_id].crest,
        )
    competition = container.competition.start_competition(
        competition_id=competition.competition_id,
        requested_by=session.nickname,
    )
    try:
        container.training_lobby.set_status(lobby_id=lobby_id, status=LobbyStatus.PAUSED)
    except InvariantViolationError:
        pass
    return _competition_response(competition)


@router.post("/{lobby_id}/presence", status_code=204)
def heartbeat_lobby(
    lobby_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> Response:
    _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
    container.training_lobby.mark_viewer_online(lobby_id=lobby_id, user_id=container.training_lobby.get_lobby(lobby_id).actor(session))
    return Response(status_code=204)


@router.post("/{lobby_id}/competitions/{competition_id}/finish", response_model=LobbyCompetitionResponse)
def finish_lobby_competition(
    lobby_id: str,
    competition_id: str,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> LobbyCompetitionResponse:
    competition = container.competition.get_competition(competition_id=competition_id)
    if not _is_lobby_competition(lobby_id=lobby_id, competition=competition):
        raise InvariantViolationError("Соревнование не принадлежит этому лобби")
    competition = container.competition.finish_competition(competition_id=competition_id)
    try:
        container.training_lobby.set_status(lobby_id=lobby_id, status=LobbyStatus.OPEN)
    except InvariantViolationError:
        pass
    return _competition_response(competition)


@router.get("/{lobby_id}/competitions/archive", response_model=LobbyCompetitionArchiveResponse)
def list_lobby_competition_archive(
    lobby_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> LobbyCompetitionArchiveResponse:
    _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
    competitions = [
        item
        for item in container.competition.list_competitions(lobby_id=lobby_id)
        if _is_lobby_competition(lobby_id=lobby_id, competition=item)
        and item.status is CompetitionStatus.FINISHED
    ]
    competitions.sort(key=lambda item: item.updated_at, reverse=True)
    return LobbyCompetitionArchiveResponse(
        lobby_id=lobby_id,
        items=[_competition_response(item) for item in competitions],
    )


@router.post("/{lobby_id}/teams/{team_id}/join", response_model=LobbyResponse)
def join_lobby(
    lobby_id: str,
    team_id: str,
    request: JoinLobbyRequest,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    _ensure_can_control_team(container=container, session=session, team_id=team_id)
    lobby = container.training_lobby.join_team(
        lobby_id=lobby_id,
        team_id=team_id,
        access_code=request.access_code,
    )
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))


@router.post("/{lobby_id}/teams/{team_id}/leave", response_model=LobbyResponse)
def leave_lobby(
    lobby_id: str,
    team_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    _ensure_can_control_team(container=container, session=session, team_id=team_id)
    if _has_lobby_locking_competition(container=container, lobby_id=lobby_id):
        raise InvariantViolationError("Во время соревнования выход из лобби запрещен")
    lobby = container.training_lobby.leave_team(lobby_id=lobby_id, team_id=team_id)
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))


@router.post("/{lobby_id}/admin-bots", response_model=LobbyResponse)
def add_admin_demo_bot(
    lobby_id: str,
    session: AppSession = Depends(require_roles(UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    lobby = container.training_lobby.get_lobby(lobby_id=lobby_id)
    if _has_lobby_locking_competition(container=container, lobby_id=lobby_id):
        raise InvariantViolationError("Во время соревнования нельзя добавлять ботов")
    if lobby.status not in {LobbyStatus.DRAFT, LobbyStatus.OPEN, LobbyStatus.RUNNING}:
        raise InvariantViolationError("В текущем статусе нельзя добавлять ботов")
    if lobby.occupied_places >= lobby.max_teams:
        raise InvariantViolationError("Лобби заполнено")

    if lobby.roster is not None:
        update_roster(lobby_id, RosterAction(action="demo"), session, container)
        return _to_response(container.training_lobby.get_live_view(lobby_id, session.subject))
    slot_codes = _demo_bot_code_by_slot(container=container, lobby=lobby)
    bot_name = _next_demo_bot_name(container=container, lobby=lobby)
    captain_user_id = f"bot:{lobby.lobby_id}:{uuid4().hex}"
    team = container.team_workspace.create_team(
        game_id=lobby.game_id,
        name=bot_name,
        captain_user_id=captain_user_id,
    )
    for slot_key, code in slot_codes.items():
        container.team_workspace.update_slot_code(
            team_id=team.team_id,
            actor_user_id=captain_user_id,
            slot_key=slot_key,
            code=code,
        )
    lobby = container.training_lobby.join_team(
        lobby_id=lobby.lobby_id,
        team_id=team.team_id,
        access_code=None,
        bypass_access_code=True,
    )
    lobby = container.training_lobby.set_ready(lobby_id=lobby.lobby_id, team_id=team.team_id, ready=True)
    if lobby.kind is LobbyKind.TRAINING and lobby.status in {LobbyStatus.OPEN, LobbyStatus.RUNNING}:
        _kick_training_matchmaking_if_possible(container=container, lobby_id=lobby.lobby_id)
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))


@router.post("/{lobby_id}/teams/{team_id}/ready", response_model=LobbyResponse)
def set_ready(
    lobby_id: str,
    team_id: str,
    request: SetReadyRequest,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    _ensure_can_control_team(container=container, session=session, team_id=team_id)
    lobby = container.training_lobby.set_ready(
        lobby_id=lobby_id,
        team_id=team_id,
        ready=request.ready,
    )
    if request.ready and lobby.kind.value == "training" and lobby.status in {LobbyStatus.OPEN, LobbyStatus.RUNNING}:
        try:
            lobby = container.training_lobby.run_matchmaking_cycle(
                lobby_id=lobby_id,
                requested_by=session.nickname,
            )
        except InvariantViolationError:
            pass
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))


@router.post("/{lobby_id}/status", response_model=LobbyResponse)
def set_lobby_status(
    lobby_id: str,
    request: SetLobbyStatusRequest,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    if request.status in {LobbyStatus.OPEN, LobbyStatus.RUNNING} and _has_lobby_locking_competition(container, lobby_id):
        raise InvariantViolationError("Тренировка недоступна до завершения соревнования")
    lobby = container.training_lobby.set_status(lobby_id=lobby_id, status=request.status)
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=_session.nickname))


@router.post("/{lobby_id}/switch-version", response_model=LobbyResponse)
def switch_game_version(
    lobby_id: str,
    request: SwitchGameVersionRequest,
    session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    lobby = container.training_lobby.switch_game_version(lobby_id=lobby_id, version_id=request.version_id)
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))


@router.post("/{lobby_id}/matchmaking/tick", response_model=LobbyResponse)
def run_matchmaking_tick(
    lobby_id: str,
    request: MatchmakingTickRequest,
    session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> LobbyResponse:
    lobby = container.training_lobby.run_matchmaking_cycle(
        lobby_id=lobby_id,
        requested_by=request.requested_by,
    )
    return _to_response(container.training_lobby.get_live_view(lobby_id=lobby.lobby_id, user_id=session.nickname))


@router.get("/{lobby_id}/roster")
def get_roster(lobby_id: str, session: AppSession = Depends(get_current_session),
               container: ServiceContainer = Depends(get_container)):
    service = container.training_lobby
    _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
    service.mark_viewer_online(lobby_id, session.subject)
    roster = service.roster(lobby_id, session)
    return roster.view(_has_lobby_locking_competition(container, lobby_id)
                       or roster.lobby.status not in (LobbyStatus.DRAFT, LobbyStatus.OPEN, LobbyStatus.RUNNING))


@router.get("/{lobby_id}/roster/teams/{team_id}/published/{slot}/{character}")
def get_my_publication(
    lobby_id: str,
    team_id: str,
    slot: str,
    character: str,
    response: Response,
    publication_id: int | None = None,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
):
    _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
    response.headers["Cache-Control"] = "private, no-store"
    return container.training_lobby.roster(lobby_id, session).read_publication(team_id, slot, character, publication_id)


@router.get("/{lobby_id}/roster/teams/{team_id}/code/{slot}")
def get_team_character_code(
    lobby_id: str,
    team_id: str,
    slot: str,
    response: Response,
    session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
):
    _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
    response.headers["Cache-Control"] = "private, no-store"
    return container.training_lobby.roster(lobby_id, session).read_slot(team_id, slot)


@router.post("/{lobby_id}/roster")
def update_roster(lobby_id: str, request: RosterAction,
                  session: AppSession = Depends(get_current_session),
                  container: ServiceContainer = Depends(get_container)):
    service = container.training_lobby
    if request.action in ("draft", "publish", "restore"):
        return service.code_edits.submit(
            service, lobby_id, session, request,
            lambda actor, lobby: _has_lobby_detail_access(
                container=container, session=actor, lobby_id=lobby_id, lobby=lobby
            ),
            lambda: _has_lobby_locking_competition(container, lobby_id),
        )
    with service.mutation(lobby_id):
        _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
        roster = service.roster(lobby_id, session)
        if (_has_lobby_locking_competition(container, lobby_id)
                or roster.lobby.status not in (LobbyStatus.DRAFT, LobbyStatus.OPEN, LobbyStatus.RUNNING)):
            raise InvariantViolationError("Состав и программы зафиксированы")
        roster.apply(request, lambda: (_next_demo_bot_name(container, roster.lobby),
                                      _demo_bot_code_by_slot(container, roster.lobby)))
        result = roster.view(False)
    if request.action == "queue":
        _kick_training_matchmaking_if_possible(container, lobby_id)
    return result
