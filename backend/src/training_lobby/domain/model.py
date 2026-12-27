from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Literal, get_args

from shared.kernel import InvariantViolationError, NotFoundError, new_id, utc_now


class LobbyKind(StrEnum):
    TRAINING = "training"
    COMPETITION = "competition"


class LobbyAccess(StrEnum):
    PUBLIC = "public"
    CODE = "code"


class LobbyStatus(StrEnum):
    DRAFT = "draft"
    OPEN = "open"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    UPDATING = "updating"
    CLOSED = "closed"


# Stable ids for the shields in the Arena client. The display order is independent.
CrestId = Literal[
    "horse", "tower", "ship", "falcon", "orange",
    "oak", "bee", "squirrel", "anchor", "sun",
    "sword", "mountains", "owl", "comet", "star",
    "stag", "fox", "bear", "pine", "snowflake",
]
_DEFAULT_CRESTS = get_args(CrestId)


def _available_crest(team_id: str, taken: set[str]) -> str:
    # Old rosters had no crests. Start at a stable offset and skip symbols in
    # use, so reading a legacy room never depends on which team is viewing it.
    start = sum(team_id.encode()) % len(_DEFAULT_CRESTS)
    for symbol in _DEFAULT_CRESTS[start:] + _DEFAULT_CRESTS[:start]:
        if symbol not in taken:
            return symbol
    # The catalog size must not become a limit on the number of teams.
    number = 1
    while f"shield-{number}" in taken:
        number += 1
    return f"shield-{number}"


@dataclass(slots=True)
class LobbyTeamState:
    team_id: str
    ready: bool = False
    blocker_reason: str | None = None
    last_seen_at: datetime | None = None
    queued_at: datetime | None = None
    training_only: bool = False
    crest: str | None = None


@dataclass(slots=True)
class Lobby:
    lobby_id: str
    game_id: str
    game_version_id: str
    title: str
    kind: LobbyKind
    access: LobbyAccess
    access_code: str | None
    max_teams: int
    status: LobbyStatus
    teams: dict[str, LobbyTeamState] = field(default_factory=dict)
    last_scheduled_run_ids: tuple[str, ...] = ()
    last_scheduled_match_groups: tuple[tuple[str, ...], ...] = ()
    cumulative_stats_by_team: dict[str, dict[str, float | int]] = field(default_factory=dict)
    created_at: object = field(default_factory=utc_now)
    tutor_mode: str | None = None
    tutor_model: str | None = None
    fair_mode: bool = False
    guard_room_id: str | None = None
    guard_room_name: str | None = None
    guard_actor_id: int | None = None
    guard_version: int = 0
    guard_bindings: dict[str, dict] = field(default_factory=dict)
    guard_events: list[dict] = field(default_factory=list)
    roster: dict | None = None

    @property
    def effective_tutor_mode(self) -> str:
        return self.tutor_mode or ("off" if self.fair_mode else "learn")

    def __post_init__(self) -> None:
        if self.roster is not None:
            taken = {state.crest for state in self.teams.values() if state.crest}
            for team_id, state in sorted(self.teams.items()):
                if state.crest is None:
                    state.crest = _available_crest(team_id, taken)
                    taken.add(state.crest)

    def set_crest(self, team_id: str, crest: CrestId) -> None:
        if any(s.crest == crest and tid != team_id for tid, s in self.teams.items()):
            raise InvariantViolationError("Этот герб уже занят другой командой. Выберите свободный герб.")
        self.teams[team_id].crest = crest

    def actor(self, session) -> str:
        return session.subject if self.roster is not None else session.nickname

    def member_team(self, subject: str) -> str | None:
        return (self.roster or {}).get("members", {}).get(subject, {}).get("team_id")

    @staticmethod
    def create(
        game_id: str,
        game_version_id: str,
        title: str,
        kind: LobbyKind,
        access: LobbyAccess,
        access_code: str | None,
        max_teams: int,
    ) -> "Lobby":
        if access == LobbyAccess.CODE and not access_code:
            raise InvariantViolationError("Для закрытого лобби нужен код доступа")
        status = LobbyStatus.OPEN if kind == LobbyKind.TRAINING else LobbyStatus.DRAFT
        return Lobby(
            lobby_id=new_id("lobby"),
            game_id=game_id,
            game_version_id=game_version_id,
            title=title,
            kind=kind,
            access=access,
            access_code=access_code,
            max_teams=max_teams,
            status=status,
        )

    @property
    def occupied_places(self) -> int:
        return sum(not state.training_only for state in self.teams.values())

    def join_team(self, team_id: str, access_code: str | None = None, *, bypass_access_code: bool = False,
                  training_only: bool = False) -> None:
        joinable_statuses = {LobbyStatus.OPEN, LobbyStatus.DRAFT}
        if self.kind is LobbyKind.TRAINING:
            joinable_statuses.add(LobbyStatus.RUNNING)
        if self.status not in joinable_statuses:
            raise InvariantViolationError("В текущем статусе нельзя присоединиться к лобби")
        if team_id in self.teams:
            raise InvariantViolationError("Команда уже в лобби")
        if training_only and (self.kind is not LobbyKind.TRAINING or self.roster is None):
            raise InvariantViolationError("Нужно командное тренировочное лобби")
        if not training_only and self.occupied_places >= self.max_teams:
            raise InvariantViolationError("Лобби заполнено")
        if not bypass_access_code and self.access == LobbyAccess.CODE and self.access_code != access_code:
            raise InvariantViolationError("Неверный код доступа к лобби")
        state = LobbyTeamState(team_id=team_id, training_only=training_only)
        if self.roster is not None:
            state.crest = _available_crest(team_id, {s.crest for s in self.teams.values() if s.crest})
        self.teams[team_id] = state

    def leave_team(self, team_id: str) -> None:
        if team_id not in self.teams:
            raise NotFoundError("Команда не состоит в лобби")
        if self.kind == LobbyKind.COMPETITION and self.status == LobbyStatus.RUNNING:
            raise InvariantViolationError("Во время соревнования выход запрещен")
        self.teams.pop(team_id)

    def mark_ready(self, team_id: str, ready: bool, blocker_reason: str | None = None) -> None:
        if team_id not in self.teams:
            raise NotFoundError("Команда не состоит в лобби")
        team_state = self.teams[team_id]
        team_state.ready = ready
        team_state.queued_at = utc_now() if ready else None
        team_state.blocker_reason = blocker_reason

    def start_updating(self) -> None:
        if self.kind == LobbyKind.COMPETITION and self.status == LobbyStatus.RUNNING:
            raise InvariantViolationError("Нельзя обновлять игру во время соревнования")
        self.status = LobbyStatus.UPDATING

    def finish_updating(self) -> None:
        if self.status != LobbyStatus.UPDATING:
            return
        self.status = LobbyStatus.OPEN if self.kind == LobbyKind.TRAINING else LobbyStatus.DRAFT

    def set_running(self) -> None:
        if self.kind != LobbyKind.TRAINING:
            return
        self.status = LobbyStatus.RUNNING

    def set_open(self) -> None:
        if self.kind != LobbyKind.TRAINING:
            return
        self.status = LobbyStatus.OPEN

    def pause(self) -> None:
        if self.kind != LobbyKind.TRAINING:
            raise InvariantViolationError("Пауза поддерживается только для training лобби")
        if self.status == LobbyStatus.PAUSED:
            return
        if self.status not in {LobbyStatus.OPEN, LobbyStatus.RUNNING}:
            raise InvariantViolationError("Пауза доступна только из open/running")
        self.status = LobbyStatus.PAUSED

    def reopen(self) -> None:
        if self.kind != LobbyKind.TRAINING:
            raise InvariantViolationError("Возобновление поддерживается только для training лобби")
        if self.status == LobbyStatus.OPEN:
            return
        if self.status not in {LobbyStatus.PAUSED, LobbyStatus.STOPPED}:
            raise InvariantViolationError("Возобновление доступно только из paused/stopped")
        self.status = LobbyStatus.OPEN

    def stop(self) -> None:
        if self.kind != LobbyKind.TRAINING:
            raise InvariantViolationError("Остановка поддерживается только для training лобби")
        if self.status == LobbyStatus.STOPPED:
            return
        if self.status not in {LobbyStatus.OPEN, LobbyStatus.RUNNING, LobbyStatus.PAUSED}:
            raise InvariantViolationError("Остановка доступна только из open/running/paused")
        self.status = LobbyStatus.STOPPED
        self.last_scheduled_run_ids = ()
        self.last_scheduled_match_groups = ()
        for team_state in self.teams.values():
            team_state.ready = False
            team_state.blocker_reason = "Лобби остановлено преподавателем"

    def close(self) -> None:
        if self.status == LobbyStatus.CLOSED:
            return
        if self.status == LobbyStatus.UPDATING:
            raise InvariantViolationError("Нельзя закрыть лобби во время обновления")
        self.status = LobbyStatus.CLOSED
        self.last_scheduled_run_ids = ()
        self.last_scheduled_match_groups = ()
        for team_state in self.teams.values():
            team_state.ready = False
            team_state.blocker_reason = "Лобби закрыто администратором"

    def set_last_scheduled_runs(self, run_ids: list[str]) -> None:
        self.last_scheduled_run_ids = tuple(run_ids)
        if not run_ids:
            self.last_scheduled_match_groups = ()

    def set_last_scheduled_match_groups(self, match_groups: list[list[str]]) -> None:
        normalized = tuple(tuple(run_id for run_id in group if run_id) for group in match_groups if group)
        self.last_scheduled_match_groups = normalized
        self.last_scheduled_run_ids = tuple(run_id for group in normalized for run_id in group)

    def set_game_version(self, version_id: str) -> None:
        self.game_version_id = version_id

    def update_settings(
        self,
        *,
        title: str | None = None,
        access: LobbyAccess | None = None,
        access_code: str | None = None,
        max_teams: int | None = None,
    ) -> None:
        if title is not None:
            normalized_title = title.strip()
            if len(normalized_title) < 2:
                raise InvariantViolationError("Название лобби должно быть не короче 2 символов")
            self.title = normalized_title
        if max_teams is not None:
            if max_teams < self.occupied_places:
                raise InvariantViolationError("Лимит игроков не может быть меньше текущего числа участников")
            self.max_teams = max_teams
        if access is not None:
            self.access = access
        if access_code is not None:
            self.access_code = access_code.strip() or None
        if self.access == LobbyAccess.CODE and not self.access_code:
            raise InvariantViolationError("Для закрытого лобби нужен код доступа")
        if self.access == LobbyAccess.PUBLIC:
            self.access_code = None

    def revalidate_ready_states(self, compatibility_by_team: dict[str, tuple[bool, str | None]]) -> None:
        for team_id, state in self.teams.items():
            compatible, reason = compatibility_by_team.get(team_id, (False, "Команда не проверена"))
            if not compatible and state.ready:
                state.ready = False
            if compatible:
                state.blocker_reason = None
            else:
                state.blocker_reason = reason
