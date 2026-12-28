"""Small public situations run the actual game rules without a training match."""

import importlib.util
from pathlib import Path
import sys

import pytest

from arena_tutor.turn_check import model_for_game

ROOT = Path(__file__).resolve().parents[2] / "games" / "sleigh_chase"


@pytest.fixture
def check(monkeypatch):
    def load(name):
        spec = importlib.util.spec_from_file_location(name, ROOT / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    engine = load("engine")
    monkeypatch.setitem(sys.modules, "engine", engine)
    monkeypatch.setattr(engine, "run", lambda *_: pytest.fail("A check must not play a match"))
    return load("turn_checks").check_turn


@pytest.mark.parametrize(
    "slot,role,case,command,end,target,points",
    [
        (1, "elf", 0, "up", (2, 9), (2, 9), 1),
        (1, "elf", 1, "down", (13, 15), (13, 15), 10),
        (1, "elf", 2, "left", (12, 14), (12, 14), 0),
        (1, "elf", 3, "up", (12, 13), (12, 13), 0),
        (1, "elf", 4, "down", (12, 15), (12, 15), 10),
        (2, "gunner", 0, "load", (10, 16), (10, 16), 0),
        (2, "gunner", 1, "shoot", (10, 16), (10, 5), 1),
        (2, "gunner", 2, "shoot", (10, 16), (10, 5), 1),
        (2, "gunner", 3, "jump 14", (10, 16), (14, 16), 0),
        (2, "gunner", 4, "shoot", (10, 16), (11, 5), 0),
        (3, "snowman", 0, "build", (9, 15), (9, 14), 0),
        (3, "snowman", 1, "push", (9, 14), (9, 13), 0),
        (3, "snowman", 2, "repair 1", (9, 15), (9, 14), 0),
        (3, "snowman", 3, "collect", (9, 15), (9, 15), 0),
        (3, "snowman", 4, "left", (11, 13), (11, 13), 0),
    ],
)
def test_starters(check, slot, role, case, command, end, target, points):
    source = (ROOT / "templates" / f"p{slot}.py").read_text()
    turn = check(source, role, case)
    assert turn["available"] and turn["command"] == command
    assert (turn["end"], turn["target"], turn["points"]) == (end, target, points)
    assert len(turn["before"]) == 21 and len(turn["after"][0]) == 17
    data = as_tutor_check(turn)
    assert data.move.command == command and data.move.end == end
    assert data.before[2][9] == turn["before"][2][9]


def test_recovery_wind_cover_and_empty_supply(check):
    def play(role, case, cmd):
        return check(f"def make_move(*args): return {cmd!r}", role, case)

    assert "со снега" in play("elf", 3, "up")["note"]
    wind = play("elf", 4, "up")
    assert not wind["available"] and wind["state"]["moves"]["down"] == (12, 15)
    assert "защитил" in play("gunner", 4, "shoot")["note"]
    assert not play("snowman", 3, "push")["available"]
    assert "прикрывает" in play("snowman", 4, "left")["note"]


def as_tutor_check(turn):
    payload = {key: turn[key] for key in ("title", "prompt", "start", "state")}
    payload["before"] = ["".join(column) for column in turn["before"]]
    if "error" in turn:
        payload["error"] = turn["error"]
    else:
        keys = ("command", "available", "end", "target", "note", "points")
        payload["move"] = {key: turn[key] for key in keys}
        payload["move"]["after"] = ["".join(column) for column in turn["after"]]
    return model_for_game("sleigh_chase_v1").model_validate(payload)


@pytest.mark.parametrize(
    "source,kind,text,line",
    [
        ("def make_move(x)\n    pass", "compile", "SyntaxError", 1),
        ("def make_move(x):\nreturn x", "compile", "IndentationError", 2),
        ("1 / 0", "runtime", "ZeroDivisionError", 1),
        ("def make_move(*args):\n    return 1 / 0", "runtime", "ZeroDivisionError", 2),
        ("import sys", "runtime", "ImportError", 1),
        ("", "runtime", "make_move", None),
        ("def make_move(*args): return 'shoot'", "command", "shoot", None),
        ("def make_move(*args): pass", "command", "NoneType", None),
    ],
)
def test_failures_are_not_reported_as_stay(check, source, kind, text, line):
    turn = check(source, "elf", 0)
    error = turn["error"]
    assert error["kind"] == kind and text in error["message"]
    assert error.get("line") == line
    assert "command" not in turn and "after" not in turn
    data = as_tutor_check(turn)
    assert data.error.message == error["message"] and data.move is None


def test_last_turn_check_reports_expiry_and_exposes_timer(check):
    result = check("def make_move(x,y,field,state): return 'stay'", "elf", 1)
    assert as_tutor_check(result).state.gift_turns_left == 1
    assert "растаял" in result["note"] and result["points"] == 0
    assert any("P" in column for column in result["after"])


def test_separate_drafts_and_actual_board(check):
    source = """memory = []
def make_move(x, y, field, state):
    print(len(memory))
    memory.append(x)
    field[13][15] = "!"
    return "down"
"""
    free, full = [check(source, "elf", i) for i in (1, 2)]
    assert free["logs"] == full["logs"] == ["0"]
    assert free["before"][13][15] == "." and free["after"][13][15] == "B"
    assert full["before"][13][15] == "B"
    assert full["command"] == "down" and not full["available"]
    assert full["end"] == full["start"] and full["points"] == 0


def test_aim_and_jump_do_not_teleport_the_gunner(check):
    shot = check("def make_move(*args): return 'shoot_right'", "gunner", 2)
    assert shot["target"] == (11, 5) and shot["points"] == 2
    assert shot["before"][11][5] == "p" and shot["after"][11][5] == "."
    jump = check("def make_move(*args): return 'jump 4'", "gunner", 0)
    assert jump["start"] == jump["end"] and jump["target"] == (4, 16)


def test_conditional_failure_shows_helper_line_only_in_affected_case(check):
    source = """def read(x, y, field):
    return field[x + 8][y]

def make_move(x, y, field, state):
    if state["has_gift"]:
        return read(x, y, field)
    return "up"
"""
    pickup = check(source, "elf", 0)
    assert pickup["points"] == 1 and "error" not in pickup
    delivery = check(source, "elf", 1)
    assert delivery["error"]["line"] == 2
    assert delivery["error"]["message"].startswith("IndexError")
    assert "after" not in delivery
