from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from competition.domain.lineups import LineupRules
from competition.domain.show import ShowPhase
from competition.domain.model import (
    CompetitionCodePolicy,
    CompetitionFormat,
    CompetitionMatchStatus,
    CompetitionPresentationMode,
    CompetitionRoundStatus,
    CompetitionStatus,
    TieBreakPolicy,
)


class CreateCompetitionRequest(BaseModel):
    game_id: str
    lobby_id: str | None = None
    title: str = Field(min_length=2, max_length=160)
    format: Literal["single_elimination"]
    tie_break_policy: Literal["manual", "shared_advancement", "replay_then_shared"]
    code_policy: Literal["locked_on_registration", "locked_on_start", "allowed_between_matches"] = "locked_on_start"
    advancement_top_k: int = Field(ge=1, le=64)
    match_size: int = Field(ge=2, le=64)
    presentation_mode: CompetitionPresentationMode = CompetitionPresentationMode.INSTANT


class PatchCompetitionRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    tie_break_policy: Literal["manual", "shared_advancement", "replay_then_shared"] | None = None
    code_policy: Literal["locked_on_registration", "locked_on_start", "allowed_between_matches"] | None = None
    advancement_top_k: int | None = Field(default=None, ge=1, le=64)
    match_size: int | None = Field(default=None, ge=2, le=64)
    presentation_mode: CompetitionPresentationMode | None = None


class RegisterTeamRequest(BaseModel):
    team_id: str


class RequestedByRequest(BaseModel):
    requested_by: str = Field(min_length=1, max_length=120)


class SetEntrantReadyRequest(BaseModel):
    team_id: str
    reason: str | None = Field(default=None, max_length=400)


class BanEntrantRequest(BaseModel):
    team_id: str
    banned: bool = True
    reason: str | None = Field(default=None, max_length=400)


class AdvanceCompetitionRequest(BaseModel):
    requested_by: str = Field(min_length=1, max_length=120)


class ResolveMatchTieRequest(BaseModel):
    round_index: int = Field(ge=1, le=128)
    match_id: str = Field(min_length=1, max_length=120)
    advanced_team_ids: list[str] = Field(min_length=1, max_length=64)


class CompetitionEntrantResponse(BaseModel):
    team_id: str
    ready: bool
    banned: bool
    blocker_reason: str | None


class PublicSelection(BaseModel):
    ready_counts: dict[str, int]
    initiative_team_id: str | None
    characters: dict[str, dict[str, str]]


class PersonalLineup(BaseModel):
    remaining_ms: int | None
    paused: bool
    sealed: bool
    match_id: str
    team_id: str
    slot: str
    programs: dict[str, int]
    programs_by_slot: dict[str, dict[str, int]]
    choices: dict[str, str]
    confirmed: list[str]


class ChooseProgram(BaseModel):
    model_config = ConfigDict(extra="forbid")
    match_id: str = Field(min_length=1, max_length=120)
    character: str = Field(min_length=1, max_length=32)
    slot: str | None = Field(default=None, min_length=1, max_length=64)
    confirm: bool = False


class CompetitionMatchResponse(BaseModel):
    played_at: datetime | None = None
    selection: PublicSelection | None = None
    series_scores_by_team: dict[str, float] = Field(default_factory=dict)
    replay_of_match_id: str | None = None
    replay_match_id: str | None = None
    attempt_number: int = 1
    match_id: str
    round_index: int
    team_ids: list[str]
    status: CompetitionMatchStatus
    run_ids_by_team: dict[str, str]
    scores_by_team: dict[str, float]
    placements_by_team: dict[str, int]
    advanced_team_ids: list[str]
    tie_break_reason: str | None


class CompetitionRoundResponse(BaseModel):
    round_index: int
    status: CompetitionRoundStatus
    matches: list[CompetitionMatchResponse]


class CompetitionBroadcastResponse(BaseModel):
    run_id: str
    match_id: str
    round_index: int
    match_number: int
    match_count: int
    phase: Literal["preparing", "playing", "result"]


class ShowCommand(BaseModel):
    round_index: int = Field(ge=1)
    revision: int = Field(ge=1)
    action: Literal["begin", "open_selection", "start", "pause", "resume", "speed", "next", "table", "podium", "back"]
    speed: Literal[1, 2, 4, 8] | None = None


class HostedShowResponse(BaseModel):
    phase: ShowPhase
    round_index: int
    match_id: str
    revision: int
    started_at: str
    paused_at: str | None
    speed: int
    duration_ms: int | None
    frame_count: int
    frame_ms: int
    member_names: dict[str, list[str]]
    points_by_team: dict[str, float]
    previous_ranks: dict[str, int]


class CompetitionResponse(BaseModel):
    lineup_rules: LineupRules | None = None
    created_at: datetime
    hosted_show: HostedShowResponse | None = None
    standings: list[dict] = Field(default_factory=list)
    presentation_mode: CompetitionPresentationMode = CompetitionPresentationMode.INSTANT
    broadcast: CompetitionBroadcastResponse | None = None
    participant_names: dict[str, str] = Field(default_factory=dict)
    participant_crests: dict[str, str] = Field(default_factory=dict)
    competition_id: str
    game_id: str
    game_version_id: str
    lobby_id: str | None
    title: str
    format: CompetitionFormat
    tie_break_policy: TieBreakPolicy
    code_policy: CompetitionCodePolicy
    advancement_top_k: int
    min_match_size: int
    match_size: int
    status: CompetitionStatus
    entrants: list[CompetitionEntrantResponse]
    rounds: list[CompetitionRoundResponse]
    current_round_index: int | None
    winner_team_ids: list[str]
    pending_reason: str | None
    last_scheduled_run_ids: list[str]


class CompetitionRunItemResponse(BaseModel):
    run_id: str
    team_id: str
    status: str
    error_message: str | None
    result_payload: dict[str, object] | None = None
