"""Automatic duel opponents must work even in a full lobby without a demo team."""

import pytest

from team_workspace.infrastructure.sqlalchemy_repository import SqlAlchemyTeamRepository, SqlAlchemyTeamSnapshotRepository
from training_lobby.infrastructure.sqlalchemy_repository import SqlAlchemyLobbyRepository
import test_postgres_execution_context as sql
from test_captain_slots import FOREST, SLEIGH, player, publish
from test_closed_lineups import create_lobby
import test_distributed_execution as execution

distributed = execution.distributed
execution_sessions = sql.execution_sessions


@pytest.mark.parametrize("slug, roles", [FOREST, SLEIGH])
def test_automatic_duels_in_full_lobby(distributed, client, teacher_headers, slug, roles):
    container, _ = distributed
    url = create_lobby(client, container, teacher_headers, slug)
    headers, uid, captain = player(client, url, "solo")
    own = captain("create", name="Solo")["members"][uid]["team_id"]
    assert client.patch(url, headers=teacher_headers, json={"max_teams": 1}).is_success
    captain("choose", character=roles[0])
    captain("draft", character=roles[0], code="def make_move(*args): return 'stay'  # private")
    strategies = set()
    allies = set()
    for level in ("easy", "medium", "hard"):
        result = client.post(url + "/duels", headers=headers, json={"practice": True, "bot_difficulty": level})
        assert result.is_success, result.text
        rid, bid = result.json()["run_ids"]
        run = container.execution.get_run(rid)
        options = run.execution_options
        opponent = container.execution.get_run(bid).team_id
        assert opponent == options["bot_team_id"]
        assert options["bot_difficulty"] == level
        snapshot = container.team_workspace.get_snapshot
        codes = snapshot(options["duel_snapshot_ids"][own]).codes_by_slot
        allies.add(tuple(code for code in codes.values() if "# private" not in code))
        strategies.add(tuple(snapshot(options["duel_snapshot_ids"][opponent]).codes_by_slot.values()))
        assert execution.worker._pull_and_execute_once()["status"] == "completed"
        live = client.get(url, headers=headers).json()
        group = next(group for group in live["current_match_groups"] if rid in group["run_ids"])
        assert group["participant_names"][opponent] == options["bot_name"]
        assert group["kind"] == "practice"
        assert not container.team_workspace.get_team(own).slots
    assert len(strategies) == 3
    assert len(allies) == 1 and len(allies.pop()) == 2

    captain("publish", revision=1, character=roles[0])
    publish(captain, "second", "p2", roles[1])
    publish(captain, "third", "p3", roles[2])
    captain("draft", character=roles[0], revision=1, code="def make_move(*args): return 'up'")
    result = client.post(url + "/duels", headers=headers, json={"bot_difficulty": "medium"})
    assert result.is_success, result.text
    assert execution.worker._pull_and_execute_once()["status"] == "completed"
    rid = result.json()["run_id"]
    codes = client.get(f"/api/v1/runs/{rid}/code", headers=headers).json()["codes_by_slot"]
    assert len(codes) == 3 and "# private" in codes["p1"]
    assert [t["id"] for t in client.get(url + "/roster", headers=headers).json()["teams"]] == [own]
    live = client.get(url, headers=headers).json()
    assert live["participant_stats"][0]["matches_total"] == 0
    teams = client.get("/api/v1/teams", params={"game_id": live["game_id"]}, headers=teacher_headers).json()
    assert [t["team_id"] for t in teams] == [own]


def test_bot_duel_validation(client, container, teacher_headers):
    url = create_lobby(client, container, teacher_headers)
    headers, _, captain = player(client, url, "leader")
    captain("create", name="Solo")
    other, uid, ally = player(client, url, "guest")
    ally("accept", target=next(iter(captain("invite", target=uid)["invites"])))
    for payload in ({}, {"bot_difficulty": "expert"}, {"bot_difficulty": "easy"},
                    {"bot_difficulty": "easy", "opponent_team_id": "someone", "practice": True}):
        assert 400 <= client.post(url + "/duels", headers=headers, json=payload).status_code < 500
    unready = client.post(url + "/duels", headers=other, json={"bot_difficulty": "hard"})
    assert unready.status_code == 422 and "опубликуйте все программы" in unready.text
    assert client.post(url + "/duels", headers=other, json={"opponent_team_id": "someone"}).status_code == 403
    outsider, _, _ = player(client, url, "spectator")
    assert client.post(url + "/duels", headers=outsider, json={"bot_difficulty": "easy"}).status_code == 403


@pytest.mark.parametrize("slug, roles", [FOREST, SLEIGH])
def test_each_member_can_play_all_published_programs_against_bots(client, container, teacher_headers, slug, roles):
    url = create_lobby(client, container, teacher_headers, slug)
    members = [player(client, url, f"author{i}") for i in range(3)]
    _, uid, captain = members[0]
    team = captain("create", name="North")["members"][uid]["team_id"]
    for _, target, act in members[1:]:
        act("accept", target=next(iter(captain("invite", target=target)["invites"])))
    for i, (_, _, act) in enumerate(members):
        publish(act, f"published-{i}", character=roles[i])
        act("draft", character=roles[i], revision=1, code="def make_move(*args): return 'up'  # private")

    for i in (1, 2, 0):
        headers = members[i][0]
        level = ("easy", "medium", "hard")[i]
        result = client.post(url + "/duels", headers=headers, json={"bot_difficulty": level})
        assert result.is_success, result.text
        run = container.execution.get_run(result.json()["run_id"])
        options = run.execution_options
        assert not options["practice"] and options["bot_difficulty"] == level
        snapshot = container.team_workspace.get_snapshot(options["duel_snapshot_ids"][team])
        assert {k: v.split("# ")[-1].strip() for k, v in snapshot.codes_by_slot.items()} == {
            "p1": "published-0", "p2": "published-1", "p3": "published-2",
        }
        assert snapshot.lineup["authors"] == {f"p{j + 1}": member[1] for j, member in enumerate(members)}
        if i == 1:  # The first match starts immediately. Later duels wait in the queue.
            response = client.get(f"/api/v1/runs/{run.run_id}/code", headers=headers)
            assert response.json()["codes_by_slot"] == {"p2": snapshot.codes_by_slot["p2"]}


def test_independent_opponents_and_saved_snapshots(client, container, teacher_headers, execution_sessions):
    workspace = container.team_workspace
    workspace._team_repository = SqlAlchemyTeamRepository(execution_sessions)
    workspace._snapshot_repository = SqlAlchemyTeamSnapshotRepository(execution_sessions)
    container.training_lobby._repository = SqlAlchemyLobbyRepository(execution_sessions)
    url = create_lobby(client, container, teacher_headers)
    opponents = set()
    for name in ("North", "South"):
        headers, _, captain = player(client, url, name)
        captain("create", name=name)
        captain("choose", character="elf")
        captain("draft", character="elf", code="def make_move(*args): return 'stay'")
        request = {"practice": True, "bot_difficulty": "medium"}
        response = client.post(url + "/duels", headers=headers, json=request)
        assert response.is_success, response.text
        run = container.execution.get_run(response.json()["run_id"])
        assert run.match_execution_id
        bot = run.execution_options["bot_team_id"]
        opponents.add(bot)
        snapshot = workspace.get_snapshot(run.execution_options["duel_snapshot_ids"][bot])
        assert snapshot.lineup["name"] == "Средние боты"
        assert len(snapshot.codes_by_slot) == 3
        assert 400 <= client.post(url + "/duels", headers=headers, json=request).status_code < 500
    assert len(opponents) == 2
