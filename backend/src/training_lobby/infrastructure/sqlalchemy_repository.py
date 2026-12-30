from __future__ import annotations

from datetime import datetime

from sqlalchemy import case, desc, insert, select, update
from sqlalchemy.orm import Session, defer, sessionmaker

from execution.domain.model import Run, RunKind, RunStatus
from execution.infrastructure.sqlalchemy_models import RunOrm
from execution.infrastructure.sqlalchemy_repository import _map_run_from_orm, _map_run_to_orm
from team_workspace.domain.model import Team, TeamSnapshot
from team_workspace.infrastructure.sqlalchemy_models import WorkspaceTeamOrm
from team_workspace.infrastructure.sqlalchemy_repository import _map_snapshot_to_orm, _map_team_to_orm
from training_lobby.domain.model import Lobby, LobbyAccess, LobbyKind, LobbyStatus, LobbyTeamState
from training_lobby.infrastructure.sqlalchemy_models import LobbyOrm, LobbyDraftOrm, LobbyPublicationOrm


class SqlAlchemyDuelQueue:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def active(self, lobby_id: str) -> list[Run]:
        # Only live runs can conflict with the new request. Never read old replays.
        with self._session_factory() as session:
            rows = session.scalars(
                select(RunOrm).options(defer(RunOrm.result_payload)).where(
                    RunOrm.lobby_id == lobby_id,
                    RunOrm.run_kind == RunKind.TRAINING_MATCH.value,
                    RunOrm.status.in_([RunStatus.CREATED.value, RunStatus.QUEUED.value, RunStatus.RUNNING.value]),
                ).order_by(desc(RunOrm.created_at))
            )
            return [_map_run_from_orm(row, include_result_payload=False) for row in rows]

    def enqueue(self, bot: Team | None, snapshots: list[TeamSnapshot], runs: list[Run]) -> None:
        # The matchmaker must see both participants and their exact drafts, or nothing.
        with self._session_factory.begin() as session:
            if bot is not None:
                session.merge(_map_team_to_orm(bot))
            session.add_all(_map_snapshot_to_orm(snapshot) for snapshot in snapshots)
            for run in runs:
                row = _map_run_to_orm(run)
                row.revision = 1
                session.add(row)


class SqlAlchemyLobbyRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def save(self, lobby: Lobby) -> None:
        with self._session_factory.begin() as session:
            session.merge(_map_lobby_to_orm(lobby))

    def save_roster(self, lobby, team=None):
        with self._session_factory.begin() as session:
            session.merge(_map_lobby_to_orm(lobby))
            if team:
                session.merge(_map_team_to_orm(team))

    def editor_drafts(self, lobby_id, subjects):
        draft = LobbyDraftOrm
        query = select(
            draft.subject, draft.character, draft.slot_key, draft.revision,
            case((draft.subject.in_(subjects), draft.code)),
        ).where(draft.lobby_id == lobby_id)
        revisions, drafts = {}, {}
        with self._session_factory() as session:
            for uid, role, slot, revision, code in session.execute(query):
                revisions[uid, role, slot] = revision
                if code is not None:
                    drafts[uid, role, slot] = revision, code
        return revisions, drafts

    def publications(self, scope):
        p = LobbyPublicationOrm
        query = select(p.id, p.revision, p.origin, p.recorded_at).filter_by(**scope).order_by(p.id.desc())
        with self._session_factory() as session:
            return [dict(row) for row in session.execute(query).mappings()]

    def publication(self, scope, publication_id):
        p = LobbyPublicationOrm
        query = select(p.revision, p.code).filter_by(**scope, id=publication_id)
        with self._session_factory() as session:
            row = session.execute(query).mappings().one_or_none()
            return dict(row) if row else None

    def save_edits(self, lobby, teams, drafts, publications):
        # The lobby lock spans the read and commit. Only touch fields changed by
        # publication, and commit all slot revisions and the roster together.
        with self._session_factory.begin() as session:
            if publications:
                session.execute(insert(LobbyPublicationOrm), publications)
            new, changed = [], []
            for (uid, role, slot), (previous, revision, code) in drafts.items():
                target = changed if previous else new
                target.append(dict(lobby_id=lobby.lobby_id, subject=uid, character=role,
                                   slot_key=slot, revision=revision, code=code))
            if new:
                session.execute(insert(LobbyDraftOrm), new)
            if changed:
                session.execute(update(LobbyDraftOrm), changed)
            if teams:
                session.execute(update(LobbyOrm).where(LobbyOrm.lobby_id == lobby.lobby_id)
                                .values(roster_json=lobby.roster))
                rows = [_map_team_to_orm(team) for team in teams]
                session.execute(update(WorkspaceTeamOrm), [
                    dict(team_id=row.team_id, slots_json=row.slots_json,
                         role_programs=row.role_programs, lineup=row.lineup)
                    for row in rows
                ])

    def draft_revisions(self, lobby_id):
        with self._session_factory() as session:
            rows = session.execute(select(LobbyDraftOrm.subject, LobbyDraftOrm.character, LobbyDraftOrm.slot_key, LobbyDraftOrm.revision)
                                   .where(LobbyDraftOrm.lobby_id == lobby_id))
            return {(uid, role, slot): revision for uid, role, slot, revision in rows}

    def draft(self, lobby_id, subject, character, slot_key=""):
        with self._session_factory() as session:
            row = session.get(LobbyDraftOrm, (lobby_id, subject, character, slot_key))
            return (row.revision, row.code) if row else (0, "")

    def save_draft(self, lobby_id, subject, character, revision, code, slot_key=""):
        with self._session_factory.begin() as session:
            session.merge(LobbyDraftOrm(lobby_id=lobby_id, subject=subject, character=character, slot_key=slot_key,
                                        revision=revision, code=code))

    def get(self, lobby_id: str) -> Lobby | None:
        with self._session_factory() as session:
            row = session.get(LobbyOrm, lobby_id)
            return None if row is None else _map_lobby_from_orm(row)

    def lobby_titles(self, ids: set[str]) -> dict[str, str]:
        query = select(LobbyOrm.lobby_id, LobbyOrm.title).where(LobbyOrm.lobby_id.in_(ids))
        with self._session_factory() as session:
            return {key: title for key, title in session.execute(query)}

    def list(self) -> list[Lobby]:
        with self._session_factory() as session:
            rows = session.scalars(select(LobbyOrm).order_by(desc(LobbyOrm.created_at))).all()
            return [_map_lobby_from_orm(row) for row in rows]

    def delete(self, lobby_id: str) -> None:
        with self._session_factory.begin() as session:
            row = session.get(LobbyOrm, lobby_id)
            if row is not None:
                session.query(LobbyDraftOrm).filter_by(lobby_id=lobby_id).delete()
                session.query(LobbyPublicationOrm).filter_by(lobby_id=lobby_id).delete()
                session.delete(row)


def _map_lobby_to_orm(lobby: Lobby) -> LobbyOrm:
    teams_json: dict[str, dict[str, object]] = {}
    for team_id, state in lobby.teams.items():
        teams_json[team_id] = {
            "ready": state.ready,
            "training_only": state.training_only,
            "crest": state.crest,
            "blocker_reason": state.blocker_reason,
            "last_seen_at": state.last_seen_at.isoformat() if state.last_seen_at else None,
            "queued_at": state.queued_at.isoformat() if state.queued_at else None,
        }

    return LobbyOrm(
        lobby_id=lobby.lobby_id,
        game_id=lobby.game_id,
        game_version_id=lobby.game_version_id,
        title=lobby.title,
        kind=lobby.kind.value,
        access=lobby.access.value,
        access_code=lobby.access_code,
        max_teams=lobby.max_teams,
        status=lobby.status.value,
        teams_json=teams_json,
        last_scheduled_run_ids_json=list(lobby.last_scheduled_run_ids),
        last_scheduled_match_groups_json=[list(group) for group in lobby.last_scheduled_match_groups],
        cumulative_stats_by_team_json={
            str(team_id): dict(stats)
            for team_id, stats in lobby.cumulative_stats_by_team.items()
        },
        created_at=lobby.created_at,
        roster_json=lobby.roster,
        tutor_mode=lobby.tutor_mode,
        tutor_model=lobby.tutor_model,
        guard_json={"fair_mode": lobby.fair_mode, "room_id": lobby.guard_room_id,
                    "room_name": lobby.guard_room_name, "actor_id": lobby.guard_actor_id,
                    "version": lobby.guard_version, "bindings": lobby.guard_bindings,
                    "events": lobby.guard_events},
    )


def _map_lobby_from_orm(row: LobbyOrm) -> Lobby:
    teams: dict[str, LobbyTeamState] = {}
    for team_id, raw in (row.teams_json or {}).items():
        teams[team_id] = LobbyTeamState(
            team_id=team_id,
            ready=bool(raw.get("ready", False)),
            training_only=bool(raw.get("training_only", False)),
            crest=raw.get("crest"),
            blocker_reason=(str(raw["blocker_reason"]) if raw.get("blocker_reason") else None),
            last_seen_at=datetime.fromisoformat(str(raw["last_seen_at"])) if raw.get("last_seen_at") else None,
            queued_at=datetime.fromisoformat(str(raw["queued_at"])) if raw.get("queued_at") else None,
        )

    raw_groups = row.last_scheduled_match_groups_json or []
    match_groups: list[tuple[str, ...]] = []
    for raw_group in raw_groups:
        if not isinstance(raw_group, list):
            continue
        group = tuple(str(item) for item in raw_group if item)
        if group:
            match_groups.append(group)

    return Lobby(
        lobby_id=row.lobby_id,
        game_id=row.game_id,
        game_version_id=row.game_version_id,
        title=row.title,
        kind=LobbyKind(row.kind),
        access=LobbyAccess(row.access),
        access_code=row.access_code,
        max_teams=row.max_teams,
        status=LobbyStatus(row.status),
        teams=teams,
        last_scheduled_run_ids=tuple(str(item) for item in (row.last_scheduled_run_ids_json or [])),
        last_scheduled_match_groups=tuple(match_groups),
        cumulative_stats_by_team=_normalize_cumulative_stats(row.cumulative_stats_by_team_json or {}),
        created_at=row.created_at,
        roster=row.roster_json,
        tutor_mode=row.tutor_mode,
        tutor_model=row.tutor_model,
        fair_mode=bool((row.guard_json or {}).get("fair_mode", False)),
        guard_room_id=(row.guard_json or {}).get("room_id"),
        guard_room_name=(row.guard_json or {}).get("room_name"),
        guard_actor_id=(row.guard_json or {}).get("actor_id"),
        guard_version=int((row.guard_json or {}).get("version", 0)),
        guard_bindings=(row.guard_json or {}).get("bindings", {}),
        guard_events=(row.guard_json or {}).get("events", []),
    )


def _normalize_cumulative_stats(raw: dict[str, dict[str, object]]) -> dict[str, dict[str, float | int]]:
    result: dict[str, dict[str, float | int]] = {}
    for team_id, stats in raw.items():
        if not isinstance(stats, dict):
            continue
        result[str(team_id)] = {
            "matches_total": int(stats.get("matches_total", 0) or 0),
            "wins": int(stats.get("wins", 0) or 0),
            "score_sum": float(stats.get("score_sum", 0.0) or 0.0),
            "score_count": int(stats.get("score_count", 0) or 0),
            "draws": int(stats.get("draws", 0) or 0),
            "losses": int(stats.get("losses", 0) or 0),
            "outcomes_unknown": int(stats.get("outcomes_unknown", max(0, int(stats.get("matches_total", 0) or 0) - int(stats.get("wins", 0) or 0) - int(stats.get("draws", 0) or 0) - int(stats.get("losses", 0) or 0))) or 0),
        }
    return result
