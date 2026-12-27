"""SQL admission is durable before a separate matchmaking process starts work."""

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError

from execution.domain.model import RunStatus
from execution.infrastructure.sqlalchemy_models import RunOrm
from execution.infrastructure.sqlalchemy_repository import (
    SqlAlchemyMatchExecutionRepository,
    SqlAlchemyRunRepository,
)
from team_workspace.infrastructure.sqlalchemy_models import WorkspaceTeamOrm, WorkspaceTeamSnapshotOrm
from team_workspace.infrastructure.sqlalchemy_repository import (
    SqlAlchemyTeamRepository,
    SqlAlchemyTeamSnapshotRepository,
)
from training_lobby.infrastructure.sqlalchemy_repository import SqlAlchemyDuelQueue, SqlAlchemyLobbyRepository
from test_captain_slots import player
from test_closed_lineups import create_lobby
from test_postgres_execution_context import execution_sessions  # noqa: F401


@pytest.fixture
def admission(client, teacher_headers, container, execution_sessions):
    workspace = container.team_workspace
    workspace._team_repository = SqlAlchemyTeamRepository(execution_sessions)
    workspace._snapshot_repository = SqlAlchemyTeamSnapshotRepository(execution_sessions)
    container.execution._run_repository = SqlAlchemyRunRepository(execution_sessions)
    container.execution._match_execution_repository = SqlAlchemyMatchExecutionRepository(execution_sessions)
    container.training_lobby._repository = SqlAlchemyLobbyRepository(execution_sessions)
    container.training_lobby._duel_queue = SqlAlchemyDuelQueue(execution_sessions)
    url = create_lobby(client, container, teacher_headers)
    headers, _, captain = player(client, url, "first")
    captain("create", name="First")
    captain("choose", character="deer")
    captain("draft", character="deer", code="def make_move(*args): return 'stay'")
    return url, headers, captain


def test_admit_once_then_match_saved_draft(client, admission, container, execution_sessions):
    url, headers, captain = admission
    endpoint = url + "/duels"
    body = {"practice": True, "bot_difficulty": "medium"}
    commits = []
    engine = execution_sessions.kw["bind"]
    def listener(conn):
        commits.append(1)

    event.listen(engine, "commit", listener)
    try:
        response = client.post(endpoint, headers=headers, json=body)
    finally:
        event.remove(engine, "commit", listener)
    assert response.status_code == 200, response.text
    assert len(commits) == 1
    ids = response.json()["run_ids"]
    assert len(ids) == 2
    get = container.execution.get_run
    assert all(get(rid).status is RunStatus.CREATED for rid in ids)
    assert client.post(endpoint, headers=headers, json=body).status_code == 422
    captain("draft", character="deer", revision=1, code="def make_move(*args): return 'up'")
    # The independent consumer uses only persisted records, without the API writer.
    container.training_lobby._duel_queue = None
    container.training_lobby.run_due_matchmaking_cycles()
    container.training_lobby.run_due_matchmaking_cycles()
    main, peer = map(get, ids)
    assert main.status is peer.status is RunStatus.QUEUED
    assert main.match_execution_id and main.match_execution_id == peer.match_execution_id
    assert len(container.execution.list_runs(lobby_id=main.lobby_id)) == 2
    snapshot = container.team_workspace.get_snapshot(main.snapshot_id)
    assert "return 'stay'" in snapshot.codes_by_slot["p1"]


def test_broken_pair_leaves_no_bot_or_snapshot(client, container, admission, execution_sessions, monkeypatch):
    url, headers, _ = admission
    queue = container.training_lobby._duel_queue
    save = queue.enqueue

    def duplicate_id(bot, snapshots, runs):
        runs[1].run_id = runs[0].run_id
        save(bot, snapshots, runs)

    monkeypatch.setattr(queue, "enqueue", duplicate_id)
    with pytest.raises(IntegrityError):
        client.post(url + "/duels", headers=headers, json={"practice": True, "bot_difficulty": "easy"})
    with execution_sessions() as session:
        for model in (RunOrm, WorkspaceTeamSnapshotOrm):
            assert session.scalar(select(func.count()).select_from(model)) == 0
        assert session.scalar(select(func.count()).select_from(WorkspaceTeamOrm)) == 1


def test_burst_waits_for_quiet_then_refreshes_once(client, admission, container, monkeypatch):
    from datetime import timedelta
    from types import SimpleNamespace
    from unittest.mock import Mock
    from training_lobby.application import service

    url, headers, _ = admission
    second, _, captain = player(client, url, "second")
    captain("create", name="Second")
    captain("choose", character="elf")
    captain("draft", character="elf", code="def make_move(*args): return 'stay'")
    lobby = container.training_lobby
    ids = []
    for user in [headers, second]:
        response = client.post(url + "/duels", headers=user, json={"practice": True, "bot_difficulty": "easy"})
        assert response.status_code == 200
        ids.append(response.json()["run_id"])
    get = container.execution.get_run
    last = get(ids[-1]).created_at
    if not last.tzinfo:
        last = last.replace(tzinfo=service.utc_now().tzinfo)
    monkeypatch.setattr(service, "utc_now", lambda: last)
    assert not lobby.run_due_matchmaking_cycles(batch_duels=True)
    monkeypatch.setattr(service, "utc_now", lambda: last + timedelta(seconds=1))
    lobby.run_due_matchmaking_cycles(batch_duels=True)
    assert all(get(rid).status is RunStatus.QUEUED for rid in ids)
    clock = Mock(return_value=1)
    monkeypatch.setattr(service, "time", SimpleNamespace(monotonic=clock))
    cleanup = Mock()
    monkeypatch.setattr(lobby, "cleanup_training_match_archive", cleanup)
    for rid in ids:
        finished = container.execution.finish_run(rid, {"status": "finished", "scores": {get(rid).team_id: 1}})
        assert lobby.defer_duel_maintenance(finished)
        assert not get(rid).completion_pending
        assert container.spectator_replay.get_by_run_id(rid).run_id == rid
    lobby.flush_duel_maintenance()
    cleanup.assert_not_called()
    clock.return_value = 3
    with monkeypatch.context() as patch:
        refresh = Mock(side_effect=service.ConflictError("concurrent result"))
        patch.setattr(lobby, "reconcile_training_lobby_status", refresh)
        lobby.flush_duel_maintenance()
        refresh.assert_called_once_with(lobby_id=url.split("/")[-1])
        cleanup.assert_not_called()
    lobby.flush_duel_maintenance()
    lobby.flush_duel_maintenance()
    cleanup.assert_called_once_with(lobby_id=url.split("/")[-1])
