"""Concurrent editor requests through the actual roster handler and SQL repositories."""
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep

import pytest

from shared.kernel import ForbiddenError, InvariantViolationError
from team_workspace.infrastructure.sqlalchemy_repository import SqlAlchemyTeamRepository
from test_closed_lineups import ROLES, add_team, create_lobby
from test_postgres_execution_context import execution_sessions  # noqa: F401
from training_lobby.api.router import update_roster
from training_lobby.application.guard import request_admissions
from training_lobby.application.roster import RosterAction
from training_lobby.infrastructure.sqlalchemy_repository import SqlAlchemyLobbyRepository


@pytest.fixture
def editors(client, container, teacher_headers, execution_sessions):
    service = container.training_lobby
    service._repository = SqlAlchemyLobbyRepository(execution_sessions)
    container.team_workspace._team_repository = SqlAlchemyTeamRepository(execution_sessions)
    url = create_lobby(client, container, teacher_headers)
    tid, players = add_team(client, url, 1, reserves=False)
    sessions = [container.identity.get_session(p["X-Session-Id"]) for p in players]
    return service, url.split("/")[-1], tid, sessions


def burst(container, editors, requests, stale=None):
    service, lid, _, sessions = editors
    batch = service.code_edits

    def send(actor, request):
        token = request_admissions.set({lid: (99 if actor == stale else 0, None, None)})
        try:
            return update_roster(lid, request, sessions[actor], container)
        finally:
            request_admissions.reset(token)

    with ThreadPoolExecutor(max_workers=len(requests)) as pool:
        # Force the exact arrival order while the leader waits for the lobby.
        with service.mutation(lid):
            futures = []
            for n, (actor, request) in enumerate(requests, 1):
                futures.append(pool.submit(send, actor, request))
                end = monotonic() + 5
                while monotonic() < end:
                    with batch._lock:
                        if len(batch._pending.get(lid, ())) == n:
                            break
                    sleep(0.001)
                else:
                    pytest.fail("editor did not enter the group")
        return [f.exception(timeout=5) or f.result() for f in futures]


def edit(i, action="publish", revision=2, code=""):
    return RosterAction(action=action, character=ROLES[i], revision=revision, code=code)


def test_same_team_stale_tabs_and_bad_code_are_independent(container, editors, monkeypatch):
    service, lid, tid, users = editors
    calls = []
    original = service._repository.save_edits

    def write(*args):
        calls.append(True)
        return original(*args)

    monkeypatch.setattr(service._repository, "save_edits", write)
    programs = ["def make_move(*args): return 'stay'  # A", "def make_move(*args): return 'up'  # B", "def bad("]
    results = burst(container, editors, [
        (0, edit(0, "draft", 1, programs[0])), (0, edit(0, "draft", 1, "stale")),
        (1, edit(1, "draft", 1, programs[1])), (2, edit(2, "draft", 1, programs[2])),
        (0, edit(0)), (1, edit(1)), (2, edit(2)), (0, edit(0, revision=1)),
    ])
    assert len(calls) == 1
    for i in (1, 6, 7):
        assert isinstance(results[i], InvariantViolationError)
    assert "другой вкладке" in str(results[1])
    assert "Python" in str(results[6])
    assert results[0]["members"][users[0].subject]["published"] == 1
    for i in (0, 1):
        view = results[4 + i]
        assert view["me"] == users[i].subject
        assert view["members"][view["me"]]["code"] == programs[i]
        assert view["members"][view["me"]]["published"] == 2
        for uid, member in view["members"].items():
            if uid != view["me"]:
                assert "code" not in member and "reserves" not in member
    team = container.team_workspace.get_team(tid)
    assert [team.slots[s].revision for s in ("p1", "p2", "p3")] == [2, 2, 1]
    assert service.get_lobby(lid).roster["members"][users[1].subject]["published"] == 2


def test_freeze_and_commit_failure_reach_all_callers(container, editors, monkeypatch):
    service, lid, _, users = editors
    requests = [(i, edit(i, "draft", 1, "changed")) for i in range(3)]
    with monkeypatch.context() as patch:
        patch.setattr("training_lobby.api.router._has_lobby_locking_competition", lambda *_: True)
        assert all(isinstance(e, InvariantViolationError) for e in burst(container, editors, requests))
    with monkeypatch.context() as patch:
        def fail(*args):
            raise RuntimeError("no commit")
        patch.setattr(service._repository, "save_edits", fail)
        assert all(isinstance(e, RuntimeError) for e in burst(container, editors, requests))
    assert not service.code_edits._pending
    for i, user in enumerate(users):
        assert service._repository.draft(lid, user.subject, ROLES[i])[0] == 1
    assert all(isinstance(r, dict) for r in burst(container, editors, requests))


def test_access_checked_for_each_waiter(container, editors, monkeypatch):
    _, _, _, users = editors
    monkeypatch.setattr("training_lobby.api.router._has_lobby_detail_access",
                        lambda **kw: kw["session"] == users[0])
    a, b = burst(container, editors, [(i, edit(i, "draft", 1, "new")) for i in (0, 1)])
    assert a["me"] == users[0].subject
    assert isinstance(b, ForbiddenError)

@pytest.mark.parametrize("stale", [0, 1])
def test_network_admission_is_request_specific_even_if_leader_is_stale(container, editors, stale):
    service, lid, _, users = editors
    responses = burst(container, editors, [(i, edit(i, "draft", 1, "new")) for i in (0, 1)], stale=stale)
    assert isinstance(responses[stale], ForbiddenError)
    assert responses[1-stale]["me"] == users[1-stale].subject
    assert service._repository.draft(lid, users[stale].subject, ROLES[stale])[0] == 1
