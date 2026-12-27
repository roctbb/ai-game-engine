"""Projection controls that must work independently of the game or renderer."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from competition.domain.show import HostedShow
from competition.infrastructure.sqlalchemy_repository import (
    _map_competition_from_orm,
    _map_competition_to_orm,
)
from execution.domain.result_payload import longest_replay, replay_timing, result_summary_from_payload
from shared.kernel import InvariantViolationError, utc_now
from shared.kernel.replay import ReplayTiming
from test_competition_api import _create_ready_team, _create_small_match_game, _student_headers
from test_connect5_behavior import start_series


def test_speed_and_pause_do_not_skip_frames_or_shorten_the_final_hold():
    now = utc_now()
    show = HostedShow("test", now)
    show.control("begin", now)
    with pytest.raises(InvariantViolationError):
        show.control("start", now)
    show.prepare(11, 500)
    show.control("start", now)
    show.play_after_countdown()
    now += timedelta(seconds=5)
    assert show.frame_index(now) == 4
    show.control("speed", now, 2)
    assert show.frame_index(now) == 4
    now += timedelta(milliseconds=1800)
    assert show.frame_index(now) == 10
    show.control("pause", now)
    show.control("speed", now, 1)
    now += timedelta(seconds=10)
    assert show.frame_index(now) == 10 and not show.due(now)
    restored = HostedShow.restore(show.snapshot())
    assert restored == show
    restored.control("resume", now)
    assert not restored.due(now + timedelta(milliseconds=549))
    assert restored.due(now + timedelta(milliseconds=550))


@pytest.mark.parametrize("speed", [1, 2, 4, 8])
def test_forest_volley_switches_frame_at_exact_boundary(speed):
    # Four demo teams, forest seed "171". Converting via seconds used to
    # produce 8119.999999999999 ms instead of 8120 at the start of frame 17.
    show = HostedShow("forest", utc_now(), speed=speed)
    show.prepare(321, 180, ((13, 2000), (14, 1020), (15, 1020), (16, 1020)))
    show.play_after_countdown()
    boundary = show.started_at + timedelta(milliseconds=8120 / speed)
    assert show.frame_index(boundary - timedelta(microseconds=1)) == 16
    assert show.frame_index(boundary) == 17
    assert show.frame_index(boundary + timedelta(microseconds=1)) == 17


def test_only_valid_holds_extend_replay_and_can_change_the_longest_match():
    frames = [{"frame": {"replay_hold_ms": ms}} for ms in [False, 300, 180, "30", 0, 2001, -3, 0.5]]
    summary = result_summary_from_payload({"frames": frames, "replay_holds": [[0, 40]]})
    assert summary == {"replay_frame_count": 8, "replay_holds": [[1, 300], [2, 180]]}
    delayed = SimpleNamespace(result_summary=summary, result_payload=None)
    standard = SimpleNamespace(result_summary={"replay_frame_count": 10}, result_payload=None)
    assert longest_replay([standard, delayed], 180) == ReplayTiming(8, 180, ((1, 300), (2, 180)))
    assert longest_replay([standard, delayed], 500) == ReplayTiming(10, 500)
    summary["replay_holds"].extend([[1, 100], [8, 1], ["5", 3], [4, -10], None])
    assert replay_timing(delayed, 180).duration_ms == 1920
    assert replay_timing(SimpleNamespace(result_summary=None, result_payload=None), 180) == ReplayTiming(1, 180)


def test_adjacent_slow_frames_survive_pause_speed_change_and_restart():
    now = utc_now()
    show = HostedShow("test", now)
    show.control("begin", now)
    show.prepare(4, 180, ((1, 300), (2, 180)))
    show.control("start", now)
    show.play_after_countdown()
    start = show.started_at
    assert [show.timing.start_ms(i) for i in range(5)] == [0, 180, 660, 1020, 1200]
    assert show.duration_ms == 1870
    for ms, frame in [(179, 0), (180, 1), (659, 1), (660, 2), (1019, 2), (1020, 3)]:
        assert show.frame_index(start + timedelta(milliseconds=ms)) == frame
    show.control("pause", start + timedelta(milliseconds=400))
    show = HostedShow.restore(show.snapshot())
    now = start + timedelta(seconds=10)
    show.control("speed", now, 2)
    assert show.frame_index(now) == 1
    show.control("resume", now)
    assert show.frame_index(now + timedelta(milliseconds=129)) == 1
    assert show.frame_index(now + timedelta(milliseconds=130)) == 2
    assert show.frame_index(now + timedelta(milliseconds=310)) == 3
    assert not show.due(now + timedelta(milliseconds=1159))
    assert show.due(now + timedelta(milliseconds=1160))
    assert ReplayTiming(4, 180, ((3, 300),)).reveal_ms == 840


@pytest.fixture
def clock(monkeypatch):
    now = utc_now()
    monkeypatch.setattr("competition.application.service.utc_now", lambda: now)
    monkeypatch.setattr("competition.api.router.utc_now", lambda: now)

    def advance(seconds):
        nonlocal now
        now += timedelta(seconds=seconds)

    return advance


class Screen:
    def __init__(self, client, container, cid, headers, clock):
        self.client = client
        self.container = container
        self.headers = headers
        self.cid = cid
        self.path = "/api/v1/competitions/" + cid
        self.clock = clock

    @property
    def competition(self):
        return self.container.competition.get_competition(self.cid)

    @property
    def match(self):
        current = self.competition.rounds[-1]
        return next(m for m in current.matches if m.match_id == current.show.match_id)

    def see(self, phase, seconds=0):
        self.clock(seconds)
        response = self.client.get(self.path + "/show", headers=self.headers)
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["competition"]["hosted_show"]["phase"] == phase, data
        return data

    def command(self, action):
        show = self.competition.hosted_show
        return dict(
            round_index=self.competition.rounds[-1].round_index, revision=show.revision, action=action
        )

    def post(self, path, **body):
        response = self.client.post(self.path + path, headers=self.headers, json=body)
        assert response.status_code == 200, response.text
        return response.json()

    def control(self, action):
        return self.post("/show", **self.command(action))

    def calculate(self, *, draw=False):
        first, second = self.match.team_ids
        result = dict(
            status="finished",
            metrics={"draw": draw},
            scores={first: 0.5 if draw else 1, second: 0.5 if draw else 0},
            placements={first: 1, second: 1 if draw else 2},
            frames=[
                {
                    "tick": 0,
                    "frame": {
                        "board": "start",
                        "events": [{"type": "bot_print", "message": "private text"}, {"type": "move"}],
                    },
                },
                {"tick": 1, "frame": {"board": "last", "stdout": "private text"}},
            ],
        )
        if draw:
            result["tie_resolution"] = "explicit_tie"
        self.container.execution.finish_run(self.match.run_ids_by_team[first], result)

    def play(self):
        self.see("lineup")
        self.control("start")
        frame = self.see("playing", 3)
        assert frame["frame"]["frame"] == {"board": "start", "events": [{"type": "move"}]}
        assert self.see("playing", 0.65)["frame"]["frame"] == {"board": "last"}


def _cup(client, teacher, container, clock, size, policy="locked_on_start"):
    game = _create_small_match_game(client, "test_stage", teacher)
    response = client.post(
        "/api/v1/competitions",
        headers=teacher,
        json=dict(
            game_id=game["game_id"],
            title="Кубок",
            format="single_elimination",
            tie_break_policy="manual",
            code_policy=policy,
            advancement_top_k=1,
            match_size=2,
            presentation_mode="hosted",
        ),
    )
    assert response.status_code == 200, response.text
    screen = Screen(client, container, response.json()["competition_id"], teacher, clock)
    for i in range(size):
        team = _create_ready_team(client, game["game_id"], f"Team {i}", f"student-{i}")
        screen.post("/register", team_id=team["team_id"])
    screen.post("/start", requested_by="teacher")
    assert screen.see("intro")["game"]["renderer_url"] is None
    screen.control("begin")
    return screen


def test_played_at_is_first_broadcast_frame_even_after_pause_and_speed_change(client, teacher_headers, container, clock):
    screen = _cup(client, teacher_headers, container, clock, 2)
    screen.calculate()
    screen.see("lineup")
    screen.control("start")
    screen.see("countdown", 1)
    screen.control("pause")
    clock(30)
    screen.control("resume")
    expected = screen.competition.hosted_show.started_at + timedelta(seconds=3)
    live = screen.see("playing", 2.2)
    assert live["competition"]["rounds"][0]["matches"][0]["played_at"] is None
    screen.control("pause")
    clock(10)
    screen.control("resume")
    screen.post("/show", **screen.command("speed"), speed=2)
    published = screen.see("result", 2)["competition"]["rounds"][0]["matches"][0]
    assert datetime.fromisoformat(published["played_at"]) == expected
    restored = _map_competition_from_orm(_map_competition_to_orm(screen.competition))
    assert restored.rounds[0].matches[0].show_started_at == expected


def test_elimination_with_bye_tie_break_and_code_break(client, teacher_headers, container, clock):
    screen = _cup(client, teacher_headers, container, clock, 3, "allowed_between_matches")
    outsider = _student_headers(client, "observer")
    for suffix in ["/show", "/show/stream?max_events=1"]:
        assert client.get(screen.path + suffix, headers=outsider).status_code == 403
    bye = next(m for m in screen.competition.rounds[0].matches if m.status.value == "auto_advanced")
    first = screen.match
    screen.calculate(draw=True)
    screen.play()
    assert screen.see("issue", 2)["competition"]["status"] == "paused"
    selected = first.team_ids[1]
    screen.post("/matches/resolve", round_index=1, match_id=first.match_id, advanced_team_ids=[selected])
    screen.see("result")
    screen.control("next")
    screen.see("standings")
    screen.control("next")
    screen.see("between_rounds", 120)
    stale = screen.command("next")
    screen.control("next")
    assert client.post(screen.path + "/show", headers=teacher_headers, json=stale).is_error
    assert screen.see("lineup")["round_index"] == 2
    assert set(screen.match.team_ids) == {selected, bye.team_ids[0]}
    screen.calculate()
    screen.play()
    final = screen.see("result", 2)["competition"]
    assert final["status"] == "completed" and final["winner_team_ids"] == [screen.match.team_ids[0]]
    screen.see("podium", 5)
    assert screen.post("/finish")["hosted_show"]["phase"] == "final"
    assert client.post(
        screen.path + "/show", headers=teacher_headers, json=screen.command("podium")
    ).is_error


def test_the_first_match_does_not_wait_for_the_whole_round(client, teacher_headers, container, clock):
    screen = _cup(client, teacher_headers, container, clock, 4)
    screen.calculate()
    screen.play()
    screen.control("pause")
    stored = _map_competition_from_orm(_map_competition_to_orm(screen.competition))
    assert stored.hosted_show == screen.competition.hosted_show
    assert stored.hosted_show.paused_at
    screen.control("resume")
    screen.see("result", 1)
    screen.control("next")
    screen.control("next")
    assert not screen.see("lineup")["competition"]["hosted_show"]["frame_count"]
    assert client.post(
        screen.path + "/show", headers=teacher_headers, json=screen.command("start")
    ).is_error
    screen.calculate()
    screen.play()
    screen.see("result", 2)
    screen.see("standings", 5)
    assert screen.see("lineup", 7)["round_index"] == 2


def test_retry_keeps_match_but_only_publishes_the_new_recording(client, teacher_headers, container, clock):
    screen = _cup(client, teacher_headers, container, clock, 2)
    old = screen.match.run_ids_by_team.copy()
    container.execution.fail_run(next(iter(old.values())), "Сбой")
    error = screen.see("issue")
    assert not error["competition"]["hosted_show"]["frame_count"]
    assert client.post(screen.path + "/show", headers=teacher_headers, json=screen.command("start")).is_error
    match = screen.match
    bad = client.post(
        screen.path + "/matches/resolve",
        headers=teacher_headers,
        json={
            "round_index": 1,
            "match_id": match.match_id,
            "advanced_team_ids": [match.team_ids[0]],
        },
    )
    assert bad.is_error
    screen.post("/matches/" + match.match_id + "/retry")
    screen.see("lineup")
    assert screen.match.match_id == match.match_id
    assert set(old.values()).isdisjoint(screen.match.run_ids_by_team.values())
    screen.calculate()
    assert client.get(screen.path + "/matches", headers=teacher_headers).json()[0]["played_at"] is None
    screen.play()
    screen.see("result", 2)
    assert client.get(screen.path + "/matches", headers=teacher_headers).json()[0]["played_at"]
    runs = client.get(screen.path + "/runs", headers=teacher_headers).json()
    assert {r["run_id"] for r in runs} == set(screen.match.run_ids_by_team.values())


def test_three_draws_in_a_hosted_game(client, teacher_headers, container, clock):
    competition, teams = start_series(client, teacher_headers, "hosted")
    screen = Screen(client, container, competition["competition_id"], teacher_headers, clock)
    screen.control("begin")
    first = screen.match.team_ids
    for attempt in range(1, 4):
        assert screen.match.attempt_number == attempt
        assert screen.match.team_ids == (first if attempt % 2 else first[::-1])
        screen.calculate(draw=True)
        screen.play()
        result = screen.see("result", 2)["competition"]
        if attempt < 3:
            assert not result["winner_team_ids"]
            screen.see("standings", 5)
            screen.see("lineup", 7)
    assert set(screen.see("podium", 5)["competition"]["winner_team_ids"]) == set(teams)
