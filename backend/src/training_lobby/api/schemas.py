from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from pydantic import StrictBool

from training_lobby.domain.model import LobbyAccess, LobbyKind, LobbyStatus


class CreateLobbyRequest(BaseModel):
    fair_mode: StrictBool = False
    guard_room_id: str | None = None
    game_id: str
    title: str = Field(min_length=2, max_length=120)
    kind: Literal["training"] = "training"
    access: LobbyAccess
    access_code: str | None = None
    max_teams: int = Field(default=32, ge=1, le=512)


class PatchLobbyRequest(BaseModel):
    tutor_model: Literal["default", "gpt-6.1-sol", "gpt-6.1-terra"] | None = None
    tutor_mode: Literal["off", "debug", "learn", "reference"] | None = None
    title: str | None = Field(default=None, min_length=2, max_length=120)
    access: LobbyAccess | None = None
    access_code: str | None = Field(default=None, max_length=120)
    max_teams: int | None = Field(default=None, ge=1, le=512)


class FairModeRequest(BaseModel):
    fair_mode: StrictBool
    guard_room_id: str | None = Field(default=None, max_length=36)


class JoinLobbyRequest(BaseModel):
    access_code: str | None = None


class SetReadyRequest(BaseModel):
    ready: bool


class PlayLobbyRequest(BaseModel):
    access_code: str | None = None


class SwitchGameVersionRequest(BaseModel):
    version_id: str


class MatchmakingTickRequest(BaseModel):
    requested_by: str = Field(min_length=1, max_length=120)


class SetLobbyStatusRequest(BaseModel):
    status: LobbyStatus


class StartLobbyCompetitionRequest(BaseModel):
    closed_lineups: bool = False
    presentation_mode: Literal["instant", "sequential", "hosted"] = "instant"
    participant_selection: Literal["queue", "selected", "all"] = "all"
    team_ids: list[str] = Field(default_factory=list, max_length=512)
    title: str = Field(min_length=2, max_length=160)
    format: Literal["single_elimination", "balanced_series"] = "single_elimination"
    tie_break_policy: Literal["manual", "shared_advancement", "replay_then_shared"] = "manual"
    code_policy: Literal["locked_on_registration", "locked_on_start", "allowed_between_matches"] = "locked_on_start"
    advancement_top_k: int = Field(default=1, ge=1, le=64)
    match_size: int = Field(default=2, ge=2, le=64)


class LobbyTeamStateResponse(BaseModel):
    training_only: bool = False
    is_bot: bool = False
    online: bool = False
    last_seen_at: datetime | None = None
    team_id: str
    ready: bool
    blocker_reason: str | None


class LobbyParticipantStatsResponse(BaseModel):
    team_id: str
    captain_user_id: str
    display_name: str
    matches_total: int
    wins: int
    average_score: float | None
    draws: int = 0
    losses: int = 0
    outcomes_unknown: int = 0


class DuelRequest(BaseModel):
    practice_character: str | None = Field(default=None, max_length=32)
    practice_slot: str = Field(default="", max_length=64)
    practice: bool = False
    opponent_team_id: str | None = None
    bot_difficulty: Literal["easy", "medium", "hard"] | None = None


class DuelResponse(BaseModel):
    run_id: str
    run_ids: list[str]


class LobbyMatchGroupResponse(BaseModel):
    participant_names: dict[str, str] = Field(default_factory=dict)
    kind: str = "training"
    group_id: str
    batch_id: str
    run_ids: list[str]
    team_ids: list[str]
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    replay_frame_count: int
    replay_frame_index: int
    winner_team_ids: list[str] = Field(default_factory=list)
    scores_by_team: dict[str, float] = Field(default_factory=dict)


class LobbyResponse(BaseModel):
    tutor_model: str | None = None
    tutor_mode: str | None = None
    team_play: bool = False
    fair_mode: bool = False
    guard_room_id: str | None = None
    guard_room_name: str | None = None
    lobby_id: str
    game_id: str
    game_version_id: str
    title: str
    kind: LobbyKind
    access: LobbyAccess
    status: LobbyStatus
    max_teams: int
    teams: list[LobbyTeamStateResponse]
    last_scheduled_run_ids: list[str]
    my_team_id: str | None = None
    my_status: str | None = None
    current_run_id: str | None = None
    playing_team_ids: list[str] = Field(default_factory=list)
    queued_team_ids: list[str] = Field(default_factory=list)
    preparing_team_ids: list[str] = Field(default_factory=list)
    current_run_ids: list[str] = Field(default_factory=list)
    archived_run_ids: list[str] = Field(default_factory=list)
    participant_stats: list[LobbyParticipantStatsResponse] = Field(default_factory=list)
    cycle_phase: str = "waiting_players"
    cycle_phase_label: str = "Ожидание игроков"
    cycle_message: str = ""
    cycle_started_at: datetime | None = None
    replay_started_at: datetime | None = None
    replay_until: datetime | None = None
    result_until: datetime | None = None
    cycle_frame_ms: int = 500
    cycle_replay_frame_index: int = 0
    cycle_replay_frame_count: int = 0
    cycle_winner_team_ids: list[str] = Field(default_factory=list)
    current_match_groups: list[LobbyMatchGroupResponse] = Field(default_factory=list)
    archived_match_groups: list[LobbyMatchGroupResponse] = Field(default_factory=list)


class LobbyCurrentRunResponse(BaseModel):
    lobby_id: str
    team_id: str | None = None
    run_id: str | None = None
    status: str


class LobbyCompetitionResponse(BaseModel):
    created_at: datetime | None = None
    participant_count: int = 0
    rounds_played: int = 0
    competition_id: str
    title: str
    status: str
    winner_team_ids: list[str] = Field(default_factory=list)


class LobbyCompetitionArchiveResponse(BaseModel):
    lobby_id: str
    items: list[LobbyCompetitionResponse] = Field(default_factory=list)
