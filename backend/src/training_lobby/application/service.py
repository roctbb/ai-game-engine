from __future__ import annotations

from typing import Callable, Iterator, Protocol, TypeVar
from contextlib import contextmanager
from functools import wraps
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from threading import Lock, RLock, local
import time
from random import SystemRandom

from execution.application.service import CreateRunInput, ExecutionService
from execution.domain.model import Run, RunKind, RunStatus, WorkerStatus
from execution.domain.result_payload import longest_replay, replay_timing
from game_catalog.application.service import GameCatalogService
from team_workspace.application.service import TeamWorkspaceService
from training_lobby.application.publication import CodeEdits
from training_lobby.application.repositories import DuelQueue, LobbyRepository
from training_lobby.domain.model import Lobby, LobbyAccess, LobbyKind, LobbyStatus, LobbyTeamState
from shared.config.settings import settings
from shared.kernel import ConflictError, ExternalServiceError, InvariantViolationError, NotFoundError, new_id, utc_now
from shared.kernel.replay import MILLISECOND


class LobbyNotFoundError(NotFoundError):
    """Distinguish a missing lobby from a missing game or participant."""


@dataclass(frozen=True, slots=True)
class DuelBots:
    difficulty: str
    opponents: dict[str, str]
    allies: dict[str, str]

    @property
    def name(self) -> str:
        return {"easy": "Простые боты", "medium": "Средние боты", "hard": "Сложные боты"}[self.difficulty]


@dataclass(slots=True)
class CreateLobbyInput:
    game_id: str
    title: str
    kind: LobbyKind
    access: LobbyAccess
    access_code: str | None
    max_teams: int


_ACTIVE_RUN_STATUSES = {RunStatus.CREATED, RunStatus.QUEUED, RunStatus.RUNNING}
_TERMINAL_RUN_STATUSES = {RunStatus.FINISHED, RunStatus.FAILED, RunStatus.TIMEOUT, RunStatus.CANCELED}
_REPLAYABLE_RUN_STATUSES = {RunStatus.FINISHED}
_LOBBY_RESULT_SECONDS = 5
_LOBBY_ONLINE_VIEWER_TTL_SECONDS = 20
_LOBBY_LIVE_CACHE_TTL_SECONDS = 0.75
_TRAINING_LOBBY_ARCHIVED_MATCH_LIMIT = 30
_TRAINING_LOBBY_STALE_ACTIVE_RUN_TIMEOUT = timedelta(seconds=90)
_TRAINING_LOBBY_STALE_WORKER_HEARTBEAT_TIMEOUT = timedelta(seconds=30)


class _DistributedLock(Protocol):
    def acquire(self, blocking: bool = True) -> bool:
        ...

    def release(self) -> None:
        ...


_LOCK_POLL_SECONDS = 0.01


class _DistributedLockClient(Protocol):
    def lock(
        self,
        name: str,
        timeout: float | None = None,
        blocking_timeout: float | None = None,
        sleep: float = 0.1,
    ) -> _DistributedLock:
        ...


class LobbyViewerPresence(Protocol):
    def touch(self, lobby_id: str, ttl_seconds: int) -> None: ...

    def is_online(self, lobby_id: str) -> bool: ...


_MutationResult = TypeVar('_MutationResult')


def _serialize_lobby_mutation(method: Callable[..., _MutationResult]) -> Callable[..., _MutationResult]:
    @wraps(method)
    def protected(self: TrainingLobbyService, lobby_id: str, *args: object, **kwargs: object) -> _MutationResult:
        with self.mutation(lobby_id):
            return method(self, lobby_id, *args, **kwargs)
    return protected


def _can_change_participation(lobby: Lobby) -> bool:
    if lobby.status in {LobbyStatus.OPEN, LobbyStatus.DRAFT}:
        return True
    return lobby.kind is LobbyKind.TRAINING and lobby.status is LobbyStatus.RUNNING


def _partition_match_groups(
    *,
    ready_team_ids: list[str],
    min_players: int,
    max_players: int,
    recent_pair_counts: dict[tuple[str, str], int] | None = None,
) -> list[list[str]]:
    team_count = len(ready_team_ids)
    if team_count < min_players:
        return []

    for scheduled_count in range(team_count, min_players - 1, -1):
        min_group_count = (scheduled_count + max_players - 1) // max_players
        max_group_count = scheduled_count // min_players
        for group_count in range(min_group_count, max_group_count + 1):
            if group_count * min_players <= scheduled_count <= group_count * max_players:
                sizes = _distribute_match_sizes(
                    total=scheduled_count,
                    group_count=group_count,
                    min_players=min_players,
                    max_players=max_players,
                )
                if recent_pair_counts:
                    return _mix_match_groups_by_recent_opponents(
                        ready_team_ids=ready_team_ids,
                        sizes=sizes,
                        recent_pair_counts=recent_pair_counts,
                    )

                groups: list[list[str]] = []
                cursor = 0
                for size in sizes:
                    groups.append(ready_team_ids[cursor : cursor + size])
                    cursor += size
                return groups
    return []


def _mix_match_groups_by_recent_opponents(
    *,
    ready_team_ids: list[str],
    sizes: list[int],
    recent_pair_counts: dict[tuple[str, str], int],
) -> list[list[str]]:
    scheduled_count = sum(sizes)
    original_index = {team_id: index for index, team_id in enumerate(ready_team_ids)}
    remaining = list(ready_team_ids)
    groups: list[list[str]] = []

    def pair_count(left: str, right: str) -> int:
        return recent_pair_counts.get(_team_pair_key(left, right), 0)

    def total_recent_pairs(team_id: str) -> int:
        return sum(pair_count(team_id, other_id) for other_id in ready_team_ids if other_id != team_id)

    if len(remaining) > scheduled_count:
        remaining.sort(key=lambda team_id: (total_recent_pairs(team_id), original_index[team_id]))
        remaining = remaining[:scheduled_count]

    for size in sizes:
        group: list[str] = []
        while remaining and len(group) < size:
            if not group:
                chosen = min(remaining, key=lambda team_id: (total_recent_pairs(team_id), original_index[team_id]))
            else:
                chosen = min(
                    remaining,
                    key=lambda team_id: (
                        sum(pair_count(team_id, grouped_id) for grouped_id in group),
                        total_recent_pairs(team_id),
                        original_index[team_id],
                    ),
                )
            remaining.remove(chosen)
            group.append(chosen)
        if group:
            groups.append(group)
    return groups


def _distribute_match_sizes(
    *,
    total: int,
    group_count: int,
    min_players: int,
    max_players: int,
) -> list[int]:
    sizes = [min_players for _ in range(group_count)]
    remaining = total - group_count * min_players
    index = 0
    while remaining > 0:
        capacity = max_players - sizes[index]
        delta = min(capacity, remaining)
        sizes[index] += delta
        remaining -= delta
        index = (index + 1) % group_count
    return sizes


def _team_pair_key(left: str, right: str) -> tuple[str, str]:
    return (left, right) if left <= right else (right, left)


def _is_waiting_duel(run: Run) -> bool:
    return bool(run.execution_options.get("duel_id") and run.status is RunStatus.CREATED
                and run.match_execution_id is None)


def _datetime_or_none(value: object | None) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=utc_now().tzinfo)
    return value


@dataclass(frozen=True, slots=True)
class LobbyParticipantStats:
    team_id: str
    captain_user_id: str
    display_name: str
    matches_total: int
    wins: int
    average_score: float | None
    draws: int = 0
    losses: int = 0
    outcomes_unknown: int = 0


@dataclass(frozen=True, slots=True)
class LobbyMatchGroupView:
    group_id: str
    batch_id: str
    run_ids: tuple[str, ...]
    team_ids: tuple[str, ...]
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    replay_frame_count: int
    replay_frame_index: int
    winner_team_ids: tuple[str, ...]
    scores_by_team: dict[str, float]
    kind: str = "training"
    participant_names: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _LobbyCycleState:
    phase: str
    phase_label: str
    message: str
    started_at: datetime | None
    replay_started_at: datetime | None
    replay_until: datetime | None
    result_until: datetime | None
    replay_frame_index: int
    replay_frame_count: int
    winner_team_ids: tuple[str, ...]
    current_match_groups: tuple[LobbyMatchGroupView, ...]


@dataclass(frozen=True, slots=True)
class _CachedLobbyLiveState:
    expires_at: datetime
    lobby_signature: object
    runs: tuple[Run, ...]
    active_runs: tuple[Run, ...]
    cycle: _LobbyCycleState


@dataclass(frozen=True, slots=True)
class LobbyLiveView:
    lobby: Lobby
    my_team_id: str | None
    my_status: str
    current_run_id: str | None
    playing_team_ids: tuple[str, ...]
    queued_team_ids: tuple[str, ...]
    preparing_team_ids: tuple[str, ...]
    current_run_ids: tuple[str, ...]
    archived_run_ids: tuple[str, ...]
    participant_stats: tuple[LobbyParticipantStats, ...]
    cycle_phase: str
    cycle_phase_label: str
    cycle_message: str
    cycle_started_at: datetime | None
    replay_started_at: datetime | None
    replay_until: datetime | None
    result_until: datetime | None
    cycle_frame_ms: int
    cycle_replay_frame_index: int
    cycle_replay_frame_count: int
    cycle_winner_team_ids: tuple[str, ...]
    current_match_groups: tuple[LobbyMatchGroupView, ...]
    archived_match_groups: tuple[LobbyMatchGroupView, ...]


class TrainingLobbyService:
    def __init__(
        self,
        repository: LobbyRepository,
        game_catalog: GameCatalogService,
        team_workspace: TeamWorkspaceService,
        execution: ExecutionService,
        matchmaking_lock_client: _DistributedLockClient | None = None,
        viewer_presence: LobbyViewerPresence | None = None,
        duel_queue: DuelQueue | None = None,
    ) -> None:
        self._repository = repository
        self._duel_queue = duel_queue
        self._duel_maintenance: dict[str, tuple[float, float]] = {}
        self._maintenance_lock = Lock()
        self._game_catalog = game_catalog
        self._team_workspace = team_workspace
        self._execution = execution
        self._matchmaking_lock_client = matchmaking_lock_client
        self._viewer_presence = viewer_presence
        self._last_viewer_seen_at: dict[str, datetime] = {}
        self._demo_bot_cache: dict[str, bool] = {}
        self._matchmaking_locks: dict[str, RLock] = {}
        self._last_viewer_marked: dict[tuple[str, str], datetime] = {}
        self._mutation_state = local()
        self.code_edits = CodeEdits()
        self._released_at: dict[str, float] = {}
        self._participant_stats_cache: dict[
            str,
            tuple[object, tuple[LobbyParticipantStats, ...]],
        ] = {}
        self._archived_match_groups_cache: dict[
            str,
            tuple[object, tuple[LobbyMatchGroupView, ...]],
        ] = {}
        self._finished_runs_payload_cache: dict[str, tuple[object, list[Run]]] = {}
        self._live_state_cache: dict[str, _CachedLobbyLiveState] = {}

    def _frame_ms(self, lobby: Lobby) -> int:
        # Existing rosters may contain a stale interval after a manifest update.
        if lobby.roster is None:
            return 500
        return self._game_catalog.get_version(lobby.game_id, lobby.game_version_id).frame_ms

    def create_lobby(self, data: CreateLobbyInput) -> Lobby:
        game = self._game_catalog.get_game(data.game_id)
        if not game.is_multiplayer:
            raise InvariantViolationError("Лобби можно создать только для игры, а не для задачи")
        if self._game_catalog.is_retired(game.slug):
            raise InvariantViolationError("Пакет игры больше не поддерживается")
        lobby = Lobby.create(
            game_id=game.game_id,
            game_version_id=game.active_version.version_id,
            title=data.title,
            kind=data.kind,
            access=data.access,
            access_code=data.access_code,
            max_teams=data.max_teams,
        )
        if game.active_version.team_play:
            lobby.roster = {"members": {}, "invites": {}}
        self._repository.save(lobby)
        return lobby

    @contextmanager
    def mutation(self, lobby_id: str):
        from training_lobby.application.guard import request_admissions

        with self._lobby_mutation(lobby_id):
            admission = request_admissions.get().get(lobby_id)
            if admission:
                self.check_admission(self.get_lobby(lobby_id), admission)
            yield

    @staticmethod
    def check_admission(lobby, admission):
        from shared.kernel import ForbiddenError

        if admission and (lobby.guard_version, lobby.guard_room_id, lobby.guard_actor_id) != admission:
            raise ForbiddenError("Условия учебной сети изменились. Повторите вход.")

    def roster(self, lobby_id, session):
        from training_lobby.application.roster import Roster
        return Roster(self.get_lobby(lobby_id), session, self._game_catalog, self._team_workspace, self._repository)

    def lobby_titles(self, ids: set[str]) -> dict[str, str]:
        return self._repository.lobby_titles(ids) if ids else {}

    def list_lobbies(self) -> list[Lobby]:
        return self._repository.list()

    def get_lobby(self, lobby_id: str) -> Lobby:
        lobby = self._repository.get(lobby_id)
        if lobby is None:
            raise LobbyNotFoundError(f"Лобби {lobby_id} не найдено")
        return lobby

    def find_user_team_in_lobby(self, lobby_id: str, user_id: str) -> str | None:
        lobby = self.get_lobby(lobby_id)
        if lobby.roster is not None:
            return lobby.member_team(user_id)
        game_teams = self._team_workspace.list_teams_by_game_and_captain(
            game_id=lobby.game_id,
            captain_user_id=user_id,
        )
        team_ids = {team.team_id for team in game_teams}
        for team_id in lobby.teams:
            if team_id in team_ids:
                return team_id
        return None

    def mark_viewer_online(self, lobby_id: str, user_id: str) -> None:
        now = utc_now()
        if self._viewer_presence is not None:
            self._viewer_presence.touch(lobby_id, _LOBBY_ONLINE_VIEWER_TTL_SECONDS)
        else:
            self._last_viewer_seen_at[lobby_id] = now
        key = (lobby_id, user_id)
        previous = self._last_viewer_marked.get(key)
        if previous is not None and (now - previous).total_seconds() < 10:
            return
        # Presence must never queue a read/SSE request behind matchmaking.
        with self._lobby_mutation(lobby_id, wait=False) as acquired:
            if not acquired:
                return
            lobby = self.get_lobby(lobby_id)
            self._expire_offline_queue(lobby, now)
            if lobby.roster is not None:
                own_id = lobby.member_team(user_id)
                own_teams = (self._team_workspace.get_team(own_id),) if own_id else ()
            else:
                own_teams = self._team_workspace.list_teams_by_game_and_captain(lobby.game_id, user_id)
            for team in own_teams:
                state = lobby.teams.get(team.team_id)
                if state is not None:
                    if state.last_seen_at is None or (now - state.last_seen_at).total_seconds() >= 10:
                        state.last_seen_at = now
                        self._repository.save(lobby)
                    break
            self._last_viewer_marked[key] = now
            if len(self._last_viewer_marked) > 10000:
                self._last_viewer_marked = {entry: at for entry, at in self._last_viewer_marked.items()
                                            if (now - at).total_seconds() < 60}

    @_serialize_lobby_mutation
    def ensure_user_joined(self, lobby_id: str, user_id: str, access_code: str | None, *, bypass_access_code: bool = False) -> tuple[Lobby, str]:
        lobby = self.get_lobby(lobby_id)
        if lobby.roster is not None:
            raise InvariantViolationError("Используйте управление составом команды")
        existing_team_id = self.find_user_team_in_lobby(lobby_id=lobby_id, user_id=user_id)
        if existing_team_id is not None:
            return lobby, existing_team_id
        if not _can_change_participation(lobby):
            raise InvariantViolationError("В текущем статусе нельзя присоединиться к лобби")
        if len(lobby.teams) >= lobby.max_teams:
            raise InvariantViolationError("Лобби заполнено")
        if not bypass_access_code and lobby.access == LobbyAccess.CODE and lobby.access_code != access_code:
            raise InvariantViolationError("Неверный код доступа к лобби")
        team = self._team_workspace.get_or_create_personal_team(game_id=lobby.game_id, captain_user_id=user_id)
        lobby.join_team(team_id=team.team_id, access_code=access_code, bypass_access_code=bypass_access_code)
        self._repository.save(lobby)
        return lobby, team.team_id

    def set_ready_for_user(self, lobby_id: str, user_id: str, ready: bool) -> Lobby:
        if self.get_lobby(lobby_id).roster is not None:
            raise InvariantViolationError("Используйте очередь команды")
        team_id = self.find_user_team_in_lobby(lobby_id=lobby_id, user_id=user_id)
        if team_id is None:
            raise NotFoundError("Пользователь не состоит в лобби")
        return self.set_ready(lobby_id=lobby_id, team_id=team_id, ready=ready)

    @_serialize_lobby_mutation
    def stop_for_user(self, lobby_id: str, user_id: str) -> Lobby:
        if self.get_lobby(lobby_id).roster is not None:
            raise InvariantViolationError("Используйте очередь команды")
        team_id = self.find_user_team_in_lobby(lobby_id=lobby_id, user_id=user_id)
        if team_id is None:
            raise NotFoundError("Пользователь не состоит в лобби")
        lobby = self.get_lobby(lobby_id)
        if lobby.status not in {LobbyStatus.OPEN, LobbyStatus.RUNNING, LobbyStatus.DRAFT}:
            raise InvariantViolationError("В текущем статусе нельзя нажать Stop")
        canceled_run_ids = self._cancel_active_training_runs_for_team(
            lobby=lobby,
            team_id=team_id,
            message="manual_stop_lobby",
        )
        if team_id in lobby.teams and lobby.teams[team_id].ready:
            lobby.mark_ready(team_id=team_id, ready=False)
        if canceled_run_ids:
            self._remove_canceled_groups_from_lobby(lobby=lobby, canceled_run_ids=canceled_run_ids)
            self._clear_lobby_derived_caches(lobby_id)
            self._repository.save(lobby)
        elif team_id in lobby.teams:
            self._repository.save(lobby)
        lobby = self.reconcile_training_lobby_status(lobby_id=lobby_id)
        return lobby

    def get_live_view(self, lobby_id: str, user_id: str) -> LobbyLiveView:
        lobby = self.get_lobby(lobby_id)
        runs, active_runs, cycle = self._get_cached_lobby_live_state(lobby)
        duels = self._current_duel_groups(list(runs), lobby)
        if duels:
            cycle = replace(cycle, current_match_groups=cycle.current_match_groups + tuple(duels))
            if cycle.phase not in {"simulation", "replay", "result"}:
                first = next((group for group in duels if group.status != "queued"), duels[0])
                cycle = replace(cycle, phase=first.status,
                    phase_label={"queued": "Дуэль в очереди", "simulation": "Дуэль выполняется", "replay": "Показ дуэли", "result": "Результат дуэли"}.get(first.status, "Дуэль"),
                    message="Дуэль", replay_frame_count=first.replay_frame_count)
        my_team_id = self.find_user_team_in_lobby(lobby_id=lobby_id, user_id=user_id)
        current_group_run_ids = {
            run_id
            for group in cycle.current_match_groups
            for run_id in group.run_ids
        }
        current_group_team_ids = {
            team_id
            for group in cycle.current_match_groups
            if group.status != "queued"
            # A finished practice remains watchable while its team can already queue.
            and not (group.kind == "practice" and group.status in {"replay", "result"})
            for team_id in group.team_ids
        }
        playing_team_ids_set = {run.team_id for run in active_runs if run.status is RunStatus.RUNNING}
        if cycle.phase in {"simulation", "replay", "result"}:
            playing_team_ids_set.update(current_group_team_ids)
        playing_team_ids = tuple(sorted(playing_team_ids_set))
        queued_team_ids = set(
            run.team_id for run in active_runs if run.status in {RunStatus.CREATED, RunStatus.QUEUED}
        )
        queued_team_ids.update(
            team_id
            for team_id, team_state in lobby.teams.items()
            if team_state.ready and team_id not in playing_team_ids
        )
        queued_team_ids_tuple = tuple(sorted(queued_team_ids))

        current_run_id = None
        if my_team_id is not None:
            for run in sorted(runs, key=lambda item: item.created_at, reverse=True):
                if run.run_id not in current_group_run_ids and run.status not in _ACTIVE_RUN_STATUSES:
                    continue
                if run.team_id == my_team_id:
                    current_run_id = run.run_id
                    break

        preparing_team_ids: list[str] = []
        for team_id, team_state in lobby.teams.items():
            if team_id in playing_team_ids or team_id in queued_team_ids_tuple:
                continue
            preparing_team_ids.append(team_id)
        preparing_team_ids = sorted(set(preparing_team_ids))

        my_status = "joined" if user_id in (lobby.roster or {}).get("members", {}) else "not_in_lobby"
        if my_team_id is not None:
            if my_team_id in playing_team_ids:
                my_status = "playing"
            elif my_team_id in queued_team_ids_tuple:
                my_status = "queued"
            else:
                my_status = "preparing"

        finished_runs = [
            run
            for run in runs
            if run.status in _REPLAYABLE_RUN_STATUSES
        ]
        finished_runs.sort(key=lambda item: item.created_at, reverse=True)
        archived_run_ids = tuple(run.run_id for run in finished_runs if run.run_id not in current_group_run_ids)[
            : _TRAINING_LOBBY_ARCHIVED_MATCH_LIMIT * 8
        ]
        current_run_ids = tuple(
            run_id
            for group in cycle.current_match_groups
            for run_id in group.run_ids
        ) or tuple(run.run_id for run in sorted(active_runs, key=lambda item: item.created_at, reverse=True))
        participant_stats = self._collect_participant_stats_cached(lobby=lobby, runs=finished_runs)
        archived_match_groups = self._build_archived_match_group_views_cached(
            lobby=lobby,
            runs=[run for run in finished_runs if run.run_id not in current_group_run_ids],
            limit=_TRAINING_LOBBY_ARCHIVED_MATCH_LIMIT,
        )

        return LobbyLiveView(
            lobby=lobby,
            my_team_id=my_team_id,
            my_status=my_status,
            current_run_id=current_run_id,
            playing_team_ids=playing_team_ids,
            queued_team_ids=queued_team_ids_tuple,
            preparing_team_ids=tuple(preparing_team_ids),
            current_run_ids=current_run_ids,
            archived_run_ids=archived_run_ids,
            participant_stats=participant_stats,
            cycle_phase=cycle.phase,
            cycle_phase_label=cycle.phase_label,
            cycle_message=cycle.message,
            cycle_started_at=cycle.started_at,
            replay_started_at=cycle.replay_started_at,
            replay_until=cycle.replay_until,
            result_until=cycle.result_until,
            cycle_frame_ms=self._frame_ms(lobby),
            cycle_replay_frame_index=cycle.replay_frame_index,
            cycle_replay_frame_count=cycle.replay_frame_count,
            cycle_winner_team_ids=cycle.winner_team_ids,
            current_match_groups=cycle.current_match_groups,
            archived_match_groups=archived_match_groups,
        )

    @_serialize_lobby_mutation
    def join_team(
        self,
        lobby_id: str,
        team_id: str,
        access_code: str | None,
        *,
        bypass_access_code: bool = False,
    ) -> Lobby:
        lobby = self.get_lobby(lobby_id)
        team = self._team_workspace.get_team(team_id)

        if lobby.roster is not None or team.lobby_id:
            raise InvariantViolationError("Вступить можно только по приглашению из лобби")
        if team.game_id != lobby.game_id:
            raise InvariantViolationError("Команда может вступать только в лобби своей игры")
        for existing_team_id in lobby.teams:
            existing_team = self._team_workspace.get_team(existing_team_id)
            if existing_team.captain_user_id == team.captain_user_id:
                if existing_team.team_id == team.team_id:
                    return lobby
                raise InvariantViolationError("У пользователя уже есть игрок в этом лобби")

        lobby.join_team(team_id=team_id, access_code=access_code, bypass_access_code=bypass_access_code)
        self._repository.save(lobby)
        return lobby

    @_serialize_lobby_mutation
    def leave_team(self, lobby_id: str, team_id: str) -> Lobby:
        lobby = self.get_lobby(lobby_id)
        if lobby.roster is not None:
            raise InvariantViolationError("Используйте управление составом команды")
        self._ensure_team_can_leave(lobby=lobby, team_id=team_id)
        canceled_run_ids = self._cancel_active_training_runs_for_team(
            lobby=lobby,
            team_id=team_id,
            message="team_left_lobby",
        )
        lobby.leave_team(team_id)
        lobby.guard_bindings.pop(self._team_workspace.get_team(team_id).captain_user_id, None)
        if canceled_run_ids:
            self._remove_canceled_groups_from_lobby(lobby=lobby, canceled_run_ids=canceled_run_ids)
            self._clear_lobby_derived_caches(lobby_id)
        self._repository.save(lobby)
        return lobby

    def _ensure_team_can_leave(self, *, lobby: Lobby, team_id: str) -> None:
        if team_id not in lobby.teams:
            raise NotFoundError("Команда не состоит в лобби")
        if lobby.kind == LobbyKind.COMPETITION and lobby.status == LobbyStatus.RUNNING:
            raise InvariantViolationError("Во время соревнования выход запрещен")

    @_serialize_lobby_mutation
    def set_ready(self, lobby_id: str, team_id: str, ready: bool) -> Lobby:
        lobby = self.get_lobby(lobby_id)
        if not _can_change_participation(lobby):
            raise InvariantViolationError("В текущем статусе нельзя менять ready-состояние")
        if ready:
            compatibility = self._team_workspace.evaluate_compatibility(
                team_id=team_id,
                game_id=lobby.game_id,
                version_id=lobby.game_version_id,
            )
            if not compatibility.compatible:
                reason = (
                    "Команда не готова: не заполнены обязательные слоты "
                    + ", ".join(compatibility.missing_required_slots)
                )
                lobby.mark_ready(team_id=team_id, ready=False, blocker_reason=reason)
                self._repository.save(lobby)
                raise InvariantViolationError(reason)

        lobby.mark_ready(team_id=team_id, ready=ready)
        self._repository.save(lobby)
        return lobby

    @_serialize_lobby_mutation
    def set_status(self, lobby_id: str, status: LobbyStatus) -> Lobby:
        lobby = self.get_lobby(lobby_id)
        if status == LobbyStatus.PAUSED:
            lobby.pause()
        elif status == LobbyStatus.OPEN:
            lobby.reopen()
            self._prepare_reopened_lobby(lobby)
        elif status == LobbyStatus.STOPPED:
            self._cancel_active_training_runs(lobby_id=lobby_id, message="lobby_stopped")
            lobby.stop()
        elif status == LobbyStatus.CLOSED:
            self._cancel_active_training_runs(lobby_id=lobby_id, message="lobby_closed")
            lobby.close()
        else:
            raise InvariantViolationError("Разрешены только статусы open, paused, stopped и closed")
        self._repository.save(lobby)
        return lobby

    def _prepare_reopened_lobby(self, lobby: Lobby) -> None:
        compatibility_by_team: dict[str, tuple[bool, str | None]] = {}
        demo_bot_team_ids: set[str] = set()
        for team_id in lobby.teams:
            try:
                team = self._team_workspace.get_team(team_id)
                compatibility = self._team_workspace.evaluate_compatibility(
                    team_id=team_id,
                    game_id=lobby.game_id,
                    version_id=lobby.game_version_id,
                )
            except NotFoundError:
                compatibility_by_team[team_id] = (False, "Команда не найдена")
                continue

            if team.captain_user_id.startswith("bot:"):
                demo_bot_team_ids.add(team_id)
            if compatibility.compatible:
                compatibility_by_team[team_id] = (True, None)
            else:
                reason = "Не заполнены обязательные слоты: " + ", ".join(compatibility.missing_required_slots)
                compatibility_by_team[team_id] = (False, reason)

        lobby.revalidate_ready_states(compatibility_by_team=compatibility_by_team)
        for team_id in demo_bot_team_ids:
            state = lobby.teams.get(team_id)
            compatible, _reason = compatibility_by_team.get(team_id, (False, None))
            if state is not None and compatible:
                state.ready = True
                state.blocker_reason = None

    @_serialize_lobby_mutation
    def stop_current_training_games_for_competition(self, lobby_id: str) -> Lobby:
        lobby = self.get_lobby(lobby_id)
        if lobby.kind is not LobbyKind.TRAINING:
            raise InvariantViolationError("Соревнование можно запускать только в training-лобби")
        self._cancel_active_training_runs(lobby_id=lobby_id, message="competition_started")
        lobby.set_last_scheduled_runs([])
        self._clear_lobby_derived_caches(lobby_id)
        self._repository.save(lobby)
        return lobby

    @_serialize_lobby_mutation
    def update_lobby_settings(
        self,
        lobby_id: str,
        *,
        title: str | None = None,
        access: LobbyAccess | None = None,
        access_code: str | None = None,
        max_teams: int | None = None,
        tutor_mode: str | None = None,
        tutor_model: str | None = None,
    ) -> Lobby:
        lobby = self.get_lobby(lobby_id)
        lobby.update_settings(
            title=title,
            access=access,
            access_code=access_code,
            max_teams=max_teams,
        )
        if tutor_mode is not None:
            lobby.tutor_mode = tutor_mode
        if tutor_model is not None:
            lobby.tutor_model = None if tutor_model == "default" else tutor_model
        self._repository.save(lobby)
        self.cleanup_training_match_archive(lobby_id=lobby_id)
        return lobby

    @_serialize_lobby_mutation
    def delete_lobby(self, lobby_id: str) -> None:
        lobby = self.get_lobby(lobby_id)
        self._cancel_active_training_runs(lobby_id=lobby_id, message="lobby_deleted")
        self._execution.delete_lobby_runs(lobby_id=lobby.lobby_id, run_kind=RunKind.TRAINING_MATCH)
        self._clear_lobby_derived_caches(lobby_id)
        self._repository.delete(lobby_id)

    @_serialize_lobby_mutation
    def create_duel(
        self, lobby_id: str, user_id: str, opponent_team_id: str | None, *,
        practice=False, practice_character=None, practice_slot="", bots: DuelBots | None = None,
    ) -> list[str]:
        lobby = self.get_lobby(lobby_id)
        if lobby.kind is not LobbyKind.TRAINING or lobby.status not in {LobbyStatus.OPEN, LobbyStatus.RUNNING}:
            raise InvariantViolationError("Дуэль доступна в открытом тренировочном лобби")
        own = lobby.member_team(user_id) if lobby.roster is not None else self.find_user_team_in_lobby(lobby_id, user_id)
        if own is None:
            raise InvariantViolationError("Для дуэли нужно участвовать в лобби")
        if bots:
            if lobby.roster is None or opponent_team_id is not None:
                raise InvariantViolationError("Выберите сложность ботов в командном лобби")
            # Independent opponents let different teams play at the same time.
            opponent_team_id = f"duel_{bots.difficulty}_{own}"
        elif not opponent_team_id or opponent_team_id not in lobby.teams:
            raise NotFoundError("Соперник не состоит в лобби")
        if opponent_team_id == own:
            raise InvariantViolationError("Нельзя вызвать на дуэль самого себя")
        game = self._game_catalog.get_game(lobby.game_id)
        minimum, maximum = game.match_player_bounds
        if not game.is_multiplayer or not minimum <= 2 <= maximum:
            raise InvariantViolationError("Эта игра не поддерживает матч двух игроков")
        members = [own] if bots else [own, opponent_team_id]
        if not all(self.team_has_network(lobby, team_id) for team_id in members):
            raise InvariantViolationError("Для дуэли оба игрока должны подтвердить учебную сеть")
        if practice and not bots and (lobby.roster is None or not self.is_demo_bot(opponent_team_id)):
            raise InvariantViolationError("Пробный запуск доступен только против демонстрационной команды")
        version = game.versions.get(lobby.game_version_id)
        if version is None:
            raise NotFoundError("Версия игры не найдена")
        teams = {tid: self._team_workspace.get_team(tid) for tid in members}
        for team_id, team in teams.items():
            if team.game_id != game.game_id:
                raise InvariantViolationError("team_id и game_id запуска не согласованы")
            if practice and team_id == own:
                continue
            if not team.compatibility(version.required_slot_keys).compatible:
                if bots:
                    raise InvariantViolationError("Для дуэли с ботами опубликуйте все программы команды")
                raise InvariantViolationError("Для дуэли нужно заполнить код обоих игроков")
        if self._duel_queue is not None:
            runs = self._duel_queue.active(lobby_id)
        else:
            runs = self._execution.list_runs(
                lobby_id=lobby_id, run_kind=RunKind.TRAINING_MATCH, include_result_payload=False,
            )
        active = [run for run in runs if run.status in _ACTIVE_RUN_STATUSES]
        existing = next((run for run in active if run.team_id == own and run.execution_options.get("duel_opponent") == opponent_team_id), None)
        if existing and (practice or existing.execution_options.get("practice")):
            raise InvariantViolationError("Дождитесь окончания предыдущего запуска")
        if existing:
            peers = [run.run_id for run in active
                     if run.execution_options.get("duel_id") == existing.execution_options["duel_id"]]
            return [existing.run_id, *(run_id for run_id in peers if run_id != existing.run_id)]
        bot_options: dict[str, object] = {}
        bot = None
        if bots:
            bot = self._team_workspace.build_duel_bot(
                lobby_id=lobby_id, game_id=lobby.game_id, version=version,
                team_id=opponent_team_id, name=bots.name, codes=bots.opponents,
            )
            teams[opponent_team_id] = bot
            bot_options = {"bot_difficulty": bots.difficulty, "bot_team_id": opponent_team_id, "bot_name": bots.name}
        if practice:
            teams[own] = self._practice_team(
                lobby, user_id, teams[own], teams[opponent_team_id], version,
                practice_character, practice_slot, bots,
            )
        # Freeze the submitted code even when a participant is still playing.
        snapshots = [
            teams[tid].create_snapshot(version.version_id, version.required_slot_keys)
            for tid in (own, opponent_team_id)
        ]
        options = {
            **bot_options, "duel_id": new_id("duel"), "practice": practice,
            "duel_team_ids": [own, opponent_team_id],
            "duel_snapshot_ids": {snap.team_id: snap.snapshot_id for snap in snapshots},
        }
        inputs = [
            CreateRunInput(
                team_id=participant, game_id=lobby.game_id, requested_by=user_id,
                run_kind=RunKind.TRAINING_MATCH, lobby_id=lobby_id, version_id=version.version_id,
                execution_options={**options, "duel_opponent": opponent},
            )
            for participant, opponent in ((own, opponent_team_id), (opponent_team_id, own))
        ]
        if self._duel_queue is not None:
            pending = [item.new_run() for item in inputs]
            self._duel_queue.enqueue(bot, snapshots, pending)
            self._clear_lobby_derived_caches(lobby_id)
            return [run.run_id for run in pending]

        self._team_workspace.save_duel_inputs(bot, snapshots)
        created: list[str] = []
        try:
            new_runs = []
            for item in inputs:
                run = self._execution.create_run(item)
                created.append(run.run_id)
                new_runs.append(run)
            self._dispatch_waiting_duels(lobby, runs + new_runs)
        except Exception:
            self._cancel_unqueued_batch_runs(run_ids=created, message="duel_queue_failed")
            raise
        self._clear_lobby_derived_caches(lobby_id)
        return created

    def _practice_team(self, lobby, uid, own, opponent, version, practice_character, practice_slot, bots):
        """Use the author's private draft with demo allies, leaving all published slots intact."""
        from copy import deepcopy
        from training_lobby.application.roster import cover_draft_key, validate_role_source

        member = lobby.roster["members"][uid]
        if lobby.teams[own.team_id].training_only:
            training = deepcopy(own)
            training.lineup["name"] += " · проба"
            for index, (slot, position) in enumerate(member["positions"].items(), 1):
                revision, code = self._repository.draft(lobby.lobby_id, uid, position["character"], slot)
                if not code.strip():
                    raise InvariantViolationError(f"Сохраните программу для места № {index}")
                validate_role_source(code, version.team_play, position["character"], slot)
                training.publish(slot, code).revision = revision
            return training
        position = member
        draft_key = ""
        if practice_slot:
            position = member.get("covers", {}).get(practice_slot)
            if not position or not version.team_play.get("captain_fills_vacancies"):
                raise InvariantViolationError("Выберите свою роль")
            draft_key = cover_draft_key(practice_slot)
        role = position.get("character")
        if not role:
            raise InvariantViolationError("Сначала выберите роль")
        if practice_character and practice_character != role:
            if not version.team_play.get("closed_lineups") or not any(
                item["key"] == practice_character for item in version.team_play["character_types"]
            ):
                raise InvariantViolationError("Проба с этой ролью недоступна")
            role = practice_character
        revision, code = self._repository.draft(lobby.lobby_id, uid, role, draft_key)
        validate_role_source(code, version.team_play, role, position["slot"])
        demo = deepcopy(opponent)
        if bots:
            # Keep allies fixed when comparing a draft against different opponents.
            for key, source in bots.allies.items():
                demo.publish(key, source, builtin=True)
        demo.team_id = own.team_id
        demo.lineup["name"] = own.name + " · проба"
        roles = demo.lineup["characters"]
        slot = next((s for s, value in roles.items() if value == role), position["slot"])
        roles[slot] = role
        demo.lineup["authors"] = {slot: uid}
        demo.lineup["names_by_slot"] = {slot: member["name"]}
        demo.publish(slot, code).revision = revision
        return demo

    def _dispatch_waiting_duels(self, lobby: Lobby, runs: list[Run]) -> bool:
        groups: dict[str, list[Run]] = {}
        for run in runs:
            if duel_id := run.execution_options.get("duel_id"):
                groups.setdefault(str(duel_id), []).append(run)
        busy = {run.team_id for run in runs
                if run.status in _ACTIVE_RUN_STATUSES and not _is_waiting_duel(run)}
        reserved: set[str] = set()
        changed = False
        ordered = sorted(groups.values(), key=lambda group: min(run.created_at for run in group))
        for group in ordered:
            waiting = [run for run in group if _is_waiting_duel(run)]
            if not waiting:
                continue
            teams = {run.team_id for run in group}
            if not all(self.team_has_network(lobby, team_id) for team_id in teams):
                self._cancel_unqueued_batch_runs(run_ids=[run.run_id for run in waiting], message="guard_authorization_required")
                changed = True
                continue
            expected = set(group[0].execution_options.get("duel_team_ids") or teams)
            bot_id = group[0].execution_options.get("bot_team_id")
            required_members = teams - {bot_id} if bot_id in teams and self.is_demo_bot(bot_id) else teams
            if (len(group) != 2 or teams != expected or not required_members <= lobby.teams.keys()
                    or any(run.status not in _ACTIVE_RUN_STATUSES for run in group)):
                self._cancel_unqueued_batch_runs(run_ids=[run.run_id for run in waiting], message="duel_request_canceled")
                changed = True
                continue
            if len(waiting) != len(group):
                continue  # A persisted MatchExecution is already being delivered.
            if teams & (busy | reserved):
                reserved.update(teams)
                continue
            order = list(group[0].execution_options.get("duel_team_ids") or [])
            group.sort(key=lambda run: order.index(run.team_id) if run.team_id in order else 0)
            try:
                self._execution.queue_match_group(
                    [run.run_id for run in group],
                    snapshot_ids_by_team=group[0].execution_options.get("duel_snapshot_ids"),
                )
            except (InvariantViolationError, NotFoundError):
                self._cancel_unqueued_batch_runs(run_ids=[run.run_id for run in group], message="duel_queue_failed")
            busy.update(teams)
            changed = True
        if changed:
            self._clear_lobby_derived_caches(lobby.lobby_id)
        return changed

    def _current_duel_groups(self, runs: list[Run], lobby: Lobby) -> list[LobbyMatchGroupView]:
        grouped: dict[str, list[Run]] = {}
        for run in runs:
            if duel_id := run.execution_options.get("duel_id"):
                grouped.setdefault(str(duel_id), []).append(run)
        views = []
        now = utc_now()
        if not grouped:
            return []
        frame_ms = self._frame_ms(lobby)
        for duel_id, items in grouped.items():
            items.sort(key=lambda run: run.created_at)
            active = any(run.status in _ACTIVE_RUN_STATUSES for run in items)
            if not active and not all(run.status is RunStatus.FINISHED for run in items):
                continue
            start = max((_datetime_or_none(run.finished_at) for run in items if run.finished_at), default=None)
            timing = longest_replay((self._ensure_payload(run) for run in items), frame_ms)
            elapsed_ms = (now - start) / MILLISECOND if start else 0
            duration_ms = max(1000, timing.duration_ms)
            if not active and elapsed_ms >= duration_ms + _LOBBY_RESULT_SECONDS * 1000:
                continue
            views.append(self._build_match_group_view(group_id=duel_id, batch_id=duel_id,
                run_ids=[run.run_id for run in items], runs_by_id={run.run_id: run for run in items},
                archived=False, replay_started_at=start if elapsed_ms < duration_ms else None,
                replay_frame_index=timing.index_at(elapsed_ms)))
        return views

    @_serialize_lobby_mutation
    def cleanup_training_match_archive(self, lobby_id: str) -> list[str]:
        try:
            lobby = self.get_lobby(lobby_id)
        except NotFoundError:
            return []
        runs = self._execution.list_runs(
            lobby_id=lobby_id,
            run_kind=RunKind.TRAINING_MATCH,
            include_result_payload=False,
        )
        current_run_ids = {run_id for group in self._current_match_groups(lobby) for run_id in group}
        current_run_ids.update(run_id for group in self._current_duel_groups(runs, lobby) for run_id in group.run_ids)
        finished_runs = [
            run
            for run in runs
            if run.status in _REPLAYABLE_RUN_STATUSES and run.run_id not in current_run_ids
        ]
        if len(finished_runs) <= _TRAINING_LOBBY_ARCHIVED_MATCH_LIMIT:
            return []

        finished_runs_with_payload = self._finished_runs_with_payload_cached(lobby=lobby, runs=finished_runs)
        groups = self._archived_match_run_id_groups(lobby=lobby, runs=finished_runs_with_payload)
        groups_to_delete = groups[_TRAINING_LOBBY_ARCHIVED_MATCH_LIMIT:]
        if not groups_to_delete:
            return []

        runs_by_id = {run.run_id: run for run in finished_runs_with_payload}
        self._add_cumulative_stats_for_match_groups(lobby=lobby, groups=groups_to_delete, runs_by_id=runs_by_id)
        deleted = sorted({run_id for group in groups_to_delete for run_id in group})
        self._execution.delete_runs(deleted)
        self._repository.save(lobby)
        if deleted:
            self._clear_lobby_derived_caches(lobby_id)
        return deleted

    def _cancel_active_training_runs(self, lobby_id: str, message: str) -> None:
        runs = self._execution.list_runs(
            lobby_id=lobby_id,
            run_kind=RunKind.TRAINING_MATCH,
            include_result_payload=False,
        )
        for run in runs:
            if run.status in _ACTIVE_RUN_STATUSES:
                for attempt in range(3):
                    current = self._execution.get_run(run.run_id, include_result_payload=False)
                    if current.status not in _ACTIVE_RUN_STATUSES:
                        break
                    try:
                        self._execution.cancel_run(run.run_id, message=message)
                        break
                    except ConflictError:
                        if attempt == 2:
                            raise
                    except InvariantViolationError:
                        if self._execution.get_run(run.run_id, include_result_payload=False).status in _ACTIVE_RUN_STATUSES:
                            raise
                        break

    def _cancel_active_training_runs_for_team(self, *, lobby: Lobby, team_id: str, message: str) -> set[str]:
        runs = self._execution.list_runs(
            lobby_id=lobby.lobby_id,
            run_kind=RunKind.TRAINING_MATCH,
            include_result_payload=False,
        )
        active_by_id = {run.run_id: run for run in runs if run.status in _ACTIVE_RUN_STATUSES}
        target_run_ids = {run.run_id for run in active_by_id.values() if run.team_id == team_id}
        if not target_run_ids:
            return set()

        current_groups = self._current_match_groups(lobby)
        group_run_ids = {
            run_id
            for group in current_groups
            if target_run_ids.intersection(group)
            for run_id in group
        }
        duel_ids = {active_by_id[rid].execution_options.get("duel_id") for rid in target_run_ids}
        duel_run_ids = {run.run_id for run in active_by_id.values()
                        if run.execution_options.get("duel_id") in duel_ids - {None}}
        run_ids_to_cancel = group_run_ids | target_run_ids | duel_run_ids
        canceled: set[str] = set()
        for run_id in run_ids_to_cancel:
            run = active_by_id.get(run_id)
            if run is None:
                continue
            try:
                self._execution.cancel_run(run_id, message=message)
            except InvariantViolationError:
                continue
            canceled.add(run_id)
        return canceled

    @staticmethod
    def _remove_canceled_groups_from_lobby(*, lobby: Lobby, canceled_run_ids: set[str]) -> None:
        if not lobby.last_scheduled_match_groups:
            if set(lobby.last_scheduled_run_ids).intersection(canceled_run_ids):
                lobby.set_last_scheduled_runs([])
            return
        remaining_groups = [
            list(group)
            for group in lobby.last_scheduled_match_groups
            if not set(group).intersection(canceled_run_ids)
        ]
        lobby.set_last_scheduled_match_groups(remaining_groups)

    @_serialize_lobby_mutation
    def reconcile_training_lobby_status(self, lobby_id: str) -> Lobby:
        lobby = self.get_lobby(lobby_id)
        if lobby.kind is not LobbyKind.TRAINING:
            return lobby
        if lobby.status not in {LobbyStatus.OPEN, LobbyStatus.RUNNING}:
            return lobby

        runs = self._execution.list_runs(
            lobby_id=lobby_id,
            run_kind=RunKind.TRAINING_MATCH,
            include_result_payload=False,
        )
        if self._reconcile_terminal_shadow_runs(lobby_id=lobby_id, runs=runs):
            runs = self._execution.list_runs(
                lobby_id=lobby_id,
                run_kind=RunKind.TRAINING_MATCH,
                include_result_payload=False,
            )
        active_runs = [run for run in runs if run.status in _ACTIVE_RUN_STATUSES]
        cycle = self._compute_cycle_state(lobby=lobby, runs=runs)
        if active_runs:
            lobby.set_running()
        elif cycle.phase in {"replay", "result"}:
            lobby.set_running()
        else:
            lobby.set_open()
            if lobby.last_scheduled_run_ids:
                lobby.set_last_scheduled_match_groups([])
        self._repository.save(lobby)
        self._clear_lobby_derived_caches(lobby_id)
        return lobby

    def run_matchmaking_cycle(self, lobby_id: str, requested_by: str, *, wait: bool = True) -> Lobby:
        with self._lobby_mutation(lobby_id, wait=wait) as acquired:
            if not acquired:
                return self.get_lobby(lobby_id)
            return self._run_matchmaking_cycle_locked(lobby_id=lobby_id, requested_by=requested_by)

    @contextmanager
    def _lobby_mutation(self, lobby_id: str, *, wait: bool = True) -> Iterator[bool]:
        """Serialize changes; presence can skip a busy lock and retry next tick."""
        local_lock = self._matchmaking_locks.setdefault(lobby_id, RLock())
        if not local_lock.acquire(blocking=wait):
            yield False
            return
        try:
            active = getattr(self._mutation_state, 'active_lobbies', set())
            if lobby_id in active:
                yield True
                return
            distributed_lock = None
            if self._matchmaking_lock_client is not None:
                # A burst of local waiters used to retake the lock between
                # every Redis poll from the other API process. Give it a poll
                # interval before this process can acquire the same lobby again.
                remaining = self._released_at.get(lobby_id, 0.0) + 1.5 * _LOCK_POLL_SECONDS - time.monotonic()
                if remaining > 0:
                    if not wait:
                        yield False
                        return
                    time.sleep(remaining)
                distributed_lock = self._matchmaking_lock_client.lock(
                    f"ai-game:training-lobby:{lobby_id}:matchmaking",
                    timeout=max(settings.matchmaking_lock_ttl_seconds, 1.0),
                    sleep=_LOCK_POLL_SECONDS,
                    blocking_timeout=max(settings.matchmaking_lock_blocking_timeout_seconds, 0.1),
                )
                if not distributed_lock.acquire(blocking=wait):
                    if wait:
                        raise InvariantViolationError("Лобби обновляется. Повторите действие.")
                    yield False
                    return
            active.add(lobby_id)
            self._mutation_state.active_lobbies = active
            try:
                yield True
            finally:
                active.remove(lobby_id)
                if distributed_lock is not None:
                    try:
                        distributed_lock.release()
                        self._released_at[lobby_id] = time.monotonic()
                    except Exception:
                        pass
        finally:
            local_lock.release()

    def defer_duel_maintenance(self, run: Run) -> bool:
        # Matchmaking scans SQL independently. Only batch redundant status and
        # archive refreshes here, never the result, replay, or queue delivery.
        if (self._duel_queue is None or run.run_kind is not RunKind.TRAINING_MATCH
                or not run.match_execution_id or run.match_primary_run_id != run.run_id
                or not run.lobby_id or not run.execution_options.get("duel_id")):
            return False
        self._clear_lobby_derived_caches(run.lobby_id)
        now = time.monotonic()
        with self._maintenance_lock:
            first, _ = self._duel_maintenance.get(run.lobby_id, (now, now))
            self._duel_maintenance[run.lobby_id] = (first, now)
        return True

    def flush_duel_maintenance(self) -> None:
        now = time.monotonic()
        with self._maintenance_lock:
            due = [lid for lid, (first, latest) in self._duel_maintenance.items()
                   if now - latest >= 1 or now - first >= 8]
        for lid in due:
            with self._maintenance_lock:
                # A new completion during this refresh must remain pending.
                previous = self._duel_maintenance.get(lid)
            try:
                with self.mutation(lid):
                    self.reconcile_training_lobby_status(lobby_id=lid)
                    self.cleanup_training_match_archive(lobby_id=lid)
            except NotFoundError:
                pass  # The lobby has been removed.
            except (ConflictError, InvariantViolationError):
                # A concurrent callback or a busy lobby can invalidate this
                # refresh. Keep it pending and continue with other lobbies.
                continue
            with self._maintenance_lock:
                if self._duel_maintenance.get(lid) == previous:
                    self._duel_maintenance.pop(lid, None)

    def run_due_matchmaking_cycles(
        self, requested_by: str = "system", *, batch_duels: bool = False,
    ) -> tuple[Lobby, ...]:
        advanced: list[Lobby] = []
        pending: dict[str, list[datetime]] = {}
        for run in self._execution.list_runs(
            run_kind=RunKind.TRAINING_MATCH, status=RunStatus.CREATED, include_result_payload=False,
        ):
            if _is_waiting_duel(run) and run.lobby_id:
                pending.setdefault(run.lobby_id, []).append(_datetime_or_none(run.created_at) or utc_now())
        now = utc_now()
        for lobby in self._repository.list():
            if lobby.kind is not LobbyKind.TRAINING:
                continue
            if lobby.status not in {LobbyStatus.OPEN, LobbyStatus.RUNNING}:
                continue
            arrivals = pending.get(lobby.lobby_id, [])
            has_pending_duel = bool(arrivals)
            # Do not take the lobby lock away from a burst of admissions to
            # schedule a partial batch. A lone pair never waits an extra tick.
            if (batch_duels and len(arrivals) > 2
                    and now - max(arrivals) < timedelta(milliseconds=450)
                    and now - min(arrivals) < timedelta(seconds=4)):
                continue
            if not has_pending_duel and not lobby.last_scheduled_run_ids and not any(state.ready for state in lobby.teams.values()):
                continue
            if not has_pending_duel and not lobby.last_scheduled_run_ids and not self._has_active_viewer(lobby):
                continue
            try:
                advanced.append(self.run_matchmaking_cycle(lobby_id=lobby.lobby_id, requested_by=requested_by))
            except InvariantViolationError:
                continue
        return tuple(advanced)

    def _run_matchmaking_cycle_locked(self, lobby_id: str, requested_by: str) -> Lobby:
        if requested_by != "system":
            self.mark_viewer_online(lobby_id=lobby_id, user_id=requested_by)
        lobby = self.get_lobby(lobby_id)
        if lobby.kind is not LobbyKind.TRAINING:
            raise InvariantViolationError("Matchmaking cycle доступен только для training лобби")
        self._expire_offline_queue(lobby, utc_now())
        if lobby.status in {LobbyStatus.PAUSED, LobbyStatus.STOPPED, LobbyStatus.UPDATING, LobbyStatus.CLOSED, LobbyStatus.DRAFT}:
            raise InvariantViolationError("В текущем статусе лобби матчмейкинг недоступен")

        game = self._game_catalog.get_game(lobby.game_id)
        runs = self._execution.list_runs(
            lobby_id=lobby.lobby_id,
            run_kind=RunKind.TRAINING_MATCH,
            include_result_payload=False,
        )
        if self._reconcile_terminal_shadow_runs(lobby_id=lobby.lobby_id, runs=runs):
            runs = self._execution.list_runs(
                lobby_id=lobby.lobby_id,
                run_kind=RunKind.TRAINING_MATCH,
                include_result_payload=False,
            )
        if self._dispatch_waiting_duels(lobby, runs):
            runs = self._execution.list_runs(lobby_id=lobby.lobby_id, run_kind=RunKind.TRAINING_MATCH, include_result_payload=False)
        duel_busy = {run.team_id for run in runs if run.execution_options.get("duel_id") and run.status in _ACTIVE_RUN_STATUSES}
        runs = [run for run in runs if not run.execution_options.get("duel_id")]
        active_runs = [run for run in runs if run.status in _ACTIVE_RUN_STATUSES]
        if active_runs and self._recover_stale_active_batch_runs(lobby=lobby, active_runs=active_runs):
            runs = self._execution.list_runs(
                lobby_id=lobby.lobby_id,
                run_kind=RunKind.TRAINING_MATCH,
                include_result_payload=False,
            )
            runs = [run for run in runs if not run.execution_options.get("duel_id")]
            active_runs = [run for run in runs if run.status in _ACTIVE_RUN_STATUSES]
        cycle = self._compute_cycle_state(lobby=lobby, runs=runs)
        busy_team_ids = {run.team_id for run in active_runs} | duel_busy
        if active_runs or cycle.phase in {"replay", "result"}:
            if active_runs:
                self._queue_recoverable_created_runs(lobby=lobby, active_runs=active_runs)
            lobby.set_running()
            self._repository.save(lobby)
            return lobby
        if lobby.last_scheduled_run_ids:
            lobby.set_last_scheduled_match_groups([])

        ready_team_ids = [
            state.team_id
            for state in lobby.teams.values()
            if state.ready and self.team_has_network(lobby, state.team_id)
        ]
        ready_team_ids = [team_id for team_id in ready_team_ids if team_id not in busy_team_ids]
        ready_team_ids.sort(key=lambda team_id: not self.is_team_online(lobby.teams[team_id]))

        scheduled_team_groups: list[list[str]] = []

        if game.is_multiplayer:
            min_players, max_players = game.match_player_bounds
            scheduled_team_groups = _partition_match_groups(
                ready_team_ids=ready_team_ids,
                min_players=min_players,
                max_players=max_players,
                recent_pair_counts=self._recent_training_match_pair_counts(runs=runs),
            )
            scheduled = {team_id for group in scheduled_team_groups for team_id in group}
            tail = [team_id for team_id in ready_team_ids if team_id not in scheduled]
            if tail and lobby.roster is None:
                offline = [
                    state.team_id for state in lobby.teams.values()
                    if not self.is_team_online(state) and state.team_id not in busy_team_ids
                    and state.team_id not in ready_team_ids
                    and self._team_workspace.evaluate_compatibility(
                        team_id=state.team_id, game_id=lobby.game_id,
                        version_id=lobby.game_version_id,
                    ).compatible
                ]
                SystemRandom().shuffle(offline)
                missing = min_players - len(tail)
                if len(offline) >= missing:
                    scheduled_team_groups.append(tail + offline[:missing])
        else:
            # single_task не должен работать через lobby matchmaking.
            raise InvariantViolationError("single_task игра не поддерживает lobby matchmaking")

        if scheduled_team_groups and not self._has_active_viewer(lobby):
            lobby.set_open()
            self._repository.save(lobby)
            return lobby

        scheduled_run_ids: list[str] = []
        scheduled_match_groups: list[list[str]] = []
        for team_ids in scheduled_team_groups:
            group_run_ids = self._create_training_match_runs(
                lobby=lobby,
                team_ids=team_ids,
                requested_by=requested_by,
            )
            scheduled_match_groups.append(group_run_ids)
            scheduled_run_ids.extend(group_run_ids)

        if scheduled_run_ids:
            lobby.set_running()
            lobby.set_last_scheduled_match_groups(scheduled_match_groups)
            self._repository.save(lobby)
            self._queue_scheduled_match_groups(lobby=lobby, match_groups=scheduled_match_groups)
        else:
            if active_runs:
                lobby.set_running()
                self._repository.save(lobby)
                return lobby
            else:
                lobby.set_open()
                lobby.set_last_scheduled_match_groups([])
            self._repository.save(lobby)

        return lobby

    def _queue_scheduled_match_groups(self, *, lobby: Lobby, match_groups: list[list[str]]) -> None:
        run_ids = [run_id for group in match_groups for run_id in group]
        try:
            for group in match_groups:
                if not group:
                    continue
                self._execution.queue_match_group(group)
        except (ExternalServiceError, InvariantViolationError) as exc:
            self._cancel_unqueued_batch_runs(run_ids=run_ids, message=f"matchmaking_queue_failed: {exc}")
            lobby.set_last_scheduled_match_groups([])
            lobby.set_open()
            self._repository.save(lobby)
            raise InvariantViolationError("Не удалось поставить матчи лобби в очередь выполнения") from exc

    def _queue_recoverable_created_runs(self, *, lobby: Lobby, active_runs: list[Run]) -> None:
        current_run_ids = set(lobby.last_scheduled_run_ids)
        if not current_run_ids:
            return
        created_current_runs = [
            run
            for run in active_runs
            if run.run_id in current_run_ids and run.status is RunStatus.CREATED
        ]
        if not created_current_runs:
            return
        non_created_current_active = [
            run
            for run in active_runs
            if run.run_id in current_run_ids and run.status is not RunStatus.CREATED
        ]
        if non_created_current_active:
            return
        created_run_ids = {run.run_id for run in created_current_runs}
        match_groups = [
            [run_id for run_id in group if run_id in created_run_ids]
            for group in self._current_match_groups(lobby)
        ]
        self._queue_scheduled_match_groups(
            lobby=lobby,
            match_groups=[group for group in match_groups if group],
        )

    def _recover_stale_active_batch_runs(self, *, lobby: Lobby, active_runs: list[Run]) -> bool:
        current_run_ids = set(lobby.last_scheduled_run_ids)
        if not current_run_ids:
            return False
        current_active_runs = [run for run in active_runs if run.run_id in current_run_ids]
        if not current_active_runs:
            return False
        if any(run.status is RunStatus.CREATED for run in current_active_runs):
            return False

        now = utc_now()
        stale_before = now - _TRAINING_LOBBY_STALE_ACTIVE_RUN_TIMEOUT
        for run in current_active_runs:
            activity_at = (
                _datetime_or_none(run.started_at)
                or _datetime_or_none(run.queued_at)
                or _datetime_or_none(run.created_at)
            )
            if activity_at is None or activity_at >= stale_before:
                return False

        online_workers = [worker for worker in self._execution.list_workers() if worker.status is WorkerStatus.ONLINE]
        if not online_workers:
            return False
        if any(worker.capacity_available < worker.capacity_total for worker in online_workers):
            return False

        online_workers_by_id = {worker.worker_id: worker for worker in online_workers}
        stale_worker_before = now - _TRAINING_LOBBY_STALE_WORKER_HEARTBEAT_TIMEOUT
        for run in current_active_runs:
            if run.status is not RunStatus.RUNNING:
                continue
            if not run.worker_id:
                return False
            worker = online_workers_by_id.get(run.worker_id)
            if worker is None:
                continue
            last_heartbeat = _datetime_or_none(worker.last_heartbeat_at)
            if last_heartbeat is None or last_heartbeat >= stale_worker_before:
                return False

        canceled_run_ids = set()
        for run in current_active_runs:
            try:
                self._execution.cancel_run(run.run_id, message="stale_after_backend_restart")
            except InvariantViolationError:
                continue
            canceled_run_ids.add(run.run_id)
        if not canceled_run_ids:
            return False
        self._remove_canceled_groups_from_lobby(lobby=lobby, canceled_run_ids=canceled_run_ids)
        self._repository.save(lobby)
        self._clear_lobby_derived_caches(lobby.lobby_id)
        return True

    def finish_shadow_match_runs(self, primary_run: Run, payload: dict[str, object]) -> list[Run]:
        if primary_run.run_kind is not RunKind.TRAINING_MATCH or primary_run.lobby_id is None:
            return []
        shadow_runs = self._shadow_match_runs(primary_run)
        finished: list[Run] = []
        for shadow_run in shadow_runs:
            if shadow_run.status not in _ACTIVE_RUN_STATUSES:
                continue
            if not self._execution.is_shadow_of(shadow_run, primary_run.run_id):
                continue
            try:
                finished.append(self._execution.finish_run(shadow_run.run_id, _compact_shadow_payload(payload)))
            except InvariantViolationError:
                continue
        if finished:
            self._clear_lobby_derived_caches(primary_run.lobby_id)
        return finished

    def fail_shadow_match_runs(self, primary_run: Run, message: str) -> list[Run]:
        if primary_run.run_kind is not RunKind.TRAINING_MATCH or primary_run.lobby_id is None:
            return []
        shadow_runs = self._shadow_match_runs(primary_run)
        failed: list[Run] = []
        for shadow_run in shadow_runs:
            if shadow_run.status not in _ACTIVE_RUN_STATUSES:
                continue
            if not self._execution.is_shadow_of(shadow_run, primary_run.run_id):
                continue
            try:
                failed.append(self._execution.fail_run(shadow_run.run_id, message))
            except InvariantViolationError:
                continue
        if failed:
            self._clear_lobby_derived_caches(primary_run.lobby_id)
        return failed

    def cancel_shadow_match_runs(self, primary_run: Run, message: str) -> list[Run]:
        if primary_run.run_kind is not RunKind.TRAINING_MATCH or primary_run.lobby_id is None:
            return []
        waiting_duel = bool(primary_run.execution_options.get("duel_id") and primary_run.match_execution_id is None)
        shadow_runs = ([run for run in self._execution.list_runs(
            lobby_id=primary_run.lobby_id, run_kind=RunKind.TRAINING_MATCH, include_result_payload=False,
        ) if run.run_id != primary_run.run_id
            and run.execution_options.get("duel_id") == primary_run.execution_options["duel_id"]]
            if waiting_duel else self._shadow_match_runs(primary_run))
        canceled: list[Run] = []
        for shadow_run in shadow_runs:
            if shadow_run.status not in _ACTIVE_RUN_STATUSES:
                continue
            if not waiting_duel and not self._execution.is_shadow_of(shadow_run, primary_run.run_id):
                continue
            try:
                canceled.append(self._execution.cancel_run(shadow_run.run_id, message=message))
            except InvariantViolationError:
                continue
        if canceled:
            self._clear_lobby_derived_caches(primary_run.lobby_id)
        return canceled

    def _shadow_match_runs(self, primary_run: Run) -> list[Run]:
        if primary_run.lobby_id is None:
            return []
        group_run_ids: list[str] = []
        match = self._execution.get_match_execution_for_run(primary_run, include_result_payload=False)
        if match is not None and primary_run.run_id in match.run_ids:
            group_run_ids = list(match.run_ids)
        if len(group_run_ids) <= 1:
            try:
                lobby = self.get_lobby(primary_run.lobby_id)
            except NotFoundError:
                return []
            group_run_ids = []
            for group in lobby.last_scheduled_match_groups:
                if primary_run.run_id in group:
                    group_run_ids = list(group)
                    break
        if len(group_run_ids) <= 1:
            return []
        runs: list[Run] = []
        for run_id in group_run_ids:
            if run_id == primary_run.run_id:
                continue
            try:
                runs.append(self._execution.get_run(run_id))
            except NotFoundError:
                continue
        return runs

    def _reconcile_terminal_shadow_runs(self, *, lobby_id: str, runs: list[Run]) -> bool:
        runs_by_id = {run.run_id: run for run in runs}
        changed = False
        for shadow_run in runs:
            if shadow_run.status not in _ACTIVE_RUN_STATUSES:
                continue
            primary_run_id = self._execution.primary_run_id_for_shadow(shadow_run)
            if primary_run_id is None or primary_run_id == shadow_run.run_id:
                continue
            primary_run = runs_by_id.get(primary_run_id)
            if primary_run is None:
                try:
                    primary_run = self._execution.get_run(primary_run_id, include_result_payload=False)
                except NotFoundError:
                    continue
            try:
                if primary_run.status is RunStatus.FINISHED:
                    primary_with_payload = (
                        primary_run
                        if primary_run.result_payload is not None
                        else self._execution.get_run(primary_run.run_id)
                    )
                    payload = primary_with_payload.result_payload if isinstance(primary_with_payload.result_payload, dict) else {}
                    if not payload:
                        continue
                    self._execution.finish_run(shadow_run.run_id, _compact_shadow_payload(payload))
                    changed = True
                elif primary_run.status in {RunStatus.FAILED, RunStatus.TIMEOUT, RunStatus.CANCELED}:
                    self._execution.cancel_run(
                        shadow_run.run_id,
                        message=f"primary_run_{primary_run.status.value}",
                    )
                    changed = True
            except (InvariantViolationError, NotFoundError):
                continue
        if changed:
            self._clear_lobby_derived_caches(lobby_id)
        return changed

    def _cancel_unqueued_batch_runs(self, *, run_ids: list[str], message: str) -> None:
        for run_id in run_ids:
            try:
                run = self._execution.get_run(run_id)
            except NotFoundError:
                continue
            if run.status in _ACTIVE_RUN_STATUSES:
                try:
                    self._execution.cancel_run(run_id, message=message)
                except InvariantViolationError:
                    continue

    @_serialize_lobby_mutation
    def switch_game_version(self, lobby_id: str, version_id: str) -> Lobby:
        lobby = self.get_lobby(lobby_id)
        target_version = self._game_catalog.get_version(game_id=lobby.game_id, version_id=version_id)
        if target_version.team_play != self._game_catalog.get_version(lobby.game_id, lobby.game_version_id).team_play:
            raise InvariantViolationError("Изменились правила состава. Создайте новое лобби")
        self._game_catalog.assert_compatible_slot_schema(
            game_id=lobby.game_id,
            current_version_id=lobby.game_version_id,
            target_version_id=target_version.version_id,
        )

        active_lobby_runs = self._execution.list_runs(
            lobby_id=lobby.lobby_id,
            run_kind=RunKind.TRAINING_MATCH,
            include_result_payload=False,
        )
        for run in active_lobby_runs:
            if run.status in _ACTIVE_RUN_STATUSES:
                self._execution.cancel_run(run.run_id, message="canceled_by_game_update")

        lobby.start_updating()
        lobby.set_game_version(target_version.version_id)

        compatibility: dict[str, tuple[bool, str | None]] = {}
        for team_id in lobby.teams:
            result = self._team_workspace.evaluate_compatibility(
                team_id=team_id,
                game_id=lobby.game_id,
                version_id=target_version.version_id,
            )
            if result.compatible:
                compatibility[team_id] = (True, None)
            else:
                compatibility[team_id] = (
                    False,
                    "Не заполнены обязательные слоты: " + ", ".join(result.missing_required_slots),
                )

        lobby.revalidate_ready_states(compatibility_by_team=compatibility)
        lobby.finish_updating()
        self._repository.save(lobby)
        return lobby

    def _create_training_match_runs(self, lobby: Lobby, team_ids: list[str], requested_by: str) -> list[str]:
        run_ids: list[str] = []
        for team_id in team_ids:
            run = self._execution.create_run(
                CreateRunInput(
                    team_id=team_id,
                    game_id=lobby.game_id,
                    requested_by=requested_by,
                    run_kind=RunKind.TRAINING_MATCH,
                    lobby_id=lobby.lobby_id,
                    version_id=lobby.game_version_id,
                )
            )
            run_ids.append(run.run_id)
        return run_ids

    def _compute_cycle_state(self, lobby: Lobby, runs: list[Run]) -> _LobbyCycleState:
        runs_by_id = {run.run_id: run for run in runs}
        groups = self._current_match_groups(lobby)
        current_match_groups: tuple[LobbyMatchGroupView, ...] = ()
        if groups:
            current_match_groups = tuple(
                self._build_match_group_view(
                    group_id=f"current-{index}",
                    batch_id=self._batch_id_for_groups(groups=groups, runs_by_id=runs_by_id),
                    run_ids=group,
                    runs_by_id=runs_by_id,
                    archived=False,
                    replay_started_at=None,
                    replay_frame_index=0,
                )
                for index, group in enumerate(groups)
            )

        current_run_ids = [run_id for group in groups for run_id in group]
        current_runs = [runs_by_id[run_id] for run_id in current_run_ids if run_id in runs_by_id]
        active_runs = [run for run in current_runs if run.status in _ACTIVE_RUN_STATUSES]
        if active_runs:
            started_at = min((_datetime_or_none(run.created_at) for run in active_runs), default=None)
            return _LobbyCycleState(
                phase="simulation",
                phase_label="Симуляция",
                message="Матчи выполняются параллельно.",
                started_at=started_at,
                replay_started_at=None,
                replay_until=None,
                result_until=None,
                replay_frame_index=0,
                replay_frame_count=max((group.replay_frame_count for group in current_match_groups), default=0),
                winner_team_ids=(),
                current_match_groups=current_match_groups,
            )

        if current_runs and all(run.status in _REPLAYABLE_RUN_STATUSES for run in current_runs):
            terminal_runs = [self._ensure_payload(run) for run in current_runs]
            replay_started_at = max(
                (_datetime_or_none(run.finished_at) for run in terminal_runs),
                default=None,
            )
            frame_ms = self._frame_ms(lobby)
            timings = {run.run_id: replay_timing(run, frame_ms) for run in terminal_runs}
            timing = max(timings.values(), key=lambda item: item.duration_ms)
            replay_frame_count = timing.frame_count
            replay_seconds = max(1.0, timing.duration_ms / 1000)
            replay_until = replay_started_at + timedelta(seconds=replay_seconds) if replay_started_at else None
            result_until = replay_until + timedelta(seconds=_LOBBY_RESULT_SECONDS) if replay_until else None
            now = utc_now()
            if replay_started_at and replay_until and now < replay_until:
                elapsed_ms = (now - replay_started_at) / MILLISECOND
                frame_index = timing.index_at(elapsed_ms)
                current_match_groups = tuple(
                    self._build_match_group_view(
                        group_id=f"current-{index}",
                        batch_id=self._batch_id_for_groups(groups=groups, runs_by_id=runs_by_id),
                        run_ids=group,
                        runs_by_id={run.run_id: run for run in terminal_runs},
                        archived=False,
                        replay_started_at=replay_started_at,
                        replay_frame_index=max(
                            (timings[rid] for rid in group if rid in timings),
                            key=lambda item: item.duration_ms, default=timing,
                        ).index_at(elapsed_ms),
                    )
                    for index, group in enumerate(groups)
                )
                return _LobbyCycleState(
                    phase="replay",
                    phase_label="Идет реплей",
                    message="Показываем матчи этого запуска, следующий цикл начнется после реплея.",
                    started_at=self._batch_started_at(groups=groups, runs_by_id=runs_by_id),
                    replay_started_at=replay_started_at,
                    replay_until=replay_until,
                    result_until=result_until,
                    replay_frame_index=frame_index,
                    replay_frame_count=replay_frame_count,
                    winner_team_ids=self._winner_team_ids_for_groups(
                        groups=groups,
                        runs_by_id={run.run_id: run for run in terminal_runs},
                    ),
                    current_match_groups=current_match_groups,
                )
            if result_until and now < result_until:
                terminal_runs_by_id = {run.run_id: run for run in terminal_runs}
                winner_team_ids = self._winner_team_ids_for_groups(groups=groups, runs_by_id=terminal_runs_by_id)
                return _LobbyCycleState(
                    phase="result",
                    phase_label="Результат",
                    message="Победитель: " + (", ".join(self._team_label(team_id) for team_id in winner_team_ids) if winner_team_ids else "не определен"),
                    started_at=self._batch_started_at(groups=groups, runs_by_id=runs_by_id),
                    replay_started_at=replay_started_at,
                    replay_until=replay_until,
                    result_until=result_until,
                    replay_frame_index=max(0, replay_frame_count - 1),
                    replay_frame_count=replay_frame_count,
                    winner_team_ids=winner_team_ids,
                    current_match_groups=current_match_groups,
                )

        ready_count = sum(1 for state in lobby.teams.values() if state.ready)
        min_players = 2
        try:
            game = self._game_catalog.get_game(lobby.game_id)
            if game.is_multiplayer:
                min_players = game.match_player_bounds[0]
        except (NotFoundError, InvariantViolationError):
            pass
        if ready_count < min_players:
            return _LobbyCycleState(
                phase="waiting_players",
                phase_label="Ожидание игроков",
                message=f"Нужно минимум {min_players} готовых игроков для следующего матча.",
                started_at=None,
                replay_started_at=None,
                replay_until=None,
                result_until=None,
                replay_frame_index=0,
                replay_frame_count=0,
                winner_team_ids=(),
                current_match_groups=(),
            )
        if not self._has_active_viewer(lobby):
            return _LobbyCycleState(
                phase="waiting_viewer",
                phase_label="Ожидание зрителя",
                message="Матчи продолжатся, когда кто-нибудь откроет лобби.",
                started_at=None,
                replay_started_at=None,
                replay_until=None,
                result_until=None,
                replay_frame_index=0,
                replay_frame_count=0,
                winner_team_ids=(),
                current_match_groups=(),
            )
        return _LobbyCycleState(
            phase="waiting_players",
            phase_label="Ожидание игроков",
            message="Готовим следующий запуск.",
            started_at=None,
            replay_started_at=None,
            replay_until=None,
            result_until=None,
            replay_frame_index=0,
            replay_frame_count=0,
            winner_team_ids=(),
            current_match_groups=(),
        )

    def _current_match_groups(self, lobby: Lobby) -> list[list[str]]:
        if lobby.last_scheduled_match_groups:
            return [list(group) for group in lobby.last_scheduled_match_groups if group]
        if lobby.last_scheduled_run_ids:
            return [list(lobby.last_scheduled_run_ids)]
        return []

    @staticmethod
    def _recent_training_match_pair_counts(*, runs: list[Run], limit: int = 60) -> dict[tuple[str, str], int]:
        runs_by_match: dict[str, list[Run]] = {}
        for run in runs:
            if run.run_kind is not RunKind.TRAINING_MATCH:
                continue
            match_id = run.match_primary_run_id or run.run_id
            runs_by_match.setdefault(match_id, []).append(run)

        def match_started_at(items: list[Run]) -> datetime:
            values = [_datetime_or_none(run.created_at) for run in items]
            fallback = datetime.min.replace(tzinfo=utc_now().tzinfo)
            return min((value for value in values if value is not None), default=fallback)

        recent_matches = sorted(runs_by_match.values(), key=match_started_at, reverse=True)[:limit]
        pair_counts: dict[tuple[str, str], int] = {}
        for recency_index, match_runs in enumerate(recent_matches):
            team_ids = sorted({run.team_id for run in match_runs})
            weight = max(1, limit - recency_index)
            for index, left in enumerate(team_ids):
                for right in team_ids[index + 1 :]:
                    key = _team_pair_key(left, right)
                    pair_counts[key] = pair_counts.get(key, 0) + weight
        return pair_counts

    def _archived_match_run_id_groups(self, *, lobby: Lobby, runs: list[Run]) -> list[list[str]]:
        if not runs:
            return []
        duels: dict[str, list[str]] = {}
        for run in runs:
            if duel_id := run.execution_options.get("duel_id"):
                duels.setdefault(str(duel_id), []).append(run.run_id)
        if duels:
            normal = [run for run in runs if not run.execution_options.get("duel_id")]
            groups = list(duels.values()) + self._archived_match_run_id_groups(lobby=lobby, runs=normal)
            by_id = {run.run_id: run for run in runs}
            return sorted(groups, key=lambda group: max(by_id[rid].created_at for rid in group), reverse=True)
        game = self._game_catalog.get_game(lobby.game_id)
        max_players = game.match_player_bounds[1] if game.is_multiplayer else 2
        min_datetime = datetime.min.replace(tzinfo=utc_now().tzinfo)
        sorted_runs = sorted(runs, key=lambda run: _datetime_or_none(run.created_at) or min_datetime, reverse=True)
        signature_groups = self._archived_signature_match_run_id_groups(sorted_runs=sorted_runs, max_players=max_players)
        if signature_groups is not None:
            unsigned_runs = [run for run in sorted_runs if self._payload_team_signature(run) is None]
            groups = signature_groups + self._archived_time_match_run_id_groups(
                sorted_runs=unsigned_runs,
                max_players=max_players,
            )
            runs_by_id = {run.run_id: run for run in sorted_runs}
            return sorted(
                groups,
                key=lambda group: self._batch_started_at(groups=[group], runs_by_id=runs_by_id) or min_datetime,
                reverse=True,
            )

        return self._archived_time_match_run_id_groups(sorted_runs=sorted_runs, max_players=max_players)

    def _archived_signature_match_run_id_groups(self, *, sorted_runs: list[Run], max_players: int) -> list[list[str]] | None:
        close_seconds = 2.0
        buckets_by_signature: dict[tuple[str, ...], list[list[Run]]] = {}
        groups: list[list[Run]] = []
        expected_size_by_group: dict[int, int] = {}
        saw_signature = False
        for run in sorted_runs:
            signature = self._payload_team_signature(run)
            if signature is None:
                continue
            saw_signature = True
            expected_size = min(max_players, len(signature))
            buckets = buckets_by_signature.setdefault(signature, [])
            target = next(
                (
                    bucket
                    for bucket in buckets
                    if len(bucket) < expected_size
                    and all(item.team_id != run.team_id for item in bucket)
                    and self._runs_are_close_enough_for_archive_group(
                        previous=bucket[-1],
                        current=run,
                        close_seconds=close_seconds,
                    )
                ),
                None,
            )
            if target is None:
                target = []
                buckets.append(target)
                groups.append(target)
                expected_size_by_group[id(target)] = expected_size
            target.append(run)
        if not saw_signature:
            return None
        return [
            [run.run_id for run in group]
            for group in groups
            if len(group) == expected_size_by_group.get(id(group), len(group))
        ]

    @staticmethod
    def _runs_are_close_enough_for_archive_group(*, previous: Run, current: Run, close_seconds: float) -> bool:
        previous_created_at = _datetime_or_none(previous.created_at)
        created_at = _datetime_or_none(current.created_at)
        if previous_created_at is None or created_at is None:
            return False
        return abs((previous_created_at - created_at).total_seconds()) <= close_seconds

    @staticmethod
    def _archived_time_match_run_id_groups(*, sorted_runs: list[Run], max_players: int) -> list[list[str]]:
        groups: list[list[str]] = []
        current: list[Run] = []
        close_seconds = 2.0
        for run in sorted_runs:
            previous = current[-1] if current else None
            if previous is not None:
                previous_created_at = _datetime_or_none(previous.created_at)
                created_at = _datetime_or_none(run.created_at)
                if (
                    len(current) >= max_players
                    or previous_created_at is None
                    or created_at is None
                    or abs((previous_created_at - created_at).total_seconds()) > close_seconds
                ):
                    groups.append([item.run_id for item in current])
                    current = []
            current.append(run)
        if current:
            groups.append([item.run_id for item in current])
        return groups

    @staticmethod
    def _payload_team_signature(run: Run) -> tuple[str, ...] | None:
        payload = _run_result_metadata(run)
        metrics = payload.get("metrics")
        metrics_dict = metrics if isinstance(metrics, dict) else {}
        team_ids: set[str] = set()

        for participant_key in ("match_participants", "participants"):
            participants = payload.get(participant_key)
            if isinstance(participants, list):
                for item in participants:
                    if not isinstance(item, dict):
                        continue
                    team_id = item.get("team_id")
                    if team_id:
                        team_ids.add(str(team_id))
                if len(team_ids) > 1:
                    return tuple(sorted(team_ids))

        for source in (payload, metrics_dict):
            for key in ("scores", "placements"):
                value = source.get(key)
                if isinstance(value, dict):
                    team_ids.update(str(team_id) for team_id in value.keys() if team_id)
        if len(team_ids) <= 1:
            return None
        return tuple(sorted(team_ids))

    def _build_archived_match_group_views(
        self,
        *,
        lobby: Lobby,
        runs: list[Run],
        limit: int,
    ) -> tuple[LobbyMatchGroupView, ...]:
        if not runs:
            return ()
        runs_with_payload = self._finished_runs_with_payload_cached(lobby=lobby, runs=runs)
        groups = self._archived_match_run_id_groups(lobby=lobby, runs=runs_with_payload)
        runs_by_id = {run.run_id: run for run in runs_with_payload}
        return tuple(
            self._build_match_group_view(
                group_id=f"archive-{index}",
                batch_id=self._batch_id_for_groups(groups=[group], runs_by_id=runs_by_id),
                run_ids=group,
                runs_by_id=runs_by_id,
                archived=True,
                replay_started_at=None,
                replay_frame_index=0,
            )
            for index, group in enumerate(groups[:limit])
        )

    def _build_archived_match_group_views_cached(
        self,
        *,
        lobby: Lobby,
        runs: list[Run],
        limit: int,
    ) -> tuple[LobbyMatchGroupView, ...]:
        signature = (self._finished_runs_signature(lobby=lobby, runs=runs), limit)
        cached = self._archived_match_groups_cache.get(lobby.lobby_id)
        if cached is not None and cached[0] == signature:
            return cached[1]

        groups = self._build_archived_match_group_views(lobby=lobby, runs=runs, limit=limit)
        self._archived_match_groups_cache[lobby.lobby_id] = (signature, groups)
        return groups

    def _build_match_group_view(
        self,
        *,
        group_id: str,
        batch_id: str,
        run_ids: list[str],
        runs_by_id: dict[str, Run],
        archived: bool,
        replay_started_at: datetime | None,
        replay_frame_index: int,
    ) -> LobbyMatchGroupView:
        runs = [runs_by_id[run_id] for run_id in run_ids if run_id in runs_by_id]
        payload_runs = [self._ensure_payload(run) if run.status in _REPLAYABLE_RUN_STATUSES else run for run in runs]
        statuses = {run.status for run in runs}
        if runs and all(_is_waiting_duel(run) for run in runs):
            status = "queued"
        elif statuses & _ACTIVE_RUN_STATUSES:
            status = "simulation"
        elif archived:
            status = "finished"
        elif statuses and statuses <= _REPLAYABLE_RUN_STATUSES:
            status = "replay" if replay_started_at is not None else "result"
        else:
            status = "pending"
        started_at = min(
            (value for run in runs if (value := _datetime_or_none(run.created_at)) is not None),
            default=None,
        )
        finished_at = max(
            (value for run in runs if (value := _datetime_or_none(run.finished_at)) is not None),
            default=None,
        )
        frame_count = max((self._replay_frames_count(run) for run in payload_runs), default=1)
        options = runs[0].execution_options if runs else {}
        return LobbyMatchGroupView(
            participant_names={options["bot_team_id"]: options["bot_name"]} if options.get("bot_team_id") else {},
            kind="practice" if options.get("practice") else "duel" if options.get("duel_id") else "training",
            group_id=group_id,
            batch_id=batch_id,
            run_ids=tuple(run.run_id for run in runs),
            team_ids=tuple(run.team_id for run in runs),
            status=status,
            started_at=started_at,
            finished_at=finished_at,
            replay_frame_count=frame_count,
            replay_frame_index=max(0, min(replay_frame_index, frame_count - 1)),
            winner_team_ids=self._winner_team_ids(payload_runs),
            scores_by_team=self._scores_by_team(payload_runs),
        )

    def _batch_id_for_groups(self, *, groups: list[list[str]], runs_by_id: dict[str, Run]) -> str:
        started_at = self._batch_started_at(groups=groups, runs_by_id=runs_by_id)
        return started_at.isoformat() if started_at else "-".join(run_id for group in groups for run_id in group)

    @staticmethod
    def _batch_started_at(*, groups: list[list[str]], runs_by_id: dict[str, Run]) -> datetime | None:
        return min(
            (
                created_at
                for group in groups
                for run_id in group
                if (created_at := _datetime_or_none(runs_by_id.get(run_id).created_at if runs_by_id.get(run_id) else None))
                is not None
            ),
            default=None,
        )

    def _ensure_payload(self, run: Run) -> Run:
        if run.result_payload is not None:
            return run
        if run.result_summary is not None:
            return replace(run, result_payload=dict(run.result_summary))
        if run.status not in _TERMINAL_RUN_STATUSES:
            return run
        return self._execution.get_run(run.run_id)

    def _has_active_viewer(self, lobby: Lobby) -> bool:
        if self._viewer_presence is not None:
            return self._viewer_presence.is_online(lobby.lobby_id)
        last_seen = self._last_viewer_seen_at.get(lobby.lobby_id)
        return (
            last_seen is not None
            and (utc_now() - last_seen).total_seconds() <= _LOBBY_ONLINE_VIEWER_TTL_SECONDS
        ) or any(self.is_team_online(state) for state in lobby.teams.values())

    def team_has_network(self, lobby: Lobby, team_id: str) -> bool:
        if not lobby.fair_mode:
            return True
        from training_lobby.application.guard import team_has_network
        team = self._team_workspace.get_team(team_id)
        if lobby.roster is not None and not self.is_demo_bot(team_id):
            return all(team_has_network(lobby, member) for member in team.lineup["authors"].values())
        return team_has_network(lobby, team.captain_user_id)

    def is_demo_bot(self, team_id: str) -> bool:
        cached = self._demo_bot_cache.get(team_id)
        if cached is None:
            cached = self._team_workspace.get_team(team_id).captain_user_id.startswith("bot:")
            self._demo_bot_cache[team_id] = cached
        return cached

    @staticmethod
    def is_team_online(state: LobbyTeamState) -> bool:
        return state.last_seen_at is not None and (utc_now() - state.last_seen_at).total_seconds() <= _LOBBY_ONLINE_VIEWER_TTL_SECONDS

    def _expire_offline_queue(self, lobby: Lobby, now: datetime) -> None:
        changed = False
        for state in lobby.teams.values():
            if not state.ready or self.is_demo_bot(state.team_id):
                continue
            seen = max((at for at in (state.last_seen_at, state.queued_at) if at is not None), default=None)
            if state.ready and seen is None:
                state.queued_at = now
                changed = True
            if state.ready and seen is not None and (now - seen).total_seconds() >= 600:
                state.ready = False
                state.blocker_reason = "Выведен из очереди: 10 минут офлайн"
                state.queued_at = None
                changed = True
        if changed:
            self._repository.save(lobby)

    def _winner_team_ids(self, runs: list[Run]) -> tuple[str, ...]:
        winner = self._single_winner_team_id(runs)
        return () if winner is None else (winner,)

    def _scores_by_team(self, runs: list[Run]) -> dict[str, float]:
        scores: dict[str, float] = {}
        group_team_ids = {run.team_id for run in runs}
        for run in runs:
            payload = _run_result_metadata(run)
            metrics = payload.get("metrics")
            metrics_dict = metrics if isinstance(metrics, dict) else {}
            payload_scores = payload.get("scores")
            metrics_scores = metrics_dict.get("scores")
            for source in (payload_scores, metrics_scores):
                if not isinstance(source, dict):
                    continue
                for team_id, raw_score in source.items():
                    if team_id not in group_team_ids or not isinstance(raw_score, (int, float)):
                        continue
                    scores[team_id] = max(scores.get(team_id, float(raw_score)), float(raw_score))
            own_score = self._extract_score(payload=payload, metrics=metrics_dict, team_id=run.team_id)
            if own_score is not None:
                scores[run.team_id] = max(scores.get(run.team_id, own_score), own_score)
        return scores

    def _winner_team_ids_for_groups(self, *, groups: list[list[str]], runs_by_id: dict[str, Run]) -> tuple[str, ...]:
        winners: list[str] = []
        for group in groups:
            winner = self._single_winner_team_id([runs_by_id[run_id] for run_id in group if run_id in runs_by_id])
            if winner is not None:
                winners.append(winner)
        return tuple(dict.fromkeys(winners))

    def _single_winner_team_id(self, runs: list[Run]) -> str | None:
        if any(isinstance((metrics := _run_result_metadata(run).get("metrics")), dict) and metrics.get("draw") is True for run in runs):
            return None
        group_team_ids = {run.team_id for run in runs}
        placements_by_team: dict[str, int] = {}
        scored: dict[str, float] = {}
        for run in runs:
            payload = _run_result_metadata(run)
            metrics = payload.get("metrics")
            metrics_dict = metrics if isinstance(metrics, dict) else {}
            placements = payload.get("placements")
            if not isinstance(placements, dict):
                placements = metrics_dict.get("placements")
            if isinstance(placements, dict):
                for team_id, raw_place in placements.items():
                    if team_id not in group_team_ids or not isinstance(raw_place, int):
                        continue
                    previous = placements_by_team.get(team_id)
                    placements_by_team[team_id] = raw_place if previous is None else min(previous, raw_place)
            score = self._extract_score(payload=payload, metrics=metrics_dict, team_id=run.team_id)
            if score is not None:
                scored[run.team_id] = score

        if placements_by_team:
            best_place = min(placements_by_team.values())
            placed_winners = [team_id for team_id, place in placements_by_team.items() if place == best_place]
            if len(placed_winners) == 1:
                return placed_winners[0]

        score_map = self._scores_by_team(runs)
        scored_candidates = score_map or scored
        if scored_candidates:
            best = max(scored_candidates.values())
            scored_winners = [team_id for team_id, score in scored_candidates.items() if score == best]
            return scored_winners[0] if len(scored_winners) == 1 else None

        if placements_by_team:
            best_place = min(placements_by_team.values())
            placed_winners = [team_id for team_id, place in placements_by_team.items() if place == best_place]
            return placed_winners[0] if len(placed_winners) == 1 else None
        return None

    def _team_sort_key(self, team_id: str) -> tuple[str, str]:
        try:
            team = self._team_workspace.get_team(team_id)
        except NotFoundError:
            return (team_id.casefold(), team_id)
        label = team.name or team.captain_user_id or team_id
        return (label.casefold(), team_id)

    def _team_label(self, team_id: str) -> str:
        try:
            team = self._team_workspace.get_team(team_id)
        except NotFoundError:
            return team_id
        return team.name or team.captain_user_id or team_id

    @staticmethod
    def _replay_frames_count(run: Run) -> int:
        payload = run.result_payload if isinstance(run.result_payload, dict) else {}
        replay_frame_count = payload.get("replay_frame_count")
        if isinstance(replay_frame_count, int) and replay_frame_count > 0:
            return replay_frame_count
        frames = payload.get("frames")
        if isinstance(frames, list) and frames:
            return len(frames)
        return 1

    def _collect_participant_stats_cached(self, lobby: Lobby, runs: list[Run]) -> tuple[LobbyParticipantStats, ...]:
        signature = self._finished_runs_signature(lobby=lobby, runs=runs)
        cached = self._participant_stats_cache.get(lobby.lobby_id)
        if cached is not None and cached[0] == signature:
            return cached[1]

        runs_with_payload = self._finished_runs_with_payload_cached(lobby=lobby, runs=runs)
        stats = self._collect_participant_stats(lobby=lobby, runs=runs_with_payload)
        self._participant_stats_cache[lobby.lobby_id] = (signature, stats)
        return stats

    def _finished_runs_with_payload_cached(self, *, lobby: Lobby, runs: list[Run]) -> list[Run]:
        signature = self._finished_runs_signature(lobby=lobby, runs=runs)
        cached = self._finished_runs_payload_cache.get(lobby.lobby_id)
        if cached is not None and cached[0] == signature:
            return cached[1]

        runs_with_payload: list[Run] = []
        for run in runs:
            if run.result_payload is not None or run.status is not RunStatus.FINISHED:
                runs_with_payload.append(run)
                continue
            if run.result_summary is not None:
                runs_with_payload.append(replace(run, result_payload=dict(run.result_summary)))
                continue
            try:
                runs_with_payload.append(self._execution.get_run(run.run_id))
            except NotFoundError:
                # Archive cleanup can delete old runs while a lobby stream is
                # building its live view. Treat that race as a stale archive row
                # instead of crashing the SSE response and retrying every tick.
                continue
        self._finished_runs_payload_cache[lobby.lobby_id] = (signature, runs_with_payload)
        return runs_with_payload

    def _finished_runs_signature(self, *, lobby: Lobby, runs: list[Run]) -> object:
        return (
            tuple(
                sorted(
                    (
                        run.run_id,
                        run.status.value,
                        _datetime_or_none(run.finished_at),
                    )
                    for run in runs
                )
            ),
            tuple(sorted(lobby.teams.keys())),
        )

    def _clear_lobby_derived_caches(self, lobby_id: str) -> None:
        self._participant_stats_cache.pop(lobby_id, None)
        self._archived_match_groups_cache.pop(lobby_id, None)
        self._finished_runs_payload_cache.pop(lobby_id, None)
        self._live_state_cache.pop(lobby_id, None)

    def _get_cached_lobby_live_state(self, lobby: Lobby) -> tuple[tuple[Run, ...], tuple[Run, ...], _LobbyCycleState]:
        now = utc_now()
        signature = self._lobby_live_signature(lobby)
        cached = self._live_state_cache.get(lobby.lobby_id)
        if cached is not None and cached.expires_at > now and cached.lobby_signature == signature:
            return cached.runs, cached.active_runs, cached.cycle

        runs = tuple(
            self._execution.list_runs(
                lobby_id=lobby.lobby_id,
                run_kind=RunKind.TRAINING_MATCH,
                include_result_payload=False,
            )
        )
        active_runs = tuple(run for run in runs if run.status in _ACTIVE_RUN_STATUSES)
        cycle = self._compute_cycle_state(lobby=lobby, runs=list(runs))
        if cycle.phase not in {"replay", "result"}:
            self._live_state_cache[lobby.lobby_id] = _CachedLobbyLiveState(
                expires_at=now + timedelta(seconds=_LOBBY_LIVE_CACHE_TTL_SECONDS),
                lobby_signature=signature,
                runs=runs,
                active_runs=active_runs,
                cycle=cycle,
            )
        else:
            self._live_state_cache.pop(lobby.lobby_id, None)
        return runs, active_runs, cycle

    @staticmethod
    def _lobby_live_signature(lobby: Lobby) -> object:
        return (
            lobby.status.value,
            lobby.game_version_id,
            tuple(lobby.last_scheduled_run_ids),
            tuple(tuple(group) for group in lobby.last_scheduled_match_groups),
            tuple(
                sorted(
                    (team_id, state.ready, state.blocker_reason)
                    for team_id, state in lobby.teams.items()
                )
            ),
        )

    def _collect_participant_stats(self, lobby: Lobby, runs: list[Run]) -> tuple[LobbyParticipantStats, ...]:
        wins_by_team, matches_by_team, score_sum_by_team, score_count_by_team = self._cumulative_stats_maps(lobby)
        outcomes = {team: self._saved_outcomes(stats) for team, stats in lobby.cumulative_stats_by_team.items()}

        runs_by_id = {run.run_id: run for run in runs
                      if run.team_id in lobby.teams and not run.execution_options.get("bot_team_id")}
        for group in self._archived_match_run_id_groups(lobby=lobby, runs=list(runs_by_id.values())):
            group_runs = [runs_by_id[run_id] for run_id in group if run_id in runs_by_id]
            if not group_runs:
                continue
            winner_team_id = self._single_winner_team_id(group_runs)
            if winner_team_id is not None:
                wins_by_team[winner_team_id] = wins_by_team.get(winner_team_id, 0) + 1

            group_scores = self._scores_by_team(group_runs)
            group_outcomes = self._match_outcomes(group_runs)
            for run in group_runs:
                counts = outcomes.setdefault(run.team_id, {"draws": 0, "losses": 0, "outcomes_unknown": 0})
                outcome = group_outcomes.get(run.team_id)
                if outcome != "win":
                    key = {"draw": "draws", "loss": "losses"}.get(outcome, "outcomes_unknown")
                    counts[key] += 1
                matches_by_team[run.team_id] = matches_by_team.get(run.team_id, 0) + 1
                score = group_scores.get(run.team_id)
                if score is not None:
                    score_sum_by_team[run.team_id] = score_sum_by_team.get(run.team_id, 0.0) + score
                    score_count_by_team[run.team_id] = score_count_by_team.get(run.team_id, 0) + 1

        items: list[LobbyParticipantStats] = []
        for team_id in sorted(lobby.teams.keys()):
            team = self._team_workspace.get_team(team_id)
            matches_total = matches_by_team.get(team_id, 0)
            score_count = score_count_by_team.get(team_id, 0)
            average_score = None if score_count == 0 else score_sum_by_team.get(team_id, 0.0) / score_count
            items.append(
                LobbyParticipantStats(
                    team_id=team_id,
                    captain_user_id=team.captain_user_id,
                    display_name=team.name,
                    matches_total=matches_total,
                    wins=wins_by_team.get(team_id, 0),
                    average_score=average_score,
                    **outcomes.get(team_id, {"draws": 0, "losses": 0, "outcomes_unknown": 0}),
                )
            )
        return tuple(items)

    @staticmethod
    def _cumulative_stats_maps(
        lobby: Lobby,
    ) -> tuple[dict[str, int], dict[str, int], dict[str, float], dict[str, int]]:
        wins_by_team: dict[str, int] = {}
        matches_by_team: dict[str, int] = {}
        score_sum_by_team: dict[str, float] = {}
        score_count_by_team: dict[str, int] = {}
        for team_id, stats in lobby.cumulative_stats_by_team.items():
            wins_by_team[team_id] = int(stats.get("wins", 0) or 0)
            matches_by_team[team_id] = int(stats.get("matches_total", 0) or 0)
            score_sum_by_team[team_id] = float(stats.get("score_sum", 0.0) or 0.0)
            score_count_by_team[team_id] = int(stats.get("score_count", 0) or 0)
        return wins_by_team, matches_by_team, score_sum_by_team, score_count_by_team

    def _add_cumulative_stats_for_match_groups(
        self,
        *,
        lobby: Lobby,
        groups: list[list[str]],
        runs_by_id: dict[str, Run],
    ) -> None:
        for group in groups:
            group_runs = [
                runs_by_id[run_id]
                for run_id in group
                if run_id in runs_by_id and runs_by_id[run_id].team_id in lobby.teams
                and not runs_by_id[run_id].execution_options.get("bot_team_id")
            ]
            if not group_runs:
                continue
            winner_team_id = self._single_winner_team_id(group_runs)
            group_scores = self._scores_by_team(group_runs)
            group_outcomes = self._match_outcomes(group_runs)
            for run in group_runs:
                stats = lobby.cumulative_stats_by_team.setdefault(
                    run.team_id,
                    {"matches_total": 0, "wins": 0, "score_sum": 0.0, "score_count": 0},
                )
                stats.update(self._saved_outcomes(stats))
                stats["matches_total"] = int(stats.get("matches_total", 0) or 0) + 1
                if winner_team_id == run.team_id:
                    stats["wins"] = int(stats.get("wins", 0) or 0) + 1
                outcome = group_outcomes.get(run.team_id)
                if outcome != "win":
                    key = {"draw": "draws", "loss": "losses"}.get(outcome, "outcomes_unknown")
                    stats[key] += 1
                score = group_scores.get(run.team_id)
                if score is not None:
                    stats["score_sum"] = float(stats.get("score_sum", 0.0) or 0.0) + score
                    stats["score_count"] = int(stats.get("score_count", 0) or 0) + 1

    @staticmethod
    def _saved_outcomes(stats: dict[str, object]) -> dict[str, int]:
        draws = int(stats.get("draws", 0) or 0)
        losses = int(stats.get("losses", 0) or 0)
        unknown = max(0, int(stats.get("matches_total", 0) or 0) - int(stats.get("wins", 0) or 0) - draws - losses)
        return {"draws": draws, "losses": losses, "outcomes_unknown": int(stats.get("outcomes_unknown", unknown) or 0)}

    def _match_outcomes(self, runs: list[Run]) -> dict[str, str]:
        teams = {run.team_id for run in runs}
        if any(isinstance((metrics := _run_result_metadata(run).get("metrics")), dict) and metrics.get("draw") is True for run in runs):
            return {team: "draw" for team in teams}
        winner = self._single_winner_team_id(runs)
        if winner:
            return {team: "win" if team == winner else "loss" for team in teams}
        places: dict[str, int] = {}
        for run in runs:
            raw = _run_result_metadata(run).get("placements")
            if isinstance(raw, dict):
                places.update({team: place for team, place in raw.items() if team in teams and isinstance(place, int)})
        scores = self._scores_by_team(runs)
        if places and set(places) == teams:
            top = {team for team, place in places.items() if place == min(places.values())}
        elif scores and set(scores) == teams:
            top = {team for team, score in scores.items() if score == max(scores.values())}
        else:
            return {}
        return {team: "draw" if team in top else "loss" for team in teams} if len(top) > 1 else {}

    @staticmethod
    def _extract_score(
        *,
        payload: dict[str, object],
        metrics: dict[str, object],
        team_id: str,
    ) -> float | None:
        for source in (payload, metrics):
            for key in ("score", "points"):
                raw = source.get(key)
                if isinstance(raw, (int, float)):
                    return float(raw)
        for source in (payload, metrics):
            scores = source.get("scores")
            if not isinstance(scores, dict):
                continue
            raw = scores.get(team_id)
            if isinstance(raw, (int, float)):
                return float(raw)
            if len(scores) == 1:
                only_value = next(iter(scores.values()))
                if isinstance(only_value, (int, float)):
                    return float(only_value)
        return None


def _compact_shadow_payload(payload: dict[str, object]) -> dict[str, object]:
    compact = {
        key: value
        for key, value in payload.items()
        if key not in {"frames", "events"}
    }
    compact["shadow_result"] = True
    return compact


def _run_result_metadata(run: Run) -> dict[str, object]:
    if isinstance(run.result_payload, dict):
        return run.result_payload
    if isinstance(run.result_summary, dict):
        return run.result_summary
    return {}
