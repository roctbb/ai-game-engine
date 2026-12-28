"""Run the browser's forest scenarios against the unmodified match API."""

import importlib.util
import json
from pathlib import Path
import sys

import pytest

from arena_tutor.turn_check import model_for_game

ROOT = Path(__file__).resolve().parents[2] / "games" / "enchanted_forest"


@pytest.fixture
def checks(monkeypatch):
    def load(name):
        spec = importlib.util.spec_from_file_location(name, ROOT / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    engine = load("engine")
    monkeypatch.setitem(sys.modules, "engine", engine)
    monkeypatch.setattr(engine, "run", lambda *_: pytest.fail("A check must not play a match"))
    return load("turn_checks")


def as_tutor_check(turn):
    payload = {key: turn[key] for key in ("title", "prompt", "start", "state")}
    payload["before"] = ["".join(column) for column in turn["before"]]
    if "error" in turn:
        payload["error"] = turn["error"]
    else:
        keys = ("command", "available", "end", "target", "note", "points")
        payload["move"] = {key: turn[key] for key in keys}
        payload["move"]["after"] = ["".join(column) for column in turn["after"]]
    return model_for_game("enchanted_forest_v1").model_validate_json(json.dumps(payload))


@pytest.mark.parametrize(
    "role,case,command,target,points,available,note",
    [
        ("deer", 0, "right", (7, 2), 1, True, "подобран"),
        ("deer", 1, "left", (3, 1), 39, True, "гирлянда"),
        ("deer", 2, "down_right", (8, 4), 1, True, "подобран"),
        ("deer", 3, "down_right", (9, 6), 0, False, "диагонали"),
        ("deer", 4, "right", (29, 31), 1, True, "чужой базы"),
        ("elf", 0, "right", (7, 2), 1, True, "подобран"),
        ("elf", 1, "dig_down", (8, 5), 0, True, "последний слой"),
        ("elf", 2, "collect", (6, 2), 0, True, "запасе 2"),
        ("elf", 3, "shoot_left", (27, 2), 0, True, "Попадание"),
        ("elf", 4, "left", (3, 1), 39, True, "гирлянда"),
        ("grinch", 0, "collect", (6, 2), 0, True, "запасе 2"),
        ("grinch", 1, "build_down", (8, 5), 0, True, "сугроб"),
        ("grinch", 2, "shoot_down_right", (8, 4), 0, True, "Попадание"),
        ("grinch", 3, "shoot_right", (7, 2), 0, True, "Щит"),
        ("grinch", 4, "build_left", (4, 1), 0, False, "строить нельзя"),
    ],
)
def test_forest_actions(checks, role, case, command, target, points, available, note):
    prepared = checks.prepare_turn(role, case)
    json.dumps(prepared[2])
    source = f"def make_move(*args): return {command!r}"
    turn = checks.check_turn(source, role, case, prepared)
    move = as_tutor_check(turn).move
    assert (move.command, move.target, move.points) == (command, target, points)
    assert move.available == available and note in move.note
    if not available:
        assert move.end == turn["start"] and turn["before"] == turn["after"]


@pytest.mark.parametrize("slot,role", [(1, "deer"), (2, "elf"), (3, "grinch")])
def test_fresh_starters_and_all_role_commands(checks, slot, role):
    source = (ROOT / "templates" / f"p{slot}.py").read_text()
    titles = set()
    for case in range(checks.CASE_COUNT):
        turn = checks.check_turn(source, role, case)
        assert as_tutor_check(turn).move.available
        titles.add(turn["title"])
        for command in turn["state"]["actions"]:
            test = checks.check_turn(f"def make_move(*a): return {command!r}", role, case)
            assert as_tutor_check(test).move.command == command
    assert len(titles) == 5


def test_forest_turn_accepts_dataclasses(checks):
    source = """from dataclasses import dataclass
from typing import List, Literal

@dataclass
class Cell:
    x: int
    y: int

def make_move(x: int, y: int, field: List[List[str]], state: dict) -> Literal["right", "stay"]:
    dest = Cell(x + 1, y)
    return "right" if field[dest.x][dest.y] == "*" else "stay"
"""
    move = as_tutor_check(checks.check_turn(source, "deer", 0)).move
    assert move.command == "right" and move.points == 1


@pytest.mark.parametrize("source", [
    "import sys", "from dataclasses import sys", "import dataclasses.sys",
    "from typing import sys", "from typing import get_type_hints",
])
def test_forest_import_restrictions(checks, source):
    error = checks.check_turn(source, "deer", 0)["error"]
    assert error["line"] == 1 and "ImportError" in error["message"]


def test_forest_edge_error_and_real_state(checks):
    source = """memory = []
def make_move(x, y, field, state):
    print(len(memory), state["players"][x, y]["role"])
    memory.append(x)
    field[x][y] = "!"
    return "right" if field[x+1][y] == "*" else "stay"
"""
    for case in range(checks.CASE_COUNT):
        turn = checks.check_turn(source, "elf", case)
        assert turn["logs"] == ["0 elf"]
        check = as_tutor_check(turn)
        if case == 3:
            assert check.error.line == 6 and "IndexError" in check.error.message
            assert "after" not in turn
        else:
            assert check.move.available
    assert not checks.check_turn('def make_move(*args): return "collect"', "deer", 0)["available"]


@pytest.mark.parametrize("source,kind,line", [
    ("def make_move(x)\n  pass", "compile", 1),
    ("", "runtime", None),
    ("def make_move(*args): pass", "command", None),
    ("1 / 0", "runtime", 1),
])
def test_forest_errors(checks, source, kind, line):
    turn = checks.check_turn(source, "elf", 0)
    error = as_tutor_check(turn).error
    assert (error.kind, error.line) == (kind, line)
    assert "command" not in turn and "after" not in turn
