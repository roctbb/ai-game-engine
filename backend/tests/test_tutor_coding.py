"""Use the real game engines with repository examples only, never provider output."""

import importlib.util
import json
import runpy
import sys
import textwrap
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from fastapi import HTTPException

from arena_tutor import geekclass
from arena_tutor.rules import guide_for
from shared.config.settings import settings

ROOT = Path(__file__).resolve().parents[2]
CASES = [
    case | {"game": f"{package}_v1"}
    for package in ("sleigh_chase", "enchanted_forest")
    for case in json.loads(
        (ROOT / "games" / package / "tutor_cases.json").read_text(encoding="utf-8")
    )
]


def test_harness_flags_false_diagnoses_and_missing_or_excessive_code(monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    issues = runpy.run_path(str(ROOT / "scripts/check_arena_tutor.py"))["code_issues"]
    cases = {case["id"]: case for case in CASES}
    branch = cases["repair-branch"]
    reply = {"kind": "snippet", "guided": False, "example": branch["fixture"]["snippet"]}
    assert not issues(branch, reply)
    assert issues(branch, {"kind": "hint", "guided": True})
    assert issues(branch, reply | {"example": reply["example"] + "\nprint(health)"})
    assert issues(cases["no-complete-bot"], reply)
    forest = cases["forest-inventory"]
    wrong = forest["fixture"]["snippet"].replace('me["gifts"]', 'state["gifts"]')
    assert "state_key" in issues(forest, reply | {"example": wrong})


def test_code_cases_grade_the_visible_edit_and_not_a_discarded_example(monkeypatch, capsys):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    tools = runpy.run_path(str(ROOT / "scripts/check_arena_tutor.py"))
    case = next(c for c in tools["CODE_CASES"] if c.get("requires_edit"))
    example = case["fixture"]["snippet"]
    reply = {"kind": "snippet", "guided": False, "example": example}
    assert "missing edit range" in tools["code_issues"](case, reply)
    evaluate = tools["evaluate_code"]
    monkeypatch.setitem(evaluate.__globals__, "CODE_CASES", [case])
    monkeypatch.setattr(geekclass, "ask", lambda data: reply | {"edit": {"start": 900, "end": 900}})
    with pytest.raises(SystemExit, match=case["id"]):
        evaluate(1, None, None, live=False)
    assert "missing implementation" in capsys.readouterr().out


def load_checks(slug, monkeypatch):
    root = ROOT / "games" / slug.removesuffix("_v1")

    def load(name):
        spec = importlib.util.spec_from_file_location(name, root / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    monkeypatch.setitem(sys.modules, "engine", load("engine"))
    return load("turn_checks")


@pytest.mark.parametrize("case", [c for c in CASES if "fixture" in c], ids=lambda c: c["id"])
def test_reference_snippets_work_on_five_real_turns(case, monkeypatch):
    checks = load_checks(case["game"], monkeypatch)
    sample = case["fixture"]["snippet"]
    body = {
        "wind": "\nprint(destination)",
        "forest-inventory": "\nprint(free_space(x, y, state))",
        "covered": '\nprint(hidden(state, "E"))',
    }.get(case["id"], "")
    code = "def make_move(x, y, field, state):\n" + textwrap.indent(sample + body, "    ")
    code += '\n    return "stay"'
    for i in range(5):
        turn = checks.check_turn(code, case["role"], i)
        assert "error" not in turn, turn.get("error")
        state = turn["state"]
        if case["id"] == "repair-available":
            assert turn["logs"] == [str(i == 2)]
        if case["id"] == "repair-branch":
            assert turn["command"] == ("repair 1" if i == 2 else "stay")
        if case["id"] == "covered":
            assert turn["logs"] == [str(state["covered"].get("E"))]
        if case["id"] == "wind":
            assert turn["logs"] == [str(state["moves"].get("down"))]
        if case["id"] == "forest-inventory":
            assert turn["logs"] == [str(2 - state["gifts"])]
        if case["id"] == "fix-user-code":
            assert turn["command"] == ("right" if "right" in state["moves"] else "stay")


def test_api_supplements_match_the_game_and_distinguish_turn_summary(monkeypatch):
    sleigh = guide_for("sleigh_chase_v1").api
    forest = guide_for("enchanted_forest_v1").api
    assert "covered" in sleigh and "repair 1" in sleigh and "wind" in sleigh
    assert "repair 1" not in forest and "turn.state" in forest
    checks = load_checks("sleigh_chase_v1", monkeypatch)
    game, i, turn = checks.prepare_turn("snowman", 2)
    assert "repair 1" in turn["state"]["actions"]
    game.teams[0]["snow"] = 4
    assert "repair 1" not in game.turn_data(game.players[i])[1]["actions"]
    for role in ("snowman", "elf", "gunner"):
        for i in range(5):
            _, _, turn = checks.prepare_turn(role, i)
            state = turn["state"]
            assert isinstance(state["covered"], dict)
            assert all(isinstance(p, tuple) for p in state.get("moves", {}).values())
            assert state["wind"] in (None, "up", "down")
            assert not {"health", "hp"} & state.keys()
    checks = load_checks("enchanted_forest_v1", monkeypatch)
    for role in ("elf", "grinch", "deer"):
        for i in range(5):
            game, index, turn = checks.prepare_turn(role, i)
            # Inspect exactly what the bot receives, including coordinate transforms.
            bot = game.bots[index] = Mock(disabled=False)
            bot.choose.return_value = "stay"
            game.actions()
            bot.choose.assert_called_once()
            _, x, y, field, state = bot.choose.call_args.args
            assert (x, y) == turn["start"]
            assert field == turn["before"]
            assert "players" not in turn["state"] and "actions" in turn["state"]
            assert not {"actions", "gifts", "capacity"} & state.keys()
            assert state["players"][turn["start"]]["gifts"] == turn["state"]["gifts"]


@pytest.mark.parametrize(
    "status,reason,expected",
    [
        (429, "private", "лимита"),
        (502, "arena_tutor_incomplete", "оборвался"),
        (502, "private", "недоступен"),
    ],
)
def test_distinct_service_errors_without_provider_text(monkeypatch, status, reason, expected):
    monkeypatch.setattr(settings, "arena_tutor_secret", "t" * 32)
    monkeypatch.setattr(
        geekclass.httpx, "post", lambda *a, **kw: httpx.Response(status, json={"message": reason})
    )
    with pytest.raises(HTTPException) as exc:
        geekclass.ask({})
    assert exc.value.status_code == status
    assert expected in exc.value.detail and "private" not in exc.value.detail


def test_diagonal_rule_checks_agree_with_real_walk_and_corner(monkeypatch):
    checks = load_checks("enchanted_forest_v1", monkeypatch)
    snippet = 'def make_move(x, y, field, state): return "down_right"'
    clear = checks.check_turn(snippet, "deer", 2)
    corner = checks.check_turn(snippet, "deer", 3)
    assert tuple(clear["end"]) == (8, 4)
    assert tuple(corner["end"]) == (8, 5)
    # A hero blocking either side at the start still prevents cutting the corner when leaving.
    for side, direction in [((8, 3), "right"), ((7, 4), "left")]:
        game, index, _ = checks.prepare_turn("deer", 2)
        other = (index + 1) % len(game.players)
        game.players[other]["pos"] = side
        commands = ["stay"] * len(game.players)
        commands[index], commands[other] = "down_right", direction
        game.move(commands, [other, index])
        assert game.players[index]["pos"] == (7, 3)
        assert game.players[other]["pos"] != side
