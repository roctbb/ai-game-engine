"""One real series with 15 authors, the projector, scheduler and execution worker."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from pathlib import Path
import shutil

import test_distributed_execution as execution
import test_postgres_execution_context as sql

from competition.infrastructure.sqlalchemy_repository import SqlAlchemyCompetitionRepository
from execution.infrastructure.game_packages import GamePackageStore
from shared.kernel import utc_now
from team_workspace.infrastructure.sqlalchemy_repository import (
    SqlAlchemyTeamRepository,
    SqlAlchemyTeamSnapshotRepository,
)
from training_lobby.infrastructure.sqlalchemy_repository import SqlAlchemyLobbyRepository

distributed = execution.distributed
execution_sessions = sql.execution_sessions
worker = execution.worker
ROOT = Path(__file__).resolve().parents[2] / "games" / "enchanted_forest"
ROLES = ("deer", "elf", "grinch")
EXAMPLES = {
    role: (ROOT / "examples" / f"{name}.py").read_text()
    for role, name in zip(ROLES, ("courier", "scout", "defender"), strict=True)
}


def create_lobby(client, container, teacher, slug="enchanted_forest_v1"):
    game = container.game_catalog.get_game_by_slug(slug)
    response = client.post(
        "/api/v1/lobbies", headers=teacher,
        json=dict(game_id=game.game_id, title="Пять команд", access="public", max_teams=6, kind="training"),
    )
    assert response.status_code == 200, response.text
    return "/api/v1/lobbies/" + response.json()["lobby_id"]


def start(client, url, teacher, **kwargs):
    params = dict(
        title="Закрытый выбор", format="balanced_series", match_size=4,
        tie_break_policy="shared_advancement", presentation_mode="hosted", closed_lineups=True,
    )
    return client.post(url + "/competitions/start", headers=teacher, json=params | kwargs)


def add_team(client, url, index, *, reserves=True):
    ids, players = [], []
    for i in range(3):
        login = client.post(
            "/api/v1/auth/dev-login", json=dict(nickname=f"player{index}_{i}", role="student")
        )
        headers = {"X-Session-Id": login.json()["session_id"]}
        assert client.post(url + "/join", headers=headers, json={}).is_success
        ids.append(client.get(url + "/roster", headers=headers).json()["me"])
        players.append(headers)

    def act(i, action, **data):
        response = client.post(
            url + "/roster", headers=players[i], json=dict(action=action, **data)
        )
        assert response.status_code == 200, response.text
        return response.json()

    data = act(0, "create", name=f"Команда {index}")
    tid = data["members"][ids[0]]["team_id"]
    for i in (1, 2):
        invite = next(iter(act(0, "invite", target=ids[i])["invites"]))
        act(i, "accept", target=invite)
    for i, role in enumerate(ROLES):
        act(i, "choose", character=role)
        for key in (ROLES if reserves else (role,)):
            params = dict(character=key, reserve=role != key)
            code = EXAMPLES[key] + f"\n# player{index}_{i} {key}\n"
            act(i, "draft", code=code, **params)
            view = act(i, "publish", revision=1, **params)
            assert all("reserves" not in p for uid, p in view["members"].items() if uid != ids[i])
        if reserves:
            act(i, "draft", reserve=True, character=ROLES[(i + 1) % 3], revision=1, code="# draft")
    return tid, players


class Projection:
    def __init__(self, client, teacher, cid, monkeypatch):
        self.base = "/api/v1/competitions/" + cid
        self.client, self.teacher = client, teacher
        self.now = utc_now()
        monkeypatch.setattr("competition.application.service.utc_now", lambda: self.now)
        monkeypatch.setattr("competition.api.router.utc_now", lambda: self.now)

    def read(self, phase, ms=0):
        self.now += timedelta(milliseconds=ms)
        data = self.client.get(self.base + "/show", headers=self.teacher).json()["competition"]
        self.show = data["hosted_show"]
        assert self.show["phase"] == phase, self.show
        self.match = next(
            m for m in data["rounds"][0]["matches"] if m["match_id"] == self.show["match_id"]
        )
        return data

    def send(self, action):
        return self.client.post(
            self.base + "/show", headers=self.teacher,
            json=dict(action=action, round_index=1, revision=self.show["revision"]),
        )

    def act(self, action, phase):
        response = self.send(action)
        assert response.status_code == 200, response.text
        return self.read(phase)

    def mine(self, user):
        response = self.client.get(self.base + "/lineup", headers=user)
        assert "no-store" in response.headers["cache-control"]
        return response.json()

    def vote(self, user, role, confirm=True, *, success=True, **extra):
        data = dict(match_id=self.match["match_id"], character=role, confirm=confirm)
        response = self.client.post(self.base + "/lineup", headers=user, json=data | extra)
        assert response.is_success == success, response.text
        if not success:
            assert 400 <= response.status_code < 500
        return response.json()


def test_only_opted_in_hosted_series_can_open_selection(client, container, teacher_headers):
    for slug in ("sleigh_chase_v1", "enchanted_forest_v1"):
        url = create_lobby(client, container, teacher_headers, slug)
        for _ in range(2):
            demo = client.post(url + "/roster", headers=teacher_headers, json={"action": "demo"})
            assert demo.is_success, demo.text
        for mode in ("instant", "sequential", "hosted"):
            if mode == "hosted" and slug == "enchanted_forest_v1":
                continue
            response = start(client, url, teacher_headers, match_size=2, presentation_mode=mode)
            assert 400 <= response.status_code < 500 and "Закрытый выбор" in response.text
            assert not container.competition.list_competitions(url.split("/")[-1])
        assert bool(demo.json()["closed_lineups"]) == (slug == "enchanted_forest_v1")
        assert start(client, url, teacher_headers, closed_lineups=False, match_size=2).is_success


def test_five_teams_choose_each_match(distributed, client, teacher_headers, monkeypatch, tmp_path):
    container, queue = distributed
    package = tmp_path / "games" / ROOT.name
    shutil.copytree(ROOT, package)
    container.execution.game_package_store = GamePackageStore(
        container.game_catalog, package.parent, tmp_path / "packages"
    )
    if image := os.getenv("ARENA_REHEARSAL_IMAGE"):
        monkeypatch.setattr(worker.settings, "execution_mode", "docker")
        monkeypatch.setattr(worker.settings, "docker_image", image)
    url = create_lobby(client, container, teacher_headers)
    teams = dict(add_team(client, url, i) for i in range(5))
    response = start(client, url, teacher_headers)
    assert response.status_code == 200, response.text
    cid = response.json()["competition_id"]
    screen = Projection(client, teacher_headers, cid, monkeypatch)
    assert screen.read("intro")["lineup_rules"]["limits"] == {"grinch": 2}
    screen.act("begin", "lineup")
    previous = None
    for i in range(5):
        assert not screen.send("start").is_success
        assert queue.stats()["queue_depth"] == 0
        screen.act("open_selection", "selection")
        assert screen.show["duration_ms"] == 20_000
        assert not screen.send("open_selection").is_success
        ids = screen.match["team_ids"]
        first, second, third, fourth = (teams[tid] for tid in ids)
        resting = next(players for key, players in teams.items() if key not in ids)
        assert screen.mine(resting[0]) is None and screen.mine(teacher_headers) is None
        screen.vote(resting[0], "elf", success=False)
        screen.vote(teacher_headers, "deer", success=False)
        screen.vote(first[0], "deer", slot="p2", success=False)
        if previous:
            screen.vote(first[0], "deer", match_id=previous, success=False)
        previous = screen.match["match_id"]
        view = screen.mine(first[0])
        assert view["programs"] == dict.fromkeys(ROLES, 1)
        assert list(view["choices"].values()) == list(ROLES)
        assert not view["confirmed"]
        assert not client.post(
            url + "/roster", headers=first[0], json=dict(action="choose", character="elf")
        ).is_success
        if i == 1:
            screen.read("selection", 5_000)
            screen.act("pause", "selection")
            screen.read("selection", 30_000)
            screen.vote(first[0], "deer", success=False)
            screen.act("resume", "selection")
            screen.vote(first[0], "elf", False)
            screen.read("selection", 14_999)
            screen.read("lineup", 1)
            assert screen.match["selection"]["initiative_team_id"] is None
            assert screen.match["selection"]["characters"][ids[0]]["p1"] == "elf"
        else:
            screen.vote(first[0], "grinch", False)
            screen.vote(first[1], "grinch", success=False)
            assert screen.mine(first[1])["choices"]["p1"] == "grinch"
            assert screen.mine(second[0])["choices"]["p1"] == "deer"
            screen.vote(first[0], "elf")
            screen.vote(first[0], "grinch", success=False)
            screen.vote(first[1], "grinch")
            screen.vote(first[2], "grinch")
            public = screen.read("selection")
            assert screen.match["selection"]["ready_counts"][ids[0]] == 3
            assert screen.match["selection"]["initiative_team_id"] == ids[0]
            assert screen.match["selection"]["characters"] == {}
            assert "program_snapshot_id" not in str(public)
            for path in ("/show/stream?max_events=1", "/matches", "/rounds", "/bracket"):
                result = client.get(screen.base + path, headers=second[0])
                assert result.is_success
                assert '"choices"' not in result.text and '"programs"' not in result.text
                assert '"confirmed"' not in result.text and '"authors"' not in result.text
            for player in second:
                screen.vote(player, "deer")
            for player, role in zip(third, ROLES):
                screen.vote(player, role)
            for player in fourth:
                screen.vote(player, "elf")
            screen.read("lineup")
            selection = screen.match["selection"]
            assert selection["initiative_team_id"] == ids[0]
            assert list(selection["characters"][ids[0]].values()) == ["elf", "grinch", "grinch"]
            assert set(selection["characters"][ids[1]].values()) == {"deer"}
        screen.vote(first[0], "deer", success=False)
        assert not screen.match["run_ids_by_team"] and not screen.match["scores_by_team"]
        assert queue.stats()["queue_depth"] == 1
        assert len(container.execution.list_runs(lobby_id=cid)) == (i + 1) * 4
        outcome = worker._pull_and_execute_once()
        assert outcome["status"] == "completed", outcome
        run = container.execution.get_run(outcome["run_id"], include_result_payload=False)
        if i == 0:
            digest = run.execution_options["package_digest"]
            # Editing the game between selections must not change this series.
            (package / "engine.py").write_text("raise RuntimeError('new rules')\n")
        else:
            assert run.execution_options["package_digest"] == digest
        replay = container.spectator_replay.get_by_run_id(outcome["run_id"])
        expected = ids[0] if i != 1 else None
        for item in replay.frames:
            frame = item["frame"]
            used = [cue for cue in frame["effects"] if cue["kind"] == "initiative"]
            if used:
                assert len(used) == 1 and used[0]["team_id"] == expected
                assert any(
                    p["team_id"] == expected and p["slot"] == used[0]["slot"] and p["frozen"] == 2
                    for p in frame["players"]
                )
                expected = None
            assert {k for k, t in frame["teams"].items() if t.get("initiative")} == (
                {expected} if expected else set()
            )
        screen.read("lineup")
        assert screen.show["frame_count"] == len(replay.frames) <= 321
        assert not screen.match["scores_by_team"]
        screen.act("start", "countdown")
        screen.read("playing", 3_000)
        screen.read("playing", screen.show["duration_ms"] - 10)
        end = client.get(screen.base + "/show", headers=teacher_headers).json()
        assert end["index"] == len(replay.frames) - 1
        assert end["frame"]["phase"] == "finished"
        assert end["frame"]["frame"]["finish_reason"] == replay.frames[-1]["frame"]["finish_reason"]
        screen.read("result", 10)
        assert screen.match["scores_by_team"]
        for tid, run_id in screen.match["run_ids_by_team"].items():
            run = container.execution.get_run(run_id)
            snap = container.team_workspace.get_snapshot(run.snapshot_id)
            assert not snap.role_programs
            assert snap.lineup["initiative"] == (i != 1 and tid == ids[0])
            assert snap.lineup["characters"] == screen.match["selection"]["characters"][tid]
            for j, (slot, role) in enumerate(snap.lineup["characters"].items()):
                assert snap.codes_by_slot[slot].endswith(f"# player{list(teams).index(tid)}_{j} {role}\n")
        if i < 4:
            screen.act("next", "standings")
            screen.act("next", "lineup")
    final = screen.act("next", "podium")
    assert final["status"] == "completed"
    assert all(row["played"] == 4 for row in final["standings"])
    assert sum(row["points"] for row in final["standings"]) == 30
    assert set(final["winner_team_ids"]) == {
        row["team_id"] for row in final["standings"] if row["rank"] == 1
    }
    runs = container.execution.list_runs(lobby_id=cid)
    assert Counter(run.team_id for run in runs) == {tid: 4 for tid in teams}
    assert len({run.execution_options["seed"] for run in runs}) == 1
    assert not queue.stats()["known_count"]
    assert client.post(url + "/competitions/" + cid + "/finish", headers=teacher_headers).is_success


def test_publications_and_decisions_round_trip_in_storage(
    execution_sessions, client, container, teacher_headers, monkeypatch
):
    """No step depends on the identity of an ORM object from a previous request."""
    workspace = container.team_workspace
    workspace._team_repository = SqlAlchemyTeamRepository(execution_sessions)
    workspace._snapshot_repository = SqlAlchemyTeamSnapshotRepository(execution_sessions)
    container.training_lobby._repository = SqlAlchemyLobbyRepository(execution_sessions)
    container.competition._repository = SqlAlchemyCompetitionRepository(execution_sessions)

    url = create_lobby(client, container, teacher_headers)
    tid, first = add_team(client, url, 0)
    other, second = add_team(client, url, 1, reserves=False)
    team = workspace.get_team(tid)
    assert set(team.role_programs["p1"]) == {"elf", "grinch"}
    for role, reserve in (("elf", "deer"), ("deer", "elf")):
        response = client.post(
            url + "/roster", headers=first[0], json=dict(action="choose", character=role)
        )
        assert response.is_success, response.text
        team = workspace.get_team(tid)
        assert team.slots["p1"].code.endswith(f"# player0_0 {role}\n")
        assert team.role_programs["p1"][reserve].code.endswith(f"# player0_0 {reserve}\n")
        assert role not in team.role_programs["p1"]
    response = start(client, url, teacher_headers, match_size=2)
    assert response.is_success, response.text
    cid = response.json()["competition_id"]
    # Simulate another library revision after the initial snapshot was saved.
    team.publish_reserve("p1", "elf", "def make_move(*args): return 'stay'", 99)
    workspace._team_repository.save(team)
    screen = Projection(client, teacher_headers, cid, monkeypatch)
    screen.read("intro")
    screen.act("begin", "lineup")
    assert screen.mine(first[0])["programs"]["elf"] == 1
    assert screen.mine(second[0])["programs"] == {"deer": 1}
    screen.act("open_selection", "selection")
    screen.vote(second[0], "elf", success=False)
    screen.vote(first[0], "elf")
    screen.read("selection", 4500)
    screen.act("pause", "selection")
    screen.read("selection", 35_000)
    view = screen.mine(first[1])
    assert view["paused"] and view["remaining_ms"] == 15_500
    assert view["confirmed"] == ["p1"] and view["choices"]["p1"] == "elf"
    assert screen.mine(second[1])["choices"]["p1"] == "deer"
    screen.act("resume", "selection")
    screen.vote(first[1], "elf")
    screen.vote(first[2], "elf")
    screen.read("selection", 15_499)
    screen.now += timedelta(milliseconds=1)
    screen.vote(second[0], "deer", success=False)
    screen.read("lineup")
    sealed = screen.match["selection"]
    assert sealed["characters"][tid] == dict.fromkeys(("p1", "p2", "p3"), "elf")
    assert sealed["ready_counts"] == {tid: 3, other: 0}
    assert sealed["initiative_team_id"] == tid
    runs = container.execution.list_runs(lobby_id=cid)
    assert len(runs) == 2
    run = next(r for r in runs if r.team_id == tid)
    match = workspace.get_snapshot(run.snapshot_id)
    assert match.lineup["initiative"] and not match.role_programs
    assert match.codes_by_slot["p1"].endswith("# player0_0 elf\n")
    assert match.revisions_by_slot["p1"] == 1


def test_simultaneous_confirmations_award_one_bonus_and_schedule_once(
    client, container, teacher_headers, monkeypatch
):
    url = create_lobby(client, container, teacher_headers)
    teams = dict(add_team(client, url, i, reserves=False) for i in range(2))
    response = start(client, url, teacher_headers, match_size=2)
    assert response.is_success, response.text
    cid = response.json()["competition_id"]
    screen = Projection(client, teacher_headers, cid, monkeypatch)
    screen.read("intro")
    screen.act("begin", "lineup")
    screen.act("open_selection", "selection")
    for players in teams.values():
        screen.vote(players[0], "deer")
        screen.vote(players[1], "elf")
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda players: screen.vote(players[2], "grinch"), teams.values()))
    screen.read("lineup")
    assert screen.match["selection"]["ready_counts"] == dict.fromkeys(teams, 3)
    leader = screen.match["selection"]["initiative_team_id"]
    assert leader in teams
    assert len(container.execution.list_runs(lobby_id=cid)) == 2
    for run in container.execution.list_runs(lobby_id=cid):
        snapshot = container.team_workspace.get_snapshot(run.snapshot_id)
        assert snapshot.lineup["initiative"] is (run.team_id == leader)


def test_retry_uses_the_same_confirmed_lineup_and_initiative(
    client, container, teacher_headers, monkeypatch
):
    url = create_lobby(client, container, teacher_headers)
    leader, players = add_team(client, url, 0)
    add_team(client, url, 1, reserves=False)
    response = start(client, url, teacher_headers, match_size=2)
    assert response.is_success, response.text
    cid = response.json()["competition_id"]
    screen = Projection(client, teacher_headers, cid, monkeypatch)
    screen.read("intro")
    screen.act("begin", "lineup")
    screen.act("open_selection", "selection")
    for player in players:
        screen.vote(player, "deer")
    screen.read("lineup", 20_000)
    sealed = screen.match["selection"]
    assert sealed["initiative_team_id"] == leader
    assert set(sealed["characters"][leader].values()) == {"deer"}
    old = container.execution.list_runs(lobby_id=cid)
    assert len(old) == 2
    primary = next(run for run in old if run.run_id == run.match_primary_run_id)
    container.execution.fail_run(primary.run_id, "Сбой расчёта")
    screen.read("issue")
    retry = client.post(
        screen.base + "/matches/" + screen.match["match_id"] + "/retry", headers=teacher_headers
    )
    assert retry.is_success, retry.text
    screen.read("lineup")
    assert screen.match["selection"] == sealed
    assert not screen.send("open_selection").is_success
    screen.vote(players[0], "elf", success=False)
    previous = {run.run_id for run in old}
    fresh = [r for r in container.execution.list_runs(lobby_id=cid) if r.run_id not in previous]
    assert len(fresh) == len(old)
    assert {r.team_id: r.snapshot_id for r in fresh} == {r.team_id: r.snapshot_id for r in old}
