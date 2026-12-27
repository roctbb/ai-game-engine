from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Depends

from app.auth import get_current_session, require_roles
from app.dependencies import ServiceContainer, get_container
from execution.api.access import ensure_can_view_run, visible_result_payload
from execution.domain.model import Run, RunKind
from identity.domain.model import AppSession, UserRole
from spectator_replay.api.schemas import ReplayResponse
from spectator_replay.application.service import ListReplaysQuery
from spectator_replay.domain.model import ReplayRecord
from shared.kernel import NotFoundError

router = APIRouter(prefix="/replays", tags=["spectator_replay"])


def _to_response(item: ReplayRecord, *, run_id_override: str | None = None) -> ReplayResponse:
    return ReplayResponse(
        replay_id=item.replay_id,
        run_id=run_id_override or item.run_id,
        game_id=item.game_id,
        run_kind=item.run_kind,
        status=item.status,
        visibility=item.visibility,
        frames=list(item.frames),
        events=list(item.events),
        summary=dict(item.summary),
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


@router.get("/runs/{run_id}", response_model=ReplayResponse)
def get_replay_by_run_id(
    run_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> ReplayResponse:
    run = container.execution.get_run(run_id)
    ensure_can_view_run(container=container, session=session, run=run)
    try:
        replay = container.spectator_replay.get_for_run(run)
    except NotFoundError:
        primary_run_id = _shadow_primary_run_id(run)
        if primary_run_id is None:
            raise
        replay = container.spectator_replay.get_for_run(container.execution.get_run(primary_run_id))
    response = _to_response(replay, run_id_override=run_id)
    visible = visible_result_payload(container, session, run, {
        "frames": response.frames, "events": response.events, "metrics": response.summary.get("metrics", {}),
        "summary": response.summary,
    })
    response.frames = cast(list[dict[str, object]], visible["frames"])
    response.events = cast(list[dict[str, object]], visible["events"])
    response.summary = cast(dict[str, object], visible["summary"])
    return response


@router.get("", response_model=list[ReplayResponse])
def list_replays(
    game_id: str | None = None,
    run_kind: RunKind | None = None,
    limit: int = 50,
    _session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> list[ReplayResponse]:
    items = container.spectator_replay.list_replays(
        ListReplaysQuery(game_id=game_id, run_kind=run_kind, limit=limit)
    )
    run_ids = {item.run_id for item in items if item.run_kind is RunKind.COMPETITION_MATCH}
    if not run_ids:
        return [_to_response(item) for item in items]
    runs = container.execution.list_runs(run_ids=run_ids, include_result_payload=False)
    visible = {run.run_id for run in container.competition.published_runs(runs)}
    return [_to_response(item) for item in items
            if item.run_kind is not RunKind.COMPETITION_MATCH or item.run_id in visible]


def _shadow_primary_run_id(run: Run) -> str | None:
    if run.match_primary_run_id is not None and run.run_id != run.match_primary_run_id:
        return run.match_primary_run_id
    if isinstance(run.worker_id, str) and run.worker_id.startswith("shadow:"):
        primary_run_id = run.worker_id.removeprefix("shadow:").strip()
        return primary_run_id or None
    return None
