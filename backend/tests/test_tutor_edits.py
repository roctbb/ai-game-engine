"""Contract tests for the exact text that the UI can rerun in a local worker."""

from copy import deepcopy

import pytest

from arena_tutor.edits import inspect_draft, inspect_edit
from arena_tutor.harness import check_reply, prepare_request
from arena_tutor.profile import Profile
from arena_tutor.rules import Guide

GUIDE = Guide(
    "Напиши turn(x, y, board, state).",
    {},
    Profile.model_validate(
        {
            "grid": {"name": "board", "shape": [4, 3]},
            "state_keys": ["north"],
            "globals": ["distance"],
        }
    ),
    ("turn",),
)
SOURCE = """def find(board, state, mark):
    return board[0][0] == mark

def turn(x, y, board, state):
    ready = find(board, state, 'A')
    return x if ready else y
"""
DATA = {"code": SOURCE, "mode": "learn", "intent": "chat", "question": "Где ошибка?"}
EDIT = {"start": 5, "end": 5}


@pytest.mark.parametrize(
    ("example", "reason"),
    [
        ("    ready = find(state, board, 'A')", "arguments"),
        ("    ready = find(board, state)", "arity"),
        ("    ready = find(board, state, mark)", "undefined"),
        ("    ready = x + 1\n    x = missing", "undefined"),
        (
            "    ready = True\n    for x in range(4):\n        ready = ready and board[x][0] != '.'",
            "shadow",
        ),
        ("    ready = board[1][3]", "bounds"),
        ('    ready = state["east"]', "state_key"),
        ("    flag = 1", "undefined"),  # The line below the edit still reads 'ready'.
        ("    ready = find(board, state, 'B')", None),
        ("    ready = distance(x, y) < 3", None),
        ("    ready = all(board[x][y] for x in range(4))", None),
        ("    ready = (lambda n: n > y)(x)", None),
        ("    from math import pi as p\n    ready = p > x", None),
        ("    def visible(i):\n        return board[i][y]\n    ready = visible(x)", None),
        ("    ready = True\n    else:", "syntax"),
        ("    ready = True\nreturn 1", "syntax"),
    ],
)
def test_edit_in_actual_scope_and_against_original_code(example, reason):
    issue = inspect_edit(GUIDE, DATA, example, EDIT)
    assert (issue.reason if issue else None) == reason
    reply = {
        "kind": "snippet",
        "answer": "Проверь эту строку.",
        "example": example,
        "edit": EDIT,
        "line": 5,
        "tokens": 201,
    }
    original = deepcopy(reply)
    checked = check_reply(GUIDE, DATA, reply)
    assert original == reply
    if reason:
        assert checked["edit"] is checked["example"] is None
        assert checked["kind"] == "hint" and checked["tokens"] == 201
    else:
        assert checked == original


@pytest.mark.parametrize(
    "edit",
    [
        {"start": 0, "end": 1},
        {"start": True, "end": 1},
        {"start": 20, "end": 20},
        {"start": 6, "end": 4},
        {"start": 1, "end": 8},
        {"start": 1, "end": "2"},
        {"start": 1},
        {},
    ],
)
def test_invalid_ranges(edit):
    assert inspect_edit(GUIDE, DATA, "pass", edit).reason == "range"


def test_replacement_never_deletes_the_interface_or_runs_python(tmp_path):
    marker = tmp_path / "ran"
    example = f'open({str(marker)!r}, "w")'
    assert not inspect_edit(GUIDE, DATA, example, {"start": 1, "end": 0})
    assert not marker.exists()
    assert inspect_edit(GUIDE, DATA, "pass", {"start": 4, "end": 6}).reason == "entrypoint"
    assert inspect_edit(GUIDE, DATA | {"mode": "debug"}, "pass", EDIT).reason == "range"
    assert (
        inspect_edit(GUIDE, DATA | {"turn": {"action": "explain"}}, "pass", EDIT).reason == "range"
    )


def test_preexisting_issue_is_preserved_and_can_shift_down():
    source = SOURCE + "\ndef unfinished():\n    return unknown\n"
    assert inspect_draft(source, GUIDE, None).reason == "undefined"
    assert not inspect_edit(GUIDE, DATA | {"code": source}, "    a = 1\n    ready = a", EDIT)
    assert not inspect_edit(
        GUIDE, DATA | {"code": SOURCE.replace("ready = ", "ready == = ")}, "    ready = True", EDIT
    )


def test_other_scope_cannot_disable_a_grid_check_or_supply_a_local():
    source = SOURCE + "\ndef helper():\n    board = []\n    goal = 2\n"
    for value, reason in [("goal", "undefined"), ("board[4][0]", "bounds")]:
        data = DATA | {"code": source}
        assert inspect_edit(GUIDE, data, "    ready = " + value, EDIT).reason == reason
        data["turn"] = {"source": "draft"}
        data["code"] = source.replace("find(board, state, 'A')", value)
        assert prepare_request(GUIDE, data)["turn"]["inspection"]["line"] == 5


def test_new_game_does_not_need_a_grid_or_a_builtin_function_registry():
    guide = Guide("", {}, Profile(globals=("quote_price",)), ("bid",))
    code = "def bid(items):\r\n    return 0"
    assert not inspect_edit(
        guide, DATA | {"code": code}, "    return quote_price(items)", {"start": 2, "end": 2}
    )
    assert inspect_draft("def f():\n    n = n + 1", guide, None).reason == "unbound"
