"""Concurrent editor requests through the actual roster handler and SQL repositories."""
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep

import pytest

from shared.kernel import ForbiddenError, InvariantViolationError
from team_workspace.infrastructure.sqlalchemy_models import WorkspaceTeamOrm
from team_workspace.infrastructure.sqlalchemy_repository import SqlAlchemyTeamRepository
from test_captain_slots import player
from test_closed_lineups import ROLES, add_team, create_lobby
from test_postgres_execution_context import execution_sessions  # noqa: F401
from training_lobby.api.router import update_roster
from training_lobby.application.guard import request_admissions
from training_lobby.application.roster import RosterAction, is_published_draft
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


def test_existing_publication_numbers_continue_without_renumbering(editors, container, execution_sessions):
    _, _, tid, _ = editors
    with execution_sessions.begin() as session:
        # Both kinds of publication predate the separate draft_revision field.
        row = session.get(WorkspaceTeamOrm, tid)
        old = {"code": "def make_move(*args): return 'stay'", "revision": 34}
        row.slots_json = {**row.slots_json, "p1": old}
        row.role_programs = {"p1": {"elf": old}}

    team = container.team_workspace.get_team(tid)
    for program in (team.slots["p1"], team.role_programs["p1"]["elf"]):
        assert is_published_draft(program, 34)
        assert not is_published_draft(program, 35)
    team.publish("p1", old["code"], draft_revision=40)
    team.publish_reserve("p1", "elf", old["code"], draft_revision=42)
    assert team.slots["p1"].revision == team.role_programs["p1"]["elf"].revision == 35


def test_autosaves_do_not_number_publications(client, container, teacher_headers, execution_sessions):
    container.training_lobby._repository = SqlAlchemyLobbyRepository(execution_sessions)
    container.team_workspace._team_repository = SqlAlchemyTeamRepository(execution_sessions)
    url = create_lobby(client, container, teacher_headers)
    _, uid, act = player(client, url, "author")
    team_id = act("create", name="North")["members"][uid]["team_id"]
    source = url + f"/roster/teams/{team_id}/code/p1"
    act("choose", character="deer")
    code = "def make_move(*args): return 'stay'"
    for role, reserve in (("deer", False), ("elf", True)):
        params = dict(character=role, reserve=reserve)
        for i in range(3):
            act("draft", revision=i, code=f"{code}  # {i}", **params)
        act("publish", revision=2, denied=True, **params)
        for _ in range(2):  # Retrying the same publication must not advance the version.
            me = act("publish", revision=3, **params)["members"][uid]
            position = me["reserves"][role] if reserve else me
            assert position["published"] == 1 and position["draft_published"]
            assert position["revision"] == 3
    assert client.get(source, headers=teacher_headers).json()["draft"] is None

    me = act("choose", character="elf")["members"][uid]
    assert me["draft_published"] and me["reserves"]["deer"]["draft_published"]
    for i in (3, 4):
        me = act("draft", character="elf", revision=i, code=f"{code}  # {i}")["members"][uid]
        assert me["published"] == 1 and not me["draft_published"]
    assert client.get(source, headers=teacher_headers).json()["draft"]["revision"] == 5
    me = act("publish", character="elf", revision=5)["members"][uid]
    assert me["published"] == 2 and me["draft_published"]
    assert client.get(source, headers=teacher_headers).json()["draft"] is None
    me = act("choose", character="deer")["members"][uid]
    assert me["published"] == 1 and me["reserves"]["elf"]["published"] == 2
    act("draft", character="elf", reserve=True, revision=5, code=code)
    elf = act("publish", character="elf", reserve=True, revision=6)["members"][uid]["reserves"]["elf"]
    assert elf["published"] == 3 and elf["draft_published"]
    team = container.team_workspace.get_team(team_id)
    snapshot = team.create_snapshot("v1", ("p1",), include_reserves=True)
    assert snapshot.revisions_by_slot == {"p1": 1}
    assert snapshot.programs_for("p1")["elf"].revision == 3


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


def test_private_history_restore_and_conflicts(client, container, teacher_headers, execution_sessions, monkeypatch):
    container.training_lobby._repository = SqlAlchemyLobbyRepository(execution_sessions)
    container.team_workspace._team_repository = SqlAlchemyTeamRepository(execution_sessions)
    url = create_lobby(client, container, teacher_headers)
    headers, uid, act = player(client, url, "author")
    other, ally, teammate = player(client, url, "ally")
    tid = act("create", name="North")["members"][uid]["team_id"]
    teammate("accept", target=next(iter(act("invite", target=ally)["invites"])))
    path = url + f"/roster/teams/{tid}/published"
    act("choose", character="deer")
    base = "def make_move(*args): return 'stay'"
    for i in range(2):
        act("draft", character="deer", revision=i, code=f"{base}  # {i}")
        act("publish", character="deer", revision=i+1)
        act("publish", character="deer", revision=i+1)
    act("draft", character="deer", revision=2, code="# work")
    personal = path + "/p1/deer"
    response = client.get(personal, headers=headers)
    assert response.headers["cache-control"] == "private, no-store"
    data = response.json()
    assert [v["revision"] for v in data["versions"]] == [2, 1]
    latest, first = (v["id"] for v in data["versions"])
    assert data["current_id"] == data["selected_id"] == latest
    assert data["code"] == base + "  # 1\n"
    assert client.get(personal, headers=other).status_code == 403
    assert client.get(personal, headers=headers, params={"publication_id": first}).json()["code"] == base + "  # 0\n"
    params = dict(team_id=tid, character="deer", slot="p1", published_revision=2)
    teammate("restore", **params, publication_id=first, revision=3, denied=True)
    act("restore", **params, publication_id=first, revision=2, denied=True)
    act("restore", **(params | {"published_revision": 1}), publication_id=latest, revision=3, denied=True)
    with monkeypatch.context() as patch:
        patch.setattr("training_lobby.api.router._has_lobby_locking_competition", lambda *_: True)
        assert client.get(personal, headers=headers).is_success
        act("restore", **params, publication_id=first, revision=3, denied=True)
    me = act("restore", **params, publication_id=first, revision=3)["members"][uid]
    assert me["code"] == base + "  # 0\n" and me["revision"] == 4
    assert not me["draft_published"] and me["published"] == 2
    assert client.get(personal, headers=headers).json() == data
    me = act("restore", **params, publication_id=latest, revision=4)["members"][uid]
    assert me["code"] == data["code"] and me["revision"] == 5 and me["draft_published"]
    assert act("publish", character="deer", revision=5)["members"][uid]["published"] == 2
    assert client.get(personal, headers=headers).json() == data

    act("choose", slot="p3", character="deer")
    reserve = dict(character="elf", reserve=True, slot="p3")
    act("draft", **reserve, code=base)
    act("publish", **reserve, revision=1)
    act("draft", **reserve, revision=1, code="# draft")
    saved = client.get(path + "/p3/elf", headers=headers).json()
    assert client.get(path + "/p3/elf", headers=headers, params={"publication_id": first}).status_code == 404
    assert client.get(path + "/p3/elf", headers=other).status_code == 403
    restore = dict(**reserve, team_id=tid, published_revision=1, revision=2)
    act("restore", **restore, publication_id=first, denied=True)
    me = act("restore", **restore, publication_id=saved["current_id"])["members"][uid]
    assert me["covers"]["p3"]["reserves"]["elf"]["code"] == base + "\n"
    assert me["covers"]["p3"]["reserves"]["elf"]["draft_published"]
    assert me["code"] == data["code"]


@pytest.mark.parametrize("warm", [False, True])
def test_migrate_private_history_before_or_after_api_warmup(execution_sessions, warm):
    import runpy
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    import sqlalchemy as sa
    from training_lobby.infrastructure.sqlalchemy_models import LobbyPublicationOrm

    upgrade = runpy.run_path(str(Path(__file__).parents[1] / "alembic/versions/0030_lobby_publications.py"))["upgrade"]
    with execution_sessions.begin() as session:
        conn = session.connection()
        table = LobbyPublicationOrm.__table__
        if not warm:
            table.drop(conn)
        with Operations.context(MigrationContext.configure(conn)):
            upgrade()
            conn.execute(table.insert(), dict(lobby_id="l", team_id="t", slot="p1", character="elf",
                                               subject="author", revision=1, code="# test", origin="published"))
            with pytest.raises(RuntimeError, match="existing publication history"):
                upgrade()
            assert conn.scalar(sa.select(table.c.revision)) == 1
