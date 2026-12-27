"""One or two authors can supply all three programs in either winter game."""

import pytest
from test_closed_lineups import Projection, create_lobby, start
import test_distributed_execution as execution
import test_postgres_execution_context as sql
from team_workspace.infrastructure.sqlalchemy_repository import SqlAlchemyTeamRepository
from training_lobby.infrastructure.sqlalchemy_repository import SqlAlchemyLobbyRepository

distributed = execution.distributed
execution_sessions = sql.execution_sessions
worker = execution.worker


def player(client, url, nickname):
    token = client.post("/api/v1/auth/dev-login", json=dict(nickname=nickname, role="student")).json()
    headers = {"X-Session-Id": token["session_id"]}
    assert client.post(url + "/join", headers=headers, json={}).is_success
    uid = client.get(url + "/roster", headers=headers).json()["me"]

    def act(action, denied=False, **kwargs):
        response = client.post(url + "/roster", headers=headers, json=dict(action=action, **kwargs))
        if denied:
            assert 400 <= response.status_code < 500, response.text
        else:
            assert response.is_success, response.text
            return response.json()

    return headers, uid, act


def publish(act, label, slot="", character="deer", reserve=False):
    if not reserve:
        act("choose", character=character, slot=slot)
    params = dict(slot=slot, character=character, reserve=reserve)
    act("draft", code=f"def make_move(*args): return 'stay'  # {label}", **params)
    return act("publish", revision=1, **params)


def test_captain_drafts_membership_and_handover(client, container, teacher_headers, execution_sessions):
    container.team_workspace._team_repository = SqlAlchemyTeamRepository(execution_sessions)
    container.training_lobby._repository = SqlAlchemyLobbyRepository(execution_sessions)
    url = create_lobby(client, container, teacher_headers)
    _, a, captain = player(client, url, "captain")
    other_headers, b, other = player(client, url, "ally")
    _, c, third = player(client, url, "third")
    first = captain("create", name="Snow")
    tid = first["members"][a]["team_id"]
    assert set(first["members"][a]["covers"]) == {"p2", "p3"}
    publish(captain, "personal")
    publish(captain, "extra", "p3")
    publish(captain, "reserve", "p3", "elf", True)
    captain("queue", denied=True)
    captain("choose", slot="p4", character="elf", denied=True)
    ready = publish(captain, "second", "p2")
    assert ready["teams"][0]["ready"]
    me = ready["members"][a]
    assert "personal" in me["code"] and "second" in me["covers"]["p2"]["code"]
    assert "extra" in me["covers"]["p3"]["code"]
    assert "reserve" in me["covers"]["p3"]["reserves"]["elf"]["code"]
    assert captain("queue")["teams"][0]["queued"]
    invite = next(iter(captain("invite", target=b)["invites"]))
    joined = other("accept", target=invite)
    assert not joined["teams"][0]["ready"] and not joined["teams"][0]["queued"]
    assert joined["members"][b]["slot"] == "p2"
    assert "code" not in joined["members"][a]["covers"]["p3"]
    assert "reserves" not in joined["members"][a]["covers"]["p3"]
    captain("draft", slot="p2", character="deer", code="no", denied=True)
    other("choose", slot="p3", character="elf", denied=True)
    assert not other("choose", character="deer")["members"][b]["code"]
    publish(other, "ally")
    captain("draft", slot="p3", character="deer", revision=1, code="# newer")
    path = url + f"/roster/teams/{tid}/code/p3"
    assert client.get(path, headers=teacher_headers).json()["draft"]["code"] == "# newer"
    assert client.get(path, headers=other_headers).status_code == 403
    transfer = captain("transfer", target=b)
    assert not transfer["teams"][0]["ready"]
    assert not transfer["members"][a].get("covers")
    captain("choose", slot="p3", character="deer", denied=True)
    assert not other("choose", slot="p3", character="deer")["members"][b]["covers"]["p3"]["code"]
    assert publish(other, "new", "p3")["teams"][0]["ready"]
    invite = next(iter(other("invite", target=c)["invites"]))
    third("accept", target=invite)
    team = container.team_workspace.get_team(tid)
    assert team.lineup["authors"] == {"p1": a, "p2": b, "p3": c}
    assert "p3" not in team.slots and "p3" not in team.role_programs
    third("leave")
    restored = other("choose", slot="p3", character="deer")["members"][b]["covers"]["p3"]
    assert "new" in restored["code"] and not restored.get("published")


FOREST = ("enchanted_forest_v1", ("deer", "deer", "deer"))
SLEIGH = ("sleigh_chase_v1", ("gunner", "snowman", "elf"))


@pytest.mark.parametrize("slug, roles", [FOREST, SLEIGH])
def test_captain_practice_and_duel_use_the_right_drafts(distributed, client, teacher_headers, slug, roles):
    container, _ = distributed
    url = create_lobby(client, container, teacher_headers, slug)
    solo, _, captain = player(client, url, "solo")
    captain("create", name="Solo")
    publish(captain, "personal", character=roles[0])
    publish(captain, "second", "p2", roles[1])
    publish(captain, "third", "p3", roles[2])
    demo = client.post(url + "/roster", headers=teacher_headers, json={"action": "demo"}).json()
    opponent = next(t["id"] for t in demo["teams"] if t["bot"])
    captain("draft", character=roles[2], slot="p3", revision=1, code="def make_move(*args): return 'up'")
    for practice in (True, False):
        duel = client.post(
            url + "/duels", headers=solo,
            json=dict(opponent_team_id=opponent, practice=practice, practice_slot="p3" if practice else ""),
        )
        assert duel.is_success, duel.text
        assert worker._pull_and_execute_once()["status"] == "completed"
        run_id = duel.json()["run_id"]
        saved = client.get(f"/api/v1/runs/{run_id}/code", headers=solo).json()["codes_by_slot"]
        if practice:
            assert len(saved) == 1 and "'up'" in next(iter(saved.values()))
        else:
            assert {slot: code.strip().split("# ")[1] for slot, code in saved.items()} == {
                "p1": "personal", "p2": "second", "p3": "third",
            }


def test_sleigh_newcomer_uses_the_vacated_role(client, container, teacher_headers):
    url = create_lobby(client, container, teacher_headers, "sleigh_chase_v1")
    _, uid, captain = player(client, url, "captain")
    _, guest, joiner = player(client, url, "guest")
    captain("create", name="Sled")
    publish(captain, "elf", character="elf")
    publish(captain, "gunner", "p2", "gunner")
    captain("queue", denied=True)
    publish(captain, "snowman", "p3", "snowman")
    assert captain("queue")["teams"][0]["queued"]
    invitation = next(iter(captain("invite", target=guest)["invites"]))
    joined = joiner("accept", target=invitation)
    assert not joined["teams"][0]["queued"] and not joined["teams"][0]["ready"]
    assert set(joined["members"][uid]["covers"]) == {"p3"}
    assert "code" not in joined["members"][uid]["covers"]["p3"]
    captain("choose", slot="p2", character="gunner", denied=True)
    joiner("choose", character="snowman", denied=True)
    assert publish(joiner, "new gunner", character="gunner")["teams"][0]["ready"]


def test_vacancies_are_opt_in(client, container, teacher_headers):
    game = container.game_catalog.get_game_by_slug(SLEIGH[0])
    game.active_version.team_play.pop("captain_fills_vacancies")
    container.game_catalog._repository.save(game)
    url = create_lobby(client, container, teacher_headers, SLEIGH[0])
    _, uid, act = player(client, url, "sled")
    assert "covers" not in act("create", name="Sled")["members"][uid]
    act("choose", slot="p2", character="elf", denied=True)


@pytest.mark.parametrize("slug, roles, closed", [(*FOREST, False), (*FOREST, True), (*SLEIGH, False)])
def test_solo_and_duo_compete(distributed, client, teacher_headers, monkeypatch, slug, roles, closed):
    container, queue = distributed
    url = create_lobby(client, container, teacher_headers, slug)
    solo, a, captain = player(client, url, "solo")
    duo, b, leader = player(client, url, "duo")
    partner, c, mate = player(client, url, "partner")
    tid = captain("create", name="Solo")["members"][a]["team_id"]
    did = leader("create", name="Duo")["members"][b]["team_id"]
    mate("accept", target=next(iter(leader("invite", target=c)["invites"])))
    publish(captain, "first", character=roles[0])
    if slug == SLEIGH[0]:
        captain("choose", slot="p2", character=roles[0], denied=True)
    publish(captain, "second", "p2", roles[1])
    publish(captain, "third", "p3", roles[2])
    if closed:
        publish(captain, "backup", "p3", "elf", True)
    publish(leader, "leader", character=roles[0])
    publish(mate, "partner", character=roles[1])
    assert not start(client, url, teacher_headers, match_size=2, closed_lineups=closed).is_success
    if slug == SLEIGH[0]:
        leader("choose", slot="p3", character=roles[1], denied=True)
    publish(leader, "duo-extra", "p3", roles[2])
    response = start(client, url, teacher_headers, match_size=2, closed_lineups=closed,
                     presentation_mode="hosted" if closed else "instant")
    assert response.is_success, response.text
    cid = response.json()["competition_id"]
    if closed:
        screen = Projection(client, teacher_headers, cid, monkeypatch)
        screen.read("intro")
        screen.act("begin", "lineup")
        screen.act("open_selection", "selection")
        assert set(screen.mine(solo)["programs_by_slot"]) == {"p1", "p2", "p3"}
        assert set(screen.mine(duo)["programs_by_slot"]) == {"p1", "p3"}
        assert set(screen.mine(partner)["programs_by_slot"]) == {"p2"}
        screen.vote(partner, "deer", slot="p3", success=False)
        screen.vote(duo, "deer", slot="p2", success=False)
        screen.vote(solo, "elf", slot="p2", success=False)
        screen.vote(solo, "elf", slot="p3")
        screen.vote(solo, "deer", slot="p3", success=False)
        screen.vote(solo, "deer", slot="p1")
        screen.vote(solo, "deer", slot="p2")
        screen.vote(duo, "deer", slot="p3")
        screen.vote(duo, "deer", slot="p1")
        screen.vote(partner, "deer")
        screen.read("lineup")
        assert screen.match["selection"]["initiative_team_id"] == tid
    assert queue.stats()["queue_depth"] >= 1
    outcome = worker._pull_and_execute_once()
    assert outcome["status"] == "completed", outcome
    runs = container.execution.list_runs(lobby_id=cid)
    for team_id, authors in [(tid, [a, a, a]), (did, [b, c, b])]:
        run = next(r for r in runs if r.team_id == team_id)
        snapshot = container.team_workspace.get_snapshot(run.snapshot_id)
        assert snapshot.lineup["authors"] == dict(zip(["p1", "p2", "p3"], authors))
        expected = ("backup" if closed else "third") if team_id == tid else "duo-extra"
        assert expected in snapshot.codes_by_slot["p3"]
        if not closed:
            assert snapshot.lineup["characters"] == dict(zip(["p1", "p2", "p3"], roles))
