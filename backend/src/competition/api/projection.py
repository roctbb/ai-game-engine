"""Only the current public frame crosses the wire. Finished replays are immutable."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from threading import Lock

from app.dependencies import ServiceContainer
from competition.domain.model import Competition
from competition.domain.show import ShowPhase
from execution.api.access import player_names, public_frame
from execution.application.service import ExecutionService
from execution.domain.model import RunStatus
from game_catalog.api.renderer import renderer_url_for, resolve_manifest_for_slug
from shared.kernel import InvariantViolationError, NotFoundError
from spectator_replay.application.service import SpectatorReplayService


# lru_cache permits concurrent misses. Decode each recording once even when
# an entire class reaches the countdown at the same time.
_recording_lock = Lock()


@lru_cache(maxsize=4)
def _frames(execution: ExecutionService, replays: SpectatorReplayService, run_id: str) -> tuple:
    """Reuse one recording for all spectators. A retry always has a new run id."""
    run = execution.get_run(run_id, include_result_payload=False)
    if run.status is not RunStatus.FINISHED:
        return ()
    primary_id = run.match_primary_run_id or run_id
    try:
        frames = replays.get_by_run_id(primary_id).frames
    except NotFoundError:
        # The recorder may still be committing when an engine finishes.
        frames = (execution.get_run(primary_id).result_payload or {}).get("frames") or []
    return tuple(
        {
            "tick": frame.get("tick", index),
            "phase": frame.get("phase", "running"),
            "frame": public_frame(frame["frame"]),
        }
        for index, frame in enumerate(frames)
        if isinstance(frame, dict) and isinstance(frame.get("frame"), dict)
    )


def game_view(container: ServiceContainer, competition: Competition) -> dict:
    game = container.game_catalog.get_game(competition.game_id)
    view = {"slug": game.slug, "title": game.title, "renderer_url": None}
    try:
        _, manifest = resolve_manifest_for_slug(game.slug)
        view["renderer_url"] = renderer_url_for(game.slug, manifest)
    except InvariantViolationError:
        return view
    show = competition.hosted_show
    if view["renderer_url"] and manifest.team_play and show and show.phase in (ShowPhase.COUNTDOWN, ShowPhase.PLAYING):
        # Send labels on a show snapshot, never the students' IDs or their code.
        match = next(m for m in competition.rounds[-1].matches if m.match_id == show.match_id)
        names = {}
        for team_id, run_id in match.run_ids_by_team.items():
            run = container.execution.get_run(run_id, include_result_payload=False)
            if run.snapshot_id:
                snapshot = container.team_workspace.get_snapshot(run.snapshot_id)
                names[team_id] = player_names(container, competition.lobby_id, snapshot.lineup)
        view["player_names"] = names
    return view


@dataclass(slots=True)
class Projector:
    """One playback cursor per shared feed. New feeds start with a full snapshot."""

    version: tuple | None = None
    index: int = -1
    interval: float = 0.4

    def read(
        self, container: ServiceContainer, competition: Competition, now: datetime
    ) -> dict | None:
        show = competition.hosted_show
        if show is None:
            raise InvariantViolationError("Турнир проходит без ведущего")
        current = competition.rounds[-1]
        version = (
            current.round_index,
            show.revision,
            competition.status,
            competition.pending_reason,
        )
        playing = show.phase is ShowPhase.PLAYING
        index = show.frame_index(now) if playing else -1
        self.interval = 0.35
        if playing and not show.paused_at and index + 1 < show.frame_count:
            # Wake at the next frame boundary. A 180 ms turn lasts only 22.5 ms at 8×.
            next_ms = show.timing.start_ms(index + 1) / show.speed
            until_next = (next_ms - show.elapsed_ms(now)) / 1000
            self.interval = min(0.18, max(0.005, until_next))
        elif show.duration_ms and not show.paused_at:
            self.interval = min(0.25, max(0.005, (show.duration_ms - show.elapsed_ms(now)) / 1000))
        changed = version != self.version
        if not changed and index == self.index:
            return None
        self.version = version
        self.index = index
        payload = {
            "round_index": current.round_index,
            "revision": show.revision,
            "server_now": now.isoformat(),
            "index": index,
        }
        if changed:
            payload["game"] = game_view(container, competition)
        if playing or show.phase is ShowPhase.COUNTDOWN:
            match = next(item for item in current.matches if item.match_id == show.match_id)
            with _recording_lock:
                frames = _frames(
                    container.execution,
                    container.spectator_replay,
                    match.run_ids_by_team[match.team_ids[0]],
                )
            if playing and frames:
                payload["frame"] = frames[min(index, len(frames) - 1)]
        return payload
