"""Play the browser exercises with a fresh module per exercise, never per tick."""

import importlib.util
import json
from pathlib import Path
import sys

import pytest

from arena_tutor.turn_check import model_for_game

ROOT = Path(__file__).resolve().parents[2]

# These are test witnesses, not the criteria for passing. Other routes work too.
SOLUTIONS = {
    "enchanted_forest": {
        "deer": [
            "up up up right right right right right right down down down",
            "right right right down down down left left left",
            "right right right right right right left left left left left left",
            "right right right right",
            "up_right right right right",
        ],
        "elf": [
            "dig_down dig_down dig_down down down",
            "dig_down dig_down dig_down down down down",
            "right right right right left left left left left left up",
            "right right right right right",
            "up up up dig_up dig_up dig_up up up up",
        ],
        "grinch": [
            "collect collect collect down down build_down",
            "stay stay shoot_down",
            "stay stay stay shoot_right",
            "right right right",
            "stay stay stay shoot_up",
        ],
    },
    "sleigh_chase": {
        "elf": [
            "left left left up up up up down down down down down down",
            "right right right right down down down down down",
            "left left down down",
            "right down down down down down",
            "right right down down",
        ],
        "gunner": ["load shoot", "jump_14 shoot", "shoot load shoot", "shoot_right", "shoot_right shoot_right"],
        "snowman": ["build push push push", "collect push collect push", "down down down", "left left stay", "stay stay repair_1 stay"],
    },
}


@pytest.fixture
def runner(monkeypatch):
    def module(path):
        spec = importlib.util.spec_from_file_location(path.stem, path)
        mod = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, path.stem, mod)
        spec.loader.exec_module(mod)
        return mod

    def load(game):
        folder = ROOT / "games" / game
        for name in ("engine", "turn_checks", "scenarios"):
            module(folder / f"{name}.py")
        return module(ROOT / "frontend/src/lib/turnChecks/scenario_runner.py").play_scenario

    return load


def frames(play, code, role, case):
    results = []
    for kind, frame in play(code, role, case):
        # Serialize before resuming the generator, just like the Web Worker.
        payload = json.loads(json.dumps(frame))
        if kind == "running":
            assert "end" not in payload
            if results:
                assert payload["start"] == results[-1]["end"]
                assert payload["before"] == results[-1]["after"]
        else:
            assert kind == "result"
            results.append(payload)
    return results


@pytest.mark.parametrize("game", SOLUTIONS)
def test_browser_random_restarts_per_exercise_and_advances_between_turns(runner, game):
    play = runner(game)
    source = """import random
from random import Random, choice
initial = random.random()
random.seed()
if initial != random.random() or initial != Random().random():
    raise ValueError("initial seed changed")
def make_move(*args):
    print(random.randint(1, 1000000), choice(["up", "down"]))
    return "stay"
"""
    def logs():
        results = frames(play, source, "elf", 0)
        assert all("error" not in result for result in results)
        return [result["logs"][0] for result in results]

    first = logs()
    assert len(set(first)) > 1 and logs() == first
    check = sys.modules["turn_checks"].check_turn
    single = check(source, "elf", 0)
    assert not single.get("error") and single["logs"] == check(source, "elf", 0)["logs"]
    for forbidden in ("from random import SystemRandom", "import os"):
        assert check(forbidden + "\n" + source, "elf", 0)["error"]["line"] == 1


def draft(sequence):
    return f"""commands = {sequence.split()!r}
calls = 0
def make_move(x, y, field, state):
    global calls
    calls += 1
    print(calls)
    field[x][y] = "!"
    return commands.pop(0).replace("jump_", "jump ").replace("repair_", "repair ") if commands else "stay"
"""


def check_schema(game, frame):
    model = model_for_game(f"{game}_v1")
    data = {key: frame[key] for key in ("title", "prompt", "start", "state", "logs")}
    data["before"] = ["".join(col) for col in frame["before"]]
    move = {key: frame[key] for key in ("command", "available", "end", "target", "note", "points")}
    move["after"] = ["".join(col) for col in frame["after"]]
    model.model_validate({**data, "move": move})


@pytest.mark.parametrize("game,role,case", [
    (game, role, case)
    for game, roles in SOLUTIONS.items()
    for role in roles
    for case in range(5)
])
def test_goals_starters_and_memory(runner, game, role, case):
    play = runner(game)
    code = draft(SOLUTIONS[game][role][case])
    turns = frames(play, code, role, case)
    assert turns[-1]["won"] and not any(t["won"] for t in turns[:-1])
    assert len(turns) <= turns[0]["scenario"]["limit"]
    assert frames(play, code, role, case) == turns
    calls = 0
    for i, t in enumerate(turns, 1):
        assert t["scenario"]["step"] == i
        if t.get("automatic"):
            assert t["logs"] == []
        else:
            calls += 1
            assert t["logs"] == [str(calls)]
            check_schema(game, t)
    idle = frames(play, draft(""), role, case)
    assert not idle[-1]["won"]
    assert len(idle) == idle[0]["scenario"]["limit"] or idle[-1].get("stop")
    slot = list(SOLUTIONS[game]).index(role) + 1
    source = (ROOT / f"games/{game}/templates/p{slot}.py").read_text()
    for t in frames(play, source, role, case):
        assert "error" not in t
        check_schema(game, t)


def test_corner_rules_and_alternate_route(runner):
    play = runner("enchanted_forest")
    for case, route in enumerate([
        "up_right up_right up_right down_right down_right down_right",
        "right down_right down_right down_left left left",
    ]):
        turns = frames(play, draft(route), "deer", case)
        assert turns[-1]["won"] and len(turns) == turns[0]["scenario"]["shortest"] == 6
    # The elf can take a longer way around instead of removing the snow.
    detour = "right right right right down down down left left left left"
    assert frames(play, draft(detour), "elf", 1)[-1]["won"]


def test_wrong_goals_are_not_accepted(runner):
    forest = runner("enchanted_forest")
    partial = frames(forest, draft("right right left left left up"), "elf", 2)
    assert partial[-1]["stop"] and not partial[-1]["won"]
    robbed = frames(forest, draft("stay " * 12), "grinch", 4)[-1]
    assert robbed["points"] == -20 and not robbed["won"]
    check_schema("enchanted_forest", robbed)
    shield = frames(forest, draft("shoot_right"), "grinch", 2)
    assert "Щит" in shield[0]["note"] and not shield[-1]["won"]
    sleigh = runner("sleigh_chase")
    removed = frames(sleigh, draft("remove build"), "snowman", 1)
    assert removed[-1]["stop"] and not removed[-1]["won"]
    interrupted = frames(sleigh, draft("down down stay"), "snowman", 2)
    assert not interrupted[-1]["won"]
    assert not frames(sleigh, draft("shoot"), "gunner", 2)[-1]["won"]


@pytest.mark.parametrize("game", SOLUTIONS)
def test_preserves_frames_up_to_runtime_failure(runner, game):
    code = """n = 0
def make_move(*args):
    global n
    n += 1
    if n == 3: return 1/0
    return 'stay'
"""
    result = frames(runner(game), code, "elf", 0)
    assert len(result) == 3 and result[2]["error"]["line"] == 5
    assert "after" not in result[2] and "error" not in result[1]


@pytest.mark.parametrize("game,role", [(g, r) for g, roles in SOLUTIONS.items() for r in roles])
@pytest.mark.parametrize("limit", [1, 5, 10, 20])
def test_custom_layout_uses_actual_engine_and_never_awards_a_goal(runner, game, role, limit):
    forest = game == "enchanted_forest"
    players = (
        [[5, 3], [2, 3], [3, 3], [29, 30], [30, 29], [29, 29]]
        if forest else [[10, 12], [10, 16], [7, 15], [10, 1], [10, 0], [7, 1]]
    )
    layout = dict(players=players, trees=[[5, 5]], blocks=[[4, 8], [14, 8]],
                  giftsAt=[[9, 3] if forest else [2, 9]], limit=limit, snow=7,
                  gifts=int(role == "elf"), ammo=0 if role == "deer" else 2)
    play = runner(game)
    turns = [json.loads(json.dumps(t)) for kind, t in play(draft(""), role, -1, layout) if kind == "result"]
    assert len(turns) == limit
    for t in turns:
        assert not t["won"] and t["scenario"]["index"] == -1
        assert t["start"] == t["end"] == players[list(SOLUTIONS[game]).index(role)]
        assert t["before"][5][5] == ("#" if forest else "T")
        assert t["before"][4][8] == ("3" if forest else "w")
        assert t["before"][14][8] == ("3" if forest else "W")
        assert "post" in t
        check_schema(game, t)
