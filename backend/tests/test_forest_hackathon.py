"""Hackathon rehearsal using real student sessions, scheduler, Redis and Python worker."""

from collections import Counter
from datetime import timedelta
import os
from pathlib import Path

import pytest
import test_distributed_execution as execution
from shared.kernel import utc_now
from competition.domain.series import series_groups

distributed = execution.distributed
worker = execution.worker
ROOT = Path(__file__).resolve().parents[2] / "games" / "enchanted_forest"


def test_seats_and_encounters():
    for n in range(2, 20):
        teams = list(map(str, range(n)))
        schedule = series_groups(teams, 4, "seed")
        assert len(schedule) == n
        assert all(sorted(seat) == sorted(teams) for seat in zip(*schedule))
        assert all(len(set(group)) == min(n, 4) for group in schedule)
        if n == 5:
            assert all(
                sum(a in g and b in g for g in schedule) == 3 for a in teams for b in teams if a != b
            )


def _play_hosted_series(client, cid, runs, teacher, student, monkeypatch):
    """Drive the same public endpoints as the projection screen, without sleeping."""
    base = f"/api/v1/competitions/{cid}"
    now = utc_now()
    monkeypatch.setattr("competition.application.service.utc_now", lambda: now)
    monkeypatch.setattr("competition.api.router.utc_now", lambda: now)

    def see(phase, ms=0):
        nonlocal now
        now += timedelta(milliseconds=ms)
        response = client.get(base + "/show", headers=student)
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["competition"]["hosted_show"]["phase"] == phase
        return data

    def send(data, action, headers=teacher, **extra):
        command = dict(action=action, round_index=data["round_index"], revision=data["revision"], **extra)
        return client.post(base + "/show", headers=headers, json=command)

    def act(data, action, phase, **extra):
        response = send(data, action, **extra)
        assert response.status_code == 200, response.text
        return see(phase)

    intro = see("intro")
    show = intro["competition"]["hosted_show"]
    assert sorted(map(len, show["member_names"].values())) == [3] * 5
    assert intro["game"]["renderer_url"] and 1 < show["frame_count"] <= 331
    assert {run.result_summary["replay_frame_count"] for run in runs} == {show["frame_count"]}
    assert not intro["competition"]["last_scheduled_run_ids"]
    assert not intro["competition"]["winner_team_ids"]
    assert send(intro, "begin", student).status_code == 403
    assert client.post(base + "/finish", headers=teacher).is_error
    assert (
        client.post(base + "/advance", headers=teacher, json={"requested_by": "test"}).json()[
            "hosted_show"
        ]["phase"]
        == "intro"
    )
    for suffix in ["/runs", "/matches", "/bracket", "/rounds", "/show/stream?max_events=1"]:
        response = client.get(base + suffix, headers=student)
        assert response.status_code == 200
        assert all(run.run_id not in response.text for run in runs)
    assert client.get(f"/api/v1/runs?lobby_id={cid}", headers=teacher).json() == []
    for path in ["runs/{id}", "runs/{id}/watch-context", "runs/{id}/code", "replays/runs/{id}"]:
        for headers in (student, teacher):
            response = client.get("/api/v1/" + path.format(id=runs[0].run_id), headers=headers)
            assert response.status_code == 403, (path, response.text[:200])

    lineup = act(intro, "begin", "lineup")
    assert send(intro, "begin").is_error
    for i in range(5):
        lineup = see("lineup", 60000)
        match = lineup["competition"]["rounds"][0]["matches"][i]
        assert match["match_id"] == lineup["competition"]["hosted_show"]["match_id"]
        assert not match["run_ids_by_team"] and not match["scores_by_team"]
        assert not lineup["competition"]["winner_team_ids"]
        if i:
            lineup = act(act(lineup, "table", "review"), "back", "lineup")
        countdown = act(lineup, "start", "countdown")
        assert "frame" not in countdown
        names = countdown["game"]["player_names"]
        assert set(names) == set(match["team_ids"])
        for team_id, by_slot in names.items():
            expected = sorted(show["member_names"][team_id], key=lambda s: int(s.removeprefix("student")))
            assert by_slot == dict(zip(("p1", "p2", "p3"), expected, strict=True))
        if not i:
            paused = act(see("countdown", 500), "pause", "countdown")
            see("countdown", 10000)
            act(paused, "resume", "countdown")
            see("countdown", 2499)
            playing = see("playing", 1)
            assert playing["index"] == 0
            # Snowball volleys extend individual frames at seed-dependent ticks.
            def advance_frame(current, speed):
                extra = current["frame"]["frame"].get("replay_hold_ms", 0)
                duration = (show["frame_ms"] + extra) / speed
                assert see("playing", duration - 1)["index"] == current["index"]
                following = see("playing", 1)
                assert following["index"] == current["index"] + 1
                return following

            for _ in range(22):
                playing = advance_frame(playing, 1)
            assert playing["frame"]["tick"] == playing["index"] == 22
            assert "author" not in str(playing["frame"])
            paused = act(playing, "pause", "playing")
            assert see("playing", 60000)["index"] == 22
            faster = act(paused, "speed", "playing", speed=4)
            assert faster["index"] == 22
            playing = act(faster, "resume", "playing")
            for _ in range(4):
                playing = advance_frame(playing, 4)
            assert playing["index"] == 26
        else:
            assert see("playing", 3000)["index"] == 0
        duration = see("playing")["competition"]["hosted_show"]["duration_ms"]
        result = see("result", duration)["competition"]
        assert len(result["last_scheduled_run_ids"]) == (i + 1) * 4
        assert sum(row["points"] for row in result["standings"]) == (i + 1) * 6
        assert sum(result["hosted_show"]["points_by_team"].values()) == 6
        assert result["rounds"][0]["matches"][i]["scores_by_team"]
        if i < 4:
            assert result["status"] == "running" and not result["winner_team_ids"]
            see("standings", 5000)
            see("lineup", 6500)
    assert client.post(base + "/finish", headers=teacher).is_error
    podium = see("podium", 5000)
    assert podium["competition"]["status"] == "completed"
    assert len(podium["competition"]["winner_team_ids"]) == 5
    final = act(podium, "table", "final")
    act(final, "podium", "podium")


@pytest.mark.parametrize("presentation", ["instant", "hosted"])
def test_five_teams(distributed, client, teacher_headers, monkeypatch, presentation):
    container, queue = distributed
    if image := os.getenv("ARENA_REHEARSAL_IMAGE"):
        monkeypatch.setattr(worker.settings, "execution_mode", "docker")
        monkeypatch.setattr(worker.settings, "docker_image", image)
    game = next(g for g in container.game_catalog.list_games() if g.slug == "enchanted_forest_v1")
    created = client.post(
        "/api/v1/lobbies",
        headers=teacher_headers,
        json=dict(
            game_id=game.game_id,
            title="Пять команд",
            access="code",
            access_code="snow",
            max_teams=5,
            kind="training",
        ),
    )
    assert created.status_code == 200 and created.json()["team_play"], created.text
    url = "/api/v1/lobbies/" + created.json()["lobby_id"]
    sessions, ids, teams = [], [], []

    def act(i, action, denied=False, **data):
        response = client.post(url + "/roster", headers=sessions[i], json=dict(action=action, **data))
        if denied:
            assert 400 <= response.status_code < 500, response.text
        else:
            assert response.status_code == 200, response.text
            return response.json()

    for i in range(15):
        token = client.post(
            "/api/v1/auth/dev-login", json=dict(nickname=f"student{i}", role="student")
        ).json()
        sessions.append({"X-Session-Id": token["session_id"]})
        if not i:
            assert client.post(url + "/join", headers=sessions[i], json={}).status_code >= 400
        res = client.post(url + "/join", headers=sessions[i], json={"access_code": "snow"})
        assert res.status_code == 200, res.text
        ids.append(client.get(url + "/roster", headers=sessions[i]).json()["me"])
    for i in range(0, 15, 3):
        crest = ("stag", "tower", "sun", "bee", "fox")[i // 3]
        if i:
            act(i, "create", name=f"Team {i}", crest="stag", denied=True)
        data = act(i, "create", name=f"Team {i}", crest=crest)
        assert next(team["crest"] for team in data["teams"] if team["captain"] == ids[i]) == crest
        teams.append(data["members"][ids[i]]["team_id"])
        act(i, "invite", target="absent", denied=True)
        for j in (i + 1, i + 2):
            inv = next(iter(act(i, "invite", target=ids[j])["invites"]))
            act(i, "accept", target=inv, denied=True)
            act(j, "accept", target=inv)
        act(i + 1, "rename", name="No", denied=True)
        act(i + 1, "crest", crest="owl", denied=True)
        if i:
            act(i, "crest", crest="stag", denied=True)
        act(i, "crest", crest="absent", denied=True)
        act(i, "queue", denied=True)
        for j, (role, example) in enumerate(
            zip(("deer", "elf", "grinch"), ("courier", "scout", "defender"))
        ):
            act(i + j, "choose", character=role)
            code = (ROOT / f"examples/{example}.py").read_text()
            code = (
                code.replace("    me = state", f'    print("author{i + j}")\n    me = state')
                + "\n#"
                + "x" * 10000
            )
            act(i + j, "draft", character=role, code=code)
            act(i + j, "draft", character=role, code="stale", denied=True)
            view = act(i + j, "publish", character=role, revision=1)
            assert all("code" not in p for uid, p in view["members"].items() if uid != ids[i + j])
    source_path = url + "/roster/teams/" + teams[0] + "/code/p2"
    for viewer in [sessions[0], sessions[1], sessions[3]]:
        assert client.get(source_path, headers=viewer).status_code == 403
    published = client.get(source_path, headers=teacher_headers)
    assert published.status_code == 200 and "no-store" in published.headers["Cache-Control"]
    assert published.json()["author"] == ids[1] and "author1" in published.json()["published"]["code"]
    assert published.json()["draft"] is None
    assert client.get(source_path[:-1] + "4", headers=teacher_headers).status_code == 404
    assert client.get(source_path.replace(teams[0], "absent"), headers=teacher_headers).status_code == 404
    duel = client.post(url + "/duels", headers=sessions[0], json={"opponent_team_id": teams[1]})
    assert duel.status_code == 200, duel.text
    assert worker._pull_and_execute_once()["status"] == "completed"
    start = client.post(
        url + "/competitions/start",
        headers=teacher_headers,
        json=dict(
            title="Зачёт",
            format="balanced_series",
            match_size=4,
            tie_break_policy="shared_advancement",
            presentation_mode=presentation,
        ),
    )
    assert start.status_code == 200, start.text
    assert start.json()["participant_count"] == 5
    act(0, "crest", crest="comet", denied=True)
    cid = start.json()["competition_id"]
    act(0, "remove", target=ids[1], denied=True)
    act(1, "choose", character="deer", denied=True)
    assert queue.stats()["queue_depth"] == 5
    for _ in range(5):
        result = worker._pull_and_execute_once()
        assert result["status"] == "completed", result
    runs = container.execution.list_runs(lobby_id=cid)
    assert Counter(run.team_id for run in runs) == {team: 4 for team in teams}
    assert len({run.snapshot_id for run in runs}) == 5
    if presentation == "hosted":
        # All five matches are calculated before the first countdown. Show controls
        # only advance the saved recordings and never run a student's code again.
        assert queue.stats()["known_count"] == 0
        calculated = {run.run_id: run.finished_at for run in runs}
        assert len(calculated) == 20 and all(calculated.values())
        _play_hosted_series(client, cid, runs, teacher_headers, sessions[1], monkeypatch)
        assert queue.stats()["known_count"] == 0
        assert {run.run_id: run.finished_at for run in container.execution.list_runs(lobby_id=cid)} == calculated
    standings = client.get("/api/v1/competitions/" + cid, headers=sessions[1]).json()
    assert standings["status"] == "completed", standings
    table = standings["standings"]
    assert sum(row["points"] for row in table) == 30
    # Identical strategies rotate through every seat on the same board.
    assert all(row["played"] == 4 and row["points"] == 6 and row["rank"] == 1 for row in table)
    assert len({row["score"] for row in table}) == 1
    assert set(standings["winner_team_ids"]) == {row["team_id"] for row in table if row["rank"] == 1}
    assert len({run.execution_options["seed"] for run in runs}) == 1
    assert all(r["score"] > 0 for r in table)
    first = next(r for r in runs if r.team_id == teams[0])
    for i in [0, 1, 2]:
        source = client.get(f"/api/v1/runs/{first.run_id}/code", headers=sessions[i])
        assert list(source.json()["codes_by_slot"]) == [f"p{i + 1}"]
        replay = client.get(f"/api/v1/replays/runs/{first.run_id}", headers=sessions[i])
        assert replay.status_code == 200
        recording = replay.json()
        frames = recording["frames"]
        last = frames[-1]["frame"]
        assert 1 < len(frames) == last["tick"] + 1 <= 331
        assert frames[-1]["phase"] == "finished"
        assert last["event_left"] == last["turns_left"] == 0
        assert last["turn_limit"] == 330 and last["next_event"] is None
        star = max(t["lights"] for t in last["teams"].values()) >= 4
        assert last["finish_reason"] == ("star" if star else "turn_limit")
        assert star or last["tick"] == 330
        for item in frames[:-1]:
            frame = item["frame"]
            assert frame["turns_left"] == 330 - frame["tick"]
            assert all(team["lights"] < 4 for team in frame["teams"].values())
            if 120 <= frame["tick"] < 150:
                assert frame["event"] == "big_bases" and frame["event_left"] == 150 - frame["tick"]
            if 210 <= frame["tick"] < 230:
                assert frame["event"] == "blizzard"
            if frame["tick"] >= 230:
                assert frame["event"] == "big_bases"
                assert frame["event_left"] == frame["turns_left"]
                assert all(len(team["base_zones"]) == 2 for team in frame["teams"].values())
        lines = [e["message"] for e in recording["events"] if e["type"] == "bot_print"]
        assert set(lines) == {f"author{i}"}
    assert client.get(f"/api/v1/runs/{first.run_id}/code", headers=sessions[3]).status_code == 403
    print(table)
    end = client.post(url + f"/competitions/{cid}/finish", headers=teacher_headers)
    assert end.status_code == 200, end.text
    assert end.json()["participant_count"] == 5
    act(0, "remove", target=ids[1])
    context = client.get(f"/api/v1/runs/{first.run_id}/watch-context", headers=sessions[0]).json()
    participant = next(p for p in context["participants"] if p["team_id"] == teams[0])
    assert participant["my_slots"] == ["p1"]
    assert participant["names_by_slot"] == {"p1": "student0", "p2": "student1", "p3": "student2"}
    assert client.get(source_path, headers=teacher_headers).status_code == 404
    invite = next(iter(act(0, "invite", target=ids[1])["invites"]))
    act(1, "accept", target=invite)
    restored = act(1, "choose", character="elf")
    assert restored["members"][ids[1]]["revision"] == 1
    assert not next(t for t in restored["teams"] if t["id"] == teams[0])["ready"]
    act(1, "choose", character="grinch")
    act(0, "choose", character="grinch", denied=True)
    act(0, "transfer", target=ids[1])
    act(0, "rename", name="Новое", denied=True)
    act(1, "rename", name="Новое")
    act(0, "crest", crest="oak", denied=True)
    updated = act(1, "crest", crest="oak")
    assert next(t["crest"] for t in updated["teams"] if t["id"] == teams[0]) == "oak"
    reused = act(3, "crest", crest="stag")
    assert next(t["crest"] for t in reused["teams"] if t["id"] == teams[1]) == "stag"
    history = client.get("/api/v1/competitions/" + cid, headers=sessions[1]).json()
    assert history["participant_names"][teams[0]] == "Team 0"
    assert history["participant_crests"][teams[0]] == "stag"
    assert len(history["participant_crests"]) == 5
    act(3, "disband")
    act(1, "crest", crest="stag")
    assert history["created_at"].endswith(("Z", "+00:00"))


def test_retry_retains_seed_and_shared_first_place(client, container, teacher_headers):
    game = container.game_catalog.get_game_by_slug("enchanted_forest_v1")
    created = client.post(
        "/api/v1/lobbies",
        headers=teacher_headers,
        json=dict(game_id=game.game_id, title="Повтор", access="public", max_teams=2, kind="training"),
    )
    base = "/api/v1/lobbies/" + created.json()["lobby_id"]
    for _ in range(2):
        response = client.post(base + "/roster", headers=teacher_headers, json={"action": "demo"})
        assert response.status_code == 200, response.text
    started = client.post(
        base + "/competitions/start",
        headers=teacher_headers,
        json=dict(
            title="Повтор", format="balanced_series", match_size=2, tie_break_policy="shared_advancement"
        ),
    )
    comp = "/api/v1/competitions/" + started.json()["competition_id"]

    def read():
        return client.get(comp, headers=teacher_headers).json()

    def complete(match):
        scores = {team: 42 for team in match["team_ids"]}
        result = dict(
            status="finished",
            scores=scores,
            placements=dict.fromkeys(scores, 1),
            metrics={},
            frames=[{"tick": 0, "frame": {}}],
            tie_resolution="explicit_tie",
        )
        run_id = match["run_ids_by_team"][match["team_ids"][0]]
        response = client.post(f"/api/v1/internal/runs/{run_id}/finished", json={"payload": result})
        assert response.status_code == 200, response.text

    first, second = read()["rounds"][0]["matches"]
    before = {key: container.execution.get_run(value) for key, value in first["run_ids_by_team"].items()}
    primary = before[first["team_ids"][0]]
    assert (
        client.post(f"/api/v1/internal/runs/{primary.run_id}/failed", json={"message": "Сбой"}).status_code
        == 200
    )
    complete(second)
    assert read()["status"] == "paused"
    assert all(r["played"] == 1 for r in read()["standings"])
    response = client.post(comp + "/matches/" + first["match_id"] + "/retry", headers=teacher_headers)
    assert response.status_code == 200, response.text
    retry = read()["rounds"][0]["matches"][0]
    for team, rid in retry["run_ids_by_team"].items():
        run = container.execution.get_run(rid)
        assert before[team].snapshot_id == run.snapshot_id
        assert run.execution_options["seed"] == (
            before[team].execution_options.get("seed") or before[team].run_id
        )
    complete(retry)
    assert read()["status"] == "completed"
    assert set(read()["winner_team_ids"]) == set(first["team_ids"])
    assert all(r["rank"] == 1 and r["points"] == 1 for r in read()["standings"])


def test_staff_training_lineup_outside_capacity_and_standings(distributed, client, teacher_headers):
    container, _ = distributed
    game = container.game_catalog.get_game_by_slug("enchanted_forest_v1")
    room = client.post(
        "/api/v1/lobbies",
        headers=teacher_headers,
        json=dict(game_id=game.game_id, title="Проверка", access="public", max_teams=2, kind="training"),
    ).json()
    base = "/api/v1/lobbies/" + room["lobby_id"]

    def login(role):
        token = client.post("/api/v1/auth/dev-login", json=dict(nickname=role, role=role)).json()
        headers = {"X-Session-Id": token["session_id"]}
        assert client.post(base + "/join", headers=headers, json={}).status_code == 200
        return headers

    admin = login("admin")
    student = login("student")

    def act(action, headers=admin, denied=False, **data):
        response = client.post(base + "/roster", headers=headers, json=dict(action=action, **data))
        if denied:
            assert 400 <= response.status_code < 500, response.text
        else:
            assert response.status_code == 200, response.text
            return response.json()

    act("create_training", student, denied=True, name="No")
    act("demo")
    demo = act("demo")["teams"][0]["id"]
    act("refresh_demo", student, denied=True, team_id=demo)
    act("refresh_demo", team_id=demo)
    act("create", student, denied=True, name="No room")
    roster = act("create_training", name="Контроль")
    uid = roster["me"]
    tid = roster["members"][uid]["team_id"]
    assert roster["teams"][-1]["training_only"]
    act("refresh_demo", denied=True, team_id=tid)
    act("choose", student, denied=True, slot="p1", character="elf", team_id=tid)
    act("choose", teacher_headers, denied=True, slot="p1", character="elf", team_id=tid)
    act("choose", denied=True, character="elf")
    act("choose", slot="p1", character="elf")
    act("queue", denied=True)
    act("observe", denied=True)
    sources = {}
    for i, character in enumerate(["elf", "elf", "grinch"], 1):
        slot = f"p{i}"
        sources[slot] = f'def make_move(x, y, field, state):\n    return "collect"  # {i}\n'
        act("draft", slot=slot, character=character, code=sources[slot])
        act("draft", denied=True, slot=slot, character=character, code="stale")
        roster = act("publish", slot=slot, character=character, revision=1)
    assert roster["teams"][-1]["ready"]
    assert {s: pos["code"] for s, pos in roster["members"][uid]["positions"].items()} == sources
    visible = client.get(base + "/roster", headers=student).json()
    assert all("code" not in p for p in visible["members"][uid]["positions"].values())
    act("draft", slot="p1", character="elf", revision=1, code='def make_move(x, y, field, state):\n    return "right"')
    url = base + "/roster/teams/" + tid + "/code/"
    source = client.get(url + "p1", headers=teacher_headers).json()
    assert source["published"] == {"revision": 1, "code": sources["p1"]}
    assert source["draft"]["revision"] == 2 and "right" in source["draft"]["code"]
    assert client.get(url + "p2", headers=admin).json()["published"]["code"] == sources["p2"]
    assert client.get(url + "p1", headers=student).status_code == 403
    assert client.get(url.replace(tid, demo) + "p1", headers=admin).json()["published"]["code"]
    for practice in [True, False]:
        duel = client.post(
            base + "/duels", headers=admin, json=dict(opponent_team_id=demo, practice=practice)
        )
        assert duel.status_code == 200, duel.text
        assert worker._pull_and_execute_once()["status"] == "completed"
        run = duel.json()["run_id"]
        context = client.get(f"/api/v1/runs/{run}/watch-context", headers=admin).json()
        names = {p["team_id"]: p["names_by_slot"] for p in context["participants"]}
        assert names[tid] == {"p1": "admin", "p2": "admin", "p3": "admin"}
        assert names[demo] == {}
        saved = client.get("/api/v1/runs/" + run + "/code", headers=admin).json()["codes_by_slot"]
        assert ("right" in saved["p1"]) == practice
        if practice:
            act("queue")
            live = client.get(base, headers=admin).json()
            assert any(g["kind"] == "practice" for g in live["current_match_groups"])
            assert tid in live["queued_team_ids"]
            assert tid not in live["playing_team_ids"]
            act("stop")
        assert saved["p2"] == sources["p2"]
        assert client.get("/api/v1/runs/" + run + "/code", headers=student).status_code == 403
    denied = client.post(
        base + "/competitions/start",
        headers=admin,
        json=dict(
            title="Серия",
            format="balanced_series",
            match_size=2,
            tie_break_policy="shared_advancement",
            participant_selection="selected",
            team_ids=[tid, demo],
        ),
    )
    assert 400 <= denied.status_code < 500
    assert act("queue")["teams"][-1]["queued"]
    act("stop")
    act("disband")
    assert uid not in act("observe")["members"]
    assert client.post(base + "/join", headers=admin, json={}).status_code == 200
    restored = act("create_training", name="Вторая")
    assert restored["members"][uid]["positions"]["p2"]["code"] == sources["p2"]
    started = client.post(
        base + "/competitions/start",
        headers=admin,
        json=dict(
            title="Серия", format="balanced_series", match_size=2, tie_break_policy="shared_advancement"
        ),
    )
    assert started.status_code == 200 and started.json()["participant_count"] == 2, started.text
    act("choose", denied=True, slot="p1", character="elf")
