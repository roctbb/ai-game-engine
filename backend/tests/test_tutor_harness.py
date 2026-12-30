"""Public data from a new package should work without an engine or PHP registry."""

import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.dependencies import get_games_root
from arena_tutor import rules
from arena_tutor.harness import check_reply, prepare_request
from arena_tutor.inspection import inspect_python
from arena_tutor.profile import Profile, load_profile
from arena_tutor.router import _validate_check
from arena_tutor.turn_check import CheckResult, check_model
from shared.kernel import InvariantViolationError

PROFILE = {
    "grid": {"name": "board", "shape": [2, 3]},
    "state_keys": ["routes", "speed"],
    "role_keys": {"pilot": ["radar"], "guard": ["signal"]},
    "map_keys": {"routes": ["A", "B"]},
    "imports": ["math"],
    "topics": [
        {
            "words": ["маяк*"],
            "also": ["свет*"],
            "chapters": ["Сигнал"],
            "checks": ["При выключенном маяке света нет."],
        }
    ],
    "local_check": {
        "symbols": ".!",
        "points": [-1, 2],
        "role_field": "job",
        "steps_field": "paths",
        "state": {
            "job": {"kind": "enum", "values": ["pilot", "guard"]},
            "paths": {"kind": "steps", "bounds": [0, 3]},
        },
    },
}


@pytest.fixture
def package(tmp_path, monkeypatch):
    manifest = SimpleNamespace(
        title="Маяк",
        player_instruction="Напишите bid(n) и choose_cell(i, j).",
        team_play=None,
    )
    monkeypatch.setattr(rules, "find_game_manifest_path", lambda **kw: tmp_path / "manifest.yaml")
    monkeypatch.setattr(rules, "load_game_manifest", lambda _: manifest)
    (tmp_path / "player_guide_ru.md").write_text(
        "## Гавань\nКорабли прибывают утром.\n## Сигнал\nИмпульс на востоке.\n## Курс\nКурс корабля."
    )
    return tmp_path


def test_new_package_without_supplement_and_with_broken_supplement(package):
    base = rules.guide_for("harbor")
    assert set(base.entrypoints) == {"bid", "choose_cell"}
    assert base.profile == Profile()
    with pytest.raises(InvariantViolationError):
        check_model(base.profile)
    (package / "tutor.json").write_text('{"unknown":"ignored"}')
    assert rules.guide_for("harbor") == base
    (package / "tutor_api_ru.md").write_bytes(b"\xff")
    assert rules.guide_for("harbor") == base
    (package / "tutor.json").write_text(json.dumps(PROFILE))
    (package / "tutor_api_ru.md").write_text("Доступные направления.")
    assert rules.guide_for("harbor").api.endswith("Доступные направления.")


def test_game_can_describe_a_new_rectangular_check_and_compare_runs(package):
    (package / "tutor.json").write_text(json.dumps(PROFILE))
    guide = rules.guide_for("harbor")
    check = CheckResult(
        title="Свет маяка",
        prompt="Видна ли гавань?",
        before=["...", "..!"],
        start=[0, 2],
        state={"job": "pilot", "paths": {"east": [1, 2]}},
        move={
            "command": "east",
            "target": [1, 2],
            "end": [0, 0],
            "available": True,
            "points": 0,
            "note": "",
            "after": ["...", "..!"],
        },
    )
    turn = {"source": "local_check", **_validate_check(check, guide.profile)}
    data = {
        "mode": "learn",
        "intent": "chat",
        "turn": turn,
        "question": (
            "Кратко прокомментируй проверки моего черновика.\nСвет маяка, ход 1.\n"
            "Гавань — east\nКурс — пройдено, ходов 2 (раньше не пройдено, ходов 4)\n"
            "Ветер — ошибка, ходов 0 (раньше пройдено, ходов 3)"
        ),
    }
    result = prepare_request(guide, data)
    assert result["turn"]["review"] == {
        "passed": 1,
        "total": 2,
        "now_pass": ["Курс"],
        "now_fail": ["Ветер"],
    }
    assert result["turn"]["step"] == (1, 2)
    assert result["turn"]["move"]["end"] == (0, 0)
    assert next(iter(result["chapters"])) == "Сигнал"
    assert result["turn"]["rule_checks"] == PROFILE["topics"][0]["checks"]
    assert "review" not in data["turn"]
    old = (
        data["question"].split("Курс —")[0]
        + "Курс — пройдено за 2 ход.\nВетер — цель не достигнута за 3 ход."
    )
    assert prepare_request(guide, data | {"question": old})["turn"]["review"] == {
        "passed": 1,
        "total": 2,
    }
    assert "review" not in prepare_request(guide, data | {"question": "Где маяк?"})["turn"]
    facts = [
        {"title": "Свет", "passed": True, "previous": False},
        {"title": "Мост", "passed": False, "previous": True},
        {"title": "Палуба", "passed": True},
    ]
    checked = CheckResult.model_validate(
        check.model_dump(exclude_unset=True) | {"scenarios": facts}
    )
    checked_turn = {"source": "local_check", **_validate_check(checked, guide.profile)}
    for prompt in (data["question"], "Какой результат?"):
        reviewed = prepare_request(guide, data | {"turn": checked_turn, "question": prompt})
        assert reviewed["turn"]["review"] == {
            "passed": 2,
            "total": 3,
            "now_pass": ["Свет"],
            "now_fail": ["Мост"],
        }
        assert "scenarios" not in reviewed["turn"]
    assert checked_turn["scenarios"] == facts
    question = "Какие корабли прибывают утром?"
    background = checked_turn | {"action": "context", "turn_number": 3, "logs": ["private"]}
    draft = prepare_request(guide, data | {"turn": {"source": "draft"}, "question": question})
    chat = prepare_request(guide, data | {"turn": background, "question": question})
    assert chat["chapters"] == draft["chapters"]
    assert chat["turn"]["source"] == "draft"
    assert "review" not in chat["turn"]
    last = chat["turn"]["last_check"]
    assert last["turn_number"] == 3 and last["step"] == (1, 2)
    assert last["move"]["command"] == "east" and last["move"]["end"] == (0, 0)
    assert last["scenarios"]["failed"] == ["Мост"]
    assert not {"before", "state", "logs", "action"} & last.keys()
    assert "after" not in last["move"]
    assert "after" in checked_turn["move"]
    empty = turn | {"scenarios": []}
    assert "review" not in prepare_request(guide, data | {"turn": empty})["turn"]
    for invalid in (
        [facts[0] | {"logs": ["private"]}],
        [facts[0] | {"passed": "no"}],
        [facts[0] | {"title": "two\nlines"}],
        [facts[0]] * 65,
    ):
        with pytest.raises(ValidationError):
            CheckResult.model_validate(check.model_dump() | {"scenarios": invalid})
    for change in (
        {"before": ["..", ".."]},
        {"start": (2, 0)},
        {"state": check.state | {"secret": 1}},
        {"state": check.state | {"paths": {"east": [1, 3]}}},
    ):
        with pytest.raises(InvariantViolationError):
            _validate_check(check.model_copy(update=change), guide.profile)


@pytest.mark.parametrize(
    "spec",
    [
        {"steps_field": "job"},
        {"role_field": "paths"},
        {"state": {"_attr": {"kind": "text"}}, "steps_field": None, "role_field": None},
        {"state": {"job": {"kind": "enum"}, "paths": {"kind": "steps"}}},
        {"state": {"job": {"kind": "text"}, "paths": {"kind": "steps", "bounds": [-1, 4]}}},
    ],
)
def test_bad_profiles_fall_back_to_public_rules(package, spec):
    profile = PROFILE | {"local_check": PROFILE["local_check"] | spec}
    (package / "tutor.json").write_text(json.dumps(profile))
    assert rules.guide_for("harbor").profile == Profile()


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        ("", "empty"),
        ("pass\n" * 21, "length"),
        ("a" * 1601, "length"),
        ("elif ready:", None),
        ("    else:\n        return 2", None),
        ("if :", "syntax"),
        ("# ответ", "empty"),
        ("def bid(n): return 4", "entrypoint"),
        ("async def choose_cell(i, j): pass", "entrypoint"),
        ("from math import ceil", None),
        ("from unknown import run", "module"),
        ("return board[1][2]", None),
        ("return board[-2][0]", None),
        ("return board[2][1]", "bounds"),
        ("return board[i][-4]", "bounds"),
        ('return state["signal"]', "state_key"),
        ('return state["radar"]', None),
        ('return state["routes"].get("C")', "map_key"),
        ('return state["routes"][dest]', None),
        ('state = {"new": 1}\nreturn state["new"]', None),
    ],
)
def test_python_inspection_and_approved_answer_filter(package, code, reason):
    (package / "tutor.json").write_text(json.dumps(PROFILE))
    guide = rules.guide_for("harbor")
    issue = inspect_python(code, guide, "pilot", snippet=True)
    assert (issue.reason if issue else None) == reason
    reply = {"kind": "snippet", "answer": "Следующий шаг", "example": code, "tokens": 135}
    shown = check_reply(guide, {"character": "pilot"}, reply)
    assert shown["tokens"] == 135
    if reason:
        assert shown["kind"] == "hint" and shown["example"] is None and shown["guided"]
    else:
        assert shown == reply


def test_game_can_define_its_own_exact_command_vocabulary(package):
    vocabulary = ["Путь A2", "STOP"]
    profile = PROFILE | {"local_check": PROFILE["local_check"] | {"commands": vocabulary}}
    (package / "tutor.json").write_text(json.dumps(profile))
    spec = load_profile(package)
    check = CheckResult(
        title="Путь",
        prompt="Как доехать?",
        before=["...", "..!"],
        start=[0, 0],
        state={"job": "pilot", "paths": {"Путь A2": [1, 2]}},
        move={
            "command": "Путь A2",
            "target": [1, 2],
            "end": [1, 2],
            "available": True,
            "points": 1,
            "note": "",
            "after": ["...", "..!"],
        },
    )
    assert _validate_check(check, spec)["move"]["command"] == vocabulary[0]
    with pytest.raises(InvariantViolationError):
        _validate_check(check, Profile.model_validate(PROFILE))
    for changed in (
        {"move": check.move.model_copy(update={"command": "right"})},
        {"state": check.state | {"paths": {"right": [1, 2]}}},
    ):
        with pytest.raises(InvariantViolationError):
            _validate_check(check.model_copy(update=changed), spec)


def test_package_can_set_its_own_input_name_and_empty_symbol(package):
    profile = PROFILE | {"grid": PROFILE["grid"] | {"empty": "_"}, "state_name": "radar"}
    (package / "tutor.json").write_text(json.dumps(profile))
    guide = rules.guide_for("harbor")
    assert not inspect_python('return state["custom"]', guide, "pilot", snippet=True)
    assert not inspect_python('return radar["speed"]', guide, "pilot", snippet=True)
    issue = inspect_python('return radar["signal"]', guide, "pilot", snippet=True)
    assert issue.reason == "state_key" and "radar" in issue.message
    issue = inspect_python('return radar["routes"]["blocked"]', guide, "pilot", snippet=True)
    assert issue.reason == "map_key"
    payload = prepare_request(guide, {"mode": "learn", "question": "Где маяк?"})
    assert payload["controls"]["empty_cell"] == "_"


def test_static_inspection_never_executes_code(package):
    marker = package / "executed"
    code = f'open({str(marker)!r}, "w").close()\nif :'
    guide = rules.guide_for("harbor")
    data = {
        "question": "Почему ошибка?",
        "mode": "learn",
        "code": code,
        "turn": {"error": {"line": 2}},
    }
    assert prepare_request(guide, data)["turn"]["inspection"]["line"] == 2
    for change in ({"mode": "reference"}, {"turn": {"error": {"line": 1}}}):
        assert "inspection" not in prepare_request(guide, data | change)["turn"]
    assert not marker.exists()


def test_browser_can_use_a_game_scenario_without_bot_class_or_shared_actions(monkeypatch):
    def play(source, role, case, layout):
        assert (source, role, case, layout) == ("unused", "pilot", 0, None)
        yield "running", {"title": "Свет"}
        yield "result", {"command": "dock"}

    monkeypatch.setitem(sys.modules, "scenarios", SimpleNamespace(play_scenario=play))
    monkeypatch.setitem(sys.modules, "engine", None)
    runner = Path(__file__).resolve().parents[2] / "frontend/src/lib/turnChecks/scenario_runner.py"
    play_scenario = runpy.run_path(str(runner))["play_scenario"]
    assert list(play_scenario("unused", "pilot", 0)) == [
        ("running", {"title": "Свет"}),
        ("result", {"command": "dock"}),
    ]


def test_catalogue_tutor_profiles_link_to_real_chapters():
    from game_catalog.infrastructure.manifest_loader import load_game_manifest

    for path in get_games_root().glob("*/tutor.json"):
        guide = rules.guide_for(load_game_manifest(path.with_name("manifest.yaml")).id)
        assert guide.profile == load_profile(path.parent)
        if guide.profile.local_check:
            assert check_model(guide.profile)
        for topic in guide.profile.topics:
            assert set(topic.chapters) <= guide.chapters.keys(), (path, topic)


@pytest.mark.parametrize("slug", ["enchanted_forest_v1", "sleigh_chase_v1"])
def test_tutor_accepts_random_in_winter_bots(slug):
    guide = rules.guide_for(slug)
    code = 'import random\nfrom random import choice\nprint(random.randint(1, 3), choice([1, 2]))'
    assert inspect_python(code, guide, "elf", snippet=True) is None
    assert "random.seed()" in guide.chapters["Ограничения Python"]


def test_replay_can_extend_observations_but_cannot_select_another_actor(package):
    from arena_tutor.replay import project_turn

    config = {
        "view": "slot",
        "player_fields": ["fuel"],
        "frame_fields": ["tide", "raw"],
        "side_flags": {"owns_flag": "owner"},
        "kind_fields": ["signal"],
        "team_fields": ["points"],
        "snapshot_fields": ["compass", "beacons"],
    }
    path = package / "tutor.json"
    path.write_text(json.dumps({"replay": config}))
    profile = load_profile(package)
    hero = {
        "team_id": "alpha",
        "slot": "p2",
        "side": 0,
        "pos": [1, 0],
        "fuel": 3,
        "source_code": "not visible",
    }
    frame = {
        "players": [hero | {"team_id": "beta", "fuel": 8}, hero | {"slot": "p1", "fuel": 9}, hero],
        "teams": [{"points": 23}, {"points": 87}],
        "tide": "low",
        "raw": {"hidden": 10},
        "signal": {"kind": "ready", "extra": "private"},
        "owner": 0,
    }
    ev = {
        "type": "debug_snapshot",
        "team_id": "alpha",
        "slot_key": "p2",
        "tick": 2,
        "compass": "N",
        "beacons": [{"private": 3}],
        "source_code": "hidden",
    }
    replay = SimpleNamespace(
        frames=[{"tick": 2, "frame": frame}],
        events=[
            ev,
            ev | {"slot_key": "p1", "compass": "other"},
            ev | {"team_id": "beta", "compass": "enemy"},
        ],
    )
    view = project_turn(
        replay, "harbor", SimpleNamespace(team_id="alpha"), "p2", 2, profile=profile
    )
    assert view["selected_frame"] == {
        "fuel": 3,
        "pos": [1, 0],
        "points": 23,
        "tide": "low",
        "owns_flag": True,
        "signal": "ready",
    }
    assert view["before_move"] == {"compass": "N"}
    for field in ("players", "team_id", "source_code", "private", "debug_snapshot", "player.name"):
        path.write_text(json.dumps({"replay": config | {"player_fields": [field]}}))
        with pytest.raises(ValueError):
            load_profile(package)


def test_alias_and_team_property_projections_stay_in_scope():
    from arena_tutor.replay import observation

    alias = rules.guide_for("gem_race_v1").profile
    frame = {
        "positions": {"red": {"x": 1, "y": 3, "extra": "secret"}, "blue": {"x": 4, "y": 2}},
        "invalid_moves": {"red": 3, "blue": 1},
    }
    assert observation(alias, frame, "a", "player", None, False) == {}
    assert observation(alias, frame, "a", "player", "red", False) == {
        "position": {"x": 1, "y": 3},
        "invalid_moves": 3,
    }
    profile = rules.guide_for("tanks_ctf_v1").profile
    frame = {
        "players": [
            {"x": 9, "properties": {"team": "b", "life": 1}},
            {"x": 3, "properties": {"team": "a", "life": 7, "other": 5}},
        ]
    }
    assert observation(profile, frame, "a", "driver", None, False) == {"x": 3, "life": 7}


def test_server_built_controls_come_from_package_and_omit_private_text(package):
    (package / "tutor.json").write_text(json.dumps(PROFILE | {"faq": ["Где порт?"]}))
    guide = rules.guide_for("harbor")
    data = prepare_request(guide, {"mode": "learn", "question": "где порт?", "intent": "chat"})
    assert data["controls"] == {
        "entrypoints": ["bid", "choose_cell"],
        "public_faq": True,
        "steps_field": "paths",
    }
    personal = prepare_request(
        guide, {"mode": "learn", "question": "Где порт? А мой код?", "intent": "chat"}
    )
    assert not personal["controls"]["public_faq"]


@pytest.mark.parametrize(
    ("slug", "question", "expected"),
    [
        (
            "enchanted_forest_v1",
            "Как узнать, можно ли пойти в соседнюю клетку?",
            {"Карта", "Олень"},
        ),
        ("enchanted_forest_v1", "Можно ли на b строить сугробы?", {"Карта", "Гринч"}),
        ("enchanted_forest_v1", "Можно срезать угол, когда сбоку препятствие?", {"Олень", "Карта"}),
        ("enchanted_forest_v1", "На сколько клеток Гринч стреляет по диагонали?", {"Гринч"}),
        (
            "sleigh_chase_v1",
            "Как понять, закрывает ли ель путь снежка?",
            {"Поле и движение", "Гринч"},
        ),
    ],
)
def test_local_evidence_preserves_rules_needed_for_exceptions(slug, question, expected):
    guide = rules.guide_for(slug)
    req = prepare_request(
        guide,
        {"mode": "learn", "question": question, "intent": "chat", "turn": {"source": "draft"}},
    )
    assert expected <= req["chapters"].keys()
    assert len(req["chapters"]) <= 3 and sum(map(len, req["chapters"].values())) <= 7500
    assert all(guide.chapters[k] == value for k, value in req["chapters"].items())
