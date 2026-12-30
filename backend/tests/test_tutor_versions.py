import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from arena_tutor.history import TutorHistory, TutorTurn, prompt_history
from arena_tutor.versions import compare_marks, draft_version


def version(code="size = 1", **changes):
    scope = {
        "source": "draft",
        "secret": "k" * 32,
        "subject": "student",
        "game_id": "game",
        "lobby_id": "lobby",
        "slot": "p1",
        "character": "elf",
    }
    return draft_version(code, **(scope | changes))


def mark(code="size = 1", **changes):
    value = version(code, **changes)
    return value.record() if value else None


@pytest.mark.parametrize(
    ("before", "after", "relation"),
    [
        ("size = 1\r\n", "size = 1\n", "same"),
        ("", "", "same"),
        ("", "size = 1", "changed"),
        ("def home():", "def home():", "same"),
        ("def home():", "# def home():", "changed"),
        ("def home():\n    pass", "# def home():\n#     pass", "changed"),
        ("size = 1", "# пояснение\nsize=1  # клетка", "same_tree"),
        ("s = '#'", "s = '##'", "changed"),
        ("if x:\n    go()\nstop()", "if x:\n    go()\n    stop()", "changed"),
        ("go(x, y)", "go(y, x)", "changed"),
        ("# без кода", "", "same_tree"),
    ],
)
def test_compare_editor_text_and_python_structure(before, after, relation):
    assert compare_marks(mark(before), mark(after, source="local_check")) == relation


@pytest.mark.parametrize(
    "change",
    [
        {"subject": "another"},
        {"game_id": "other"},
        {"lobby_id": "next"},
        {"lobby_id": None},
        {"character": "deer"},
        {"character": None},
        {"slot": "p2"},
        {"secret": "z" * 32},
    ],
)
def test_comparison_does_not_cross_editors_or_key_rotation(change):
    other = mark(**change)
    assert not set(other.values()).intersection(mark().values())
    assert compare_marks(mark(), other) is None
    assert compare_marks(mark("size = 2"), other) is None


def test_missing_draft_is_not_an_empty_file_or_a_replay():
    assert mark(None) is None
    assert mark(secret="") is None
    for source in (None, "question", "reference", "snapshot"):
        assert mark(source=source) is None
    assert compare_marks(None, mark()) is None
    assert compare_marks(mark(), None) is None
    assert compare_marks({}, {}) is None
    assert compare_marks({"scope": "x"}, {"scope": "x"}) is None
    assert (
        compare_marks(mark(lobby_id=None, character=None), mark(lobby_id=None, character=None))
        == "same"
    )


@pytest.mark.parametrize("persistent", [False, True])
def test_comparisons_are_ephemeral_and_legacy_turns_stay_unknown(persistent):
    sessions = None
    if persistent:
        engine = create_engine("sqlite://")
        TutorTurn.__table__.create(engine)
        sessions = sessionmaker(engine)
    store = TutorHistory(sessions)
    scope = {"subject": "student", "game_id": "game", "lobby_id": "lobby"}
    for i, previous in enumerate([None, mark(), mark("size = 2"), mark("# note\nsize=1")]):
        store.add(**scope, data={"request_id": str(i)}, draft_mark=previous)
    if persistent:
        store = TutorHistory(sessions)
    compared = store.recent(**scope, compare_to=version())
    assert [row.get("draft_relation") for row in compared] == [None, "same", "changed", "same_tree"]
    assert [
        row.get("draft_relation") for row in store.recent(**scope, compare_to=version("size = 2"))
    ] == [None, "changed", "same", "changed"]
    assert store.recent(**scope) == [{"request_id": str(i)} for i in range(4)]
    assert "size" not in json.dumps(mark())
    assert not any(token in json.dumps(compared) for token in mark().values())


def test_previous_check_keeps_only_structured_facts_and_proves_an_unchanged_prefix():
    code = "def step(x): return x\nstep(1, 2)\nstep(1, 3)"
    fact = {"line": 2, "reason": "arity", "given": 2}
    old = version(code).record({**fact, "issue": "step should take one argument", "logs": ["data"]})
    assert "step" not in json.dumps(old) and "logs" not in old["finding"]
    assert version(code).compare(old) == {"draft_relation": "same", "prior_inspection": fact}
    assert version(code, slot="p2").compare(old) == {}
    later = version(code.replace("1, 3", "1")).compare(old)
    assert later["prior_inspection"] == fact | {"unchanged_through": 2}
    for now in [code.replace("1, 2", "1"), code.replace("step(x)", "step(x, y)"), "pass"]:
        assert version(now).compare(old) == {"draft_relation": "changed", "prior_inspection": fact}
    assert (
        version(code.replace("\n", "\r\n") + "\n# note").compare(old)["draft_relation"]
        == "same_tree"
    )
    assert old["finding"] == fact


@pytest.mark.parametrize(
    "boundary",
    [
        {"kind": "reset"},
        {"kind": "off_topic"},
        {"input_source": "snapshot"},
        {"slot": "p2"},
        {"character": "deer"},
    ],
)
def test_only_continuous_local_editor_turns_have_a_comparison(boundary):
    def row(i, **values):
        return {
            "request_id": str(i),
            "question": "а сейчас?",
            "answer": "Проверь вызов.",
            "kind": "hint",
            "input_source": "draft",
            "draft_relation": "same",
            "slot": "p1",
            "character": "elf",
            "prior_inspection": {"line": 1, "reason": "syntax"},
        } | values

    history = [row(0), row(1, **boundary), row(2, input_source="local_check"), row(3)]
    result = prompt_history(history, history[:-1], editor=("p1", "elf"))
    assert [index for index, item in enumerate(result) if "draft_relation" in item] == [
        len(result) - 2
    ]
    assert [index for index, item in enumerate(result) if "prior_inspection" in item] == [
        len(result) - 2
    ]
    assert not any("draft_relation" in item for item in prompt_history(history, history))
