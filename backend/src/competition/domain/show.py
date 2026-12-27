"""Shared projection clock. Game engines supply frames but never drive the ceremony."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from competition.domain.lineups import SELECTION_MS
from shared.kernel import InvariantViolationError
from shared.kernel.replay import MILLISECOND, Holds, ReplayTiming


class ShowPhase(StrEnum):
    INTRO = "intro"
    LINEUP = "lineup"
    SELECTION = "selection"
    REVIEW = "review"
    COUNTDOWN = "countdown"
    PLAYING = "playing"
    RESULT = "result"
    STANDINGS = "standings"
    BETWEEN_ROUNDS = "between_rounds"
    ISSUE = "issue"
    PODIUM = "podium"
    FINAL = "final"


_TIMERS = {ShowPhase.SELECTION: SELECTION_MS, ShowPhase.COUNTDOWN: 3000, ShowPhase.RESULT: 5000, ShowPhase.STANDINGS: 6500}
SPEEDS = (1, 2, 4, 8)


@dataclass(slots=True)
class HostedShow:
    match_id: str
    started_at: datetime
    phase: ShowPhase = ShowPhase.INTRO
    revision: int = 1
    paused_at: datetime | None = None
    speed: int = 1
    frame_count: int = 0
    frame_ms: int = 500
    holds: Holds = ()

    @property
    def timing(self) -> ReplayTiming:
        return ReplayTiming(self.frame_count, self.frame_ms, self.holds)

    @property
    def duration_ms(self) -> int | None:
        if self.phase is ShowPhase.PLAYING:
            # Leave the last frame on the projector before replacing it with the score.
            return max(1200, round(self.timing.reveal_ms / self.speed) + 850)
        return _TIMERS.get(self.phase)

    def elapsed_ms(self, now: datetime) -> float:
        return max(0, ((self.paused_at or now) - self.started_at) / MILLISECOND)

    def due(self, now: datetime) -> bool:
        duration = self.duration_ms
        return self.paused_at is None and duration is not None and self.elapsed_ms(now) >= duration

    def frame_index(self, now: datetime) -> int:
        if self.phase is not ShowPhase.PLAYING or not self.frame_count:
            return 0
        return self.timing.index_at(self.elapsed_ms(now) * self.speed)

    def enter(self, phase: ShowPhase, now: datetime) -> None:
        self.phase = phase
        self.started_at = now
        self.paused_at = None
        self.revision += 1

    def lineup(self, match_id: str, now: datetime) -> None:
        self.match_id = match_id
        self.frame_count = 0
        self.holds = ()
        self.enter(ShowPhase.LINEUP, now)

    def prepare(self, frame_count: int, frame_ms: int, holds: Holds = ()) -> None:
        self.frame_count = max(1, frame_count)
        self.frame_ms = max(1, frame_ms)
        self.holds = holds
        self.revision += 1

    def play_after_countdown(self) -> None:
        self.enter(
            ShowPhase.PLAYING, self.started_at + timedelta(milliseconds=_TIMERS[ShowPhase.COUNTDOWN])
        )

    def control(self, action: str, now: datetime, speed: int | None = None) -> None:
        if action == "begin" and self.phase is ShowPhase.INTRO:
            self.enter(ShowPhase.LINEUP, now)
        elif action == "start" and self.phase is ShowPhase.LINEUP:
            if not self.frame_count:
                raise InvariantViolationError("Матч ещё готовится")
            self.enter(ShowPhase.COUNTDOWN, now)
        elif action == "pause" and self.duration_ms is not None and self.paused_at is None:
            self.paused_at = now
            self.revision += 1
        elif action == "resume" and self.paused_at is not None:
            self.started_at += now - self.paused_at
            self.paused_at = None
            self.revision += 1
        elif (
            action == "speed"
            and speed in SPEEDS
            and self.phase
            in {
                ShowPhase.INTRO,
                ShowPhase.LINEUP,
                ShowPhase.COUNTDOWN,
                ShowPhase.PLAYING,
            }
        ):
            if self.phase is ShowPhase.PLAYING:
                # Changing speed scales playback, never the hold on the last frame.
                elapsed = self.elapsed_ms(now)
                played = min(elapsed, self.timing.reveal_ms / self.speed)
                offset = played * self.speed / speed + (elapsed - played)
                self.started_at = (self.paused_at or now) - timedelta(milliseconds=offset)
            self.speed = speed
            self.revision += 1
        elif action == "table" and self.phase is ShowPhase.LINEUP:
            self.enter(ShowPhase.REVIEW, now)
        elif action == "back" and self.phase is ShowPhase.REVIEW:
            self.enter(ShowPhase.LINEUP, now)
        elif action == "table" and self.phase is ShowPhase.PODIUM:
            self.enter(ShowPhase.FINAL, now)
        elif action == "podium" and self.phase is ShowPhase.FINAL:
            self.enter(ShowPhase.PODIUM, now)
        else:
            raise InvariantViolationError("Это действие недоступно на текущем этапе показа")

    def snapshot(self) -> dict:
        return {
            "phase": self.phase.value,
            "match_id": self.match_id,
            "revision": self.revision,
            "started_at": self.started_at.isoformat(),
            "paused_at": self.paused_at.isoformat() if self.paused_at else None,
            "speed": self.speed,
            "frame_count": self.frame_count,
            "frame_ms": self.frame_ms,
            "duration_ms": self.duration_ms,
            **({"holds": [list(pair) for pair in self.holds]} if self.holds else {}),
        }

    @classmethod
    def restore(cls, value: dict) -> HostedShow:
        return cls(
            phase=ShowPhase(value["phase"]),
            match_id=value["match_id"],
            started_at=datetime.fromisoformat(value["started_at"]),
            paused_at=datetime.fromisoformat(value["paused_at"]) if value.get("paused_at") else None,
            revision=value["revision"],
            speed=value["speed"],
            frame_count=value["frame_count"],
            frame_ms=value["frame_ms"],
            holds=tuple((i, ms) for i, ms in value.get("holds", ())),
        )
