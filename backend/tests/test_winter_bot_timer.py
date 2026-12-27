import importlib.util
import signal
from pathlib import Path

import pytest


@pytest.fixture(params=["enchanted_forest", "sleigh_chase"])
def engine(request):
    slug = request.param
    path = Path(__file__).resolve().parents[2] / "games" / slug / "engine.py"
    spec = importlib.util.spec_from_file_location(slug, path)
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    return engine


@pytest.mark.skipif(not hasattr(signal, "setitimer"), reason="requires a CPU timer")
def test_expiry_during_timer_cleanup_counts_against_only_the_current_player(monkeypatch, engine):
    code = "def make_move(*args): return 'right'"
    participants = [dict(team_id=t, codes_by_slot=dict.fromkeys(("p1", "p2", "p3"), code)) for t in "AB"]
    game = engine.Match(participants, 1)
    original = signal.getsignal(signal.SIGPROF)

    def expire_on_disarm(timer, duration):
        assert duration in (0, 1.0)
        if not duration:
            signal.getsignal(signal.SIGPROF)(signal.SIGPROF, None)

    with monkeypatch.context() as patch:
        patch.setattr(signal, "setitimer", expire_on_disarm)
        assert game.bots[0].call(lambda: "right") == "stay"
    assert signal.getsignal(signal.SIGPROF) == original
    from arena_bot_runtime import interrupt
    bot = game.bots[0]
    assert not bot.disabled and bot.timeouts == 1
    assert bot.call(lambda: "right") == "right"
    assert bot.call(interrupt) == "stay"
    assert bot.call(lambda: "right") == "right"
    assert bot.call(interrupt) == "stay"
    assert bot.disabled and bot.call(lambda: "right") == "stay"
    timeouts = [event for event in game.events if event["type"] == "bot_timeout"]
    assert len(timeouts) == 3 and "отключён" in timeouts[-1]["message"]
    assert engine.Match(participants, 1).bots[0].timeouts == 0
    assert game.bots[1].call(lambda: "right") == "right"


def test_public_replay_shows_temporary_warning_then_persistent_disable_without_private_errors(engine):
    from arena_bot_runtime import interrupt
    idle = "def make_move(*args): return 'stay'"
    participants = [dict(team_id=t, codes_by_slot=dict.fromkeys(("p1", "p2", "p3"), idle)) for t in "AB"]
    participants[1]["codes_by_slot"]["p2"] = "def make_move(*args): return private_name"
    participants[1]["codes_by_slot"]["p3"] = "def make_move(:"
    game = engine.Match(participants, 1)
    snapshot = getattr(game, "snapshot", None) or game.replay_state
    frames = [snapshot()["players"]]
    for turn in range(1, 12):
        game.bots[0].move = interrupt if turn in (1, 5, 6) else lambda *args: "stay"
        game.step(game.actions())
        frames.append(snapshot()["players"])
    assert "bot_status" not in frames[0][0]
    assert frames[1][0]["bot_status"] == dict(disabled=False, turn=1, reason="timeout", count=1, limit=3)
    assert "bot_status" not in frames[4][0]
    assert frames[5][0]["bot_status"]["count"] == 2
    assert frames[6][0]["bot_status"] == frames[-1][0]["bot_status"] == dict(
        disabled=True, turn=6, reason="timeout", count=3, limit=3)
    assert all("bot_status" not in frame[1] for frame in frames)
    assert frames[-1][4]["bot_status"] == dict(disabled=True, turn=1, reason="runtime")
    assert frames[0][5]["bot_status"] == dict(disabled=True, turn=0, reason="compile")
    assert "private_name" not in str(frames)
    assert any("private_name" in e["message"] for e in game.events)
    assert all("bot_status" not in player for player in game.players)


def test_each_winter_bot_has_one_second_per_turn(monkeypatch, engine):
    import arena_bot_runtime as runtime

    code = "def make_move(*args): return 'right'"
    participants = [dict(team_id=t, codes_by_slot=dict.fromkeys(("p1", "p2", "p3"), code)) for t in "AB"]
    game = engine.Match(participants, 1)
    assert len(game.bots) == 6
    assert runtime.TurnBudget.turn_cpu_seconds == 0.5
    assert runtime.LOAD_CPU_SECONDS == 0.5

    # Exercise the elapsed CPU check independently of OS signal delivery.
    elapsed = [0.75] * 6 + [1.01, 0.75, 0.75]
    clock = iter(value for duration in elapsed for value in (0, duration))
    with monkeypatch.context() as patch:
        patch.setattr(runtime.time, "process_time", lambda: next(clock))
        for bot in game.bots:
            assert bot.call(lambda: "right") == "right"
        assert game.bots[0].call(lambda: "right") == "stay"
        assert game.bots[1].call(lambda: "right") == "right"
        assert game.bots[0].call(lambda: "right") == "right"
    assert [bot.timeouts for bot in game.bots] == [1, 0, 0, 0, 0, 0]
    assert "1000 мс" in game.events[-1]["message"]
