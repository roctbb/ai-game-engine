import hashlib
import hmac
import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from test_distributed_execution import distributed, worker  # noqa: F401

from arena_tutor import geekclass
from arena_tutor.history import TutorHistory, TutorTurn, prompt_history
from arena_tutor.replay import project_turn
from identity.domain.model import AppSession, AuthProvider, UserRole
from shared.config.settings import settings

ANSWER = dict(answer="Проверь номер столбца.", line=1, example=None, guided=False)


def test_tutor_fragment_size_and_visible_line_limit():
    from pydantic import ValidationError

    lines = ["    seen.add((x, y))  # visited"] * 20
    example = "\n".join(lines)
    assert len(example) > 400
    assert geekclass.Answer(**(ANSWER | {"example": example})).example == example
    for invalid in [example + "\npass", "\r".join(lines + ["pass"]), "a" * 1601]:
        with pytest.raises(ValidationError):
            geekclass.Answer(**(ANSWER | {"example": invalid}))


@pytest.fixture()
def student(container, monkeypatch):
    monkeypatch.setattr(settings, "arena_tutor_secret", "t" * 32)
    user = AppSession.create("17", "Аня", UserRole.STUDENT, AuthProvider.GEEKCLASS)
    container.identity._sessions.save(user)
    return {"X-Session-Id": user.session_id}


def question(**changes):
    return (
        dict(
            request_id=str(uuid4()),
            question="Почему герой остался на месте?",
            code="print(x)",
            slot="p1",
            intent="debug",
        )
        | changes
    )


def lobby(client, container, student, slug):
    game = container.game_catalog.get_game_by_slug(slug)
    result = client.post(
        "/api/v1/lobbies", json=dict(game_id=game.game_id, title="Ёлка", access="public")
    )
    url = "/api/v1/lobbies/" + result.json()["lobby_id"]
    assert client.post(url + "/join", headers=student, json={}).is_success
    if game.active_version.team_play:
        for action in (
            dict(action="create", name="Звезда", crest="stag"),
            dict(action="choose", character="elf"),
        ):
            result = client.post(url + "/roster", headers=student, json=action)
            assert result.is_success, result.text
    return url


@pytest.mark.parametrize(
    ("slug", "slot"),
    [
        ("sleigh_chase_v1", "p1"),
        ("enchanted_forest_v1", "p1"),
        ("tanks_ctf_v1", "driver"),
        ("gem_race_v1", "player"),
        ("apple_market_v1", "player"),
    ],
)
def test_training_access_and_modes(client, container, student, slug, slot, monkeypatch):
    calls = []

    def mock(body):
        calls.append(body)
        return ANSWER

    monkeypatch.setattr(geekclass, "ask", mock)
    url = lobby(client, container, student, slug)
    path = url + "/tutor"
    assert client.get(path, headers=student).json()["mode"] == "learn"
    assert client.get(path + "/history", headers=student).status_code == 403
    assert client.patch(url, headers=student, json={"tutor_mode": "off"}).status_code == 403
    if slot == "p1":
        assert client.post(path, headers=student, json=question(slot="p2")).status_code == 403
    result = client.post(path, headers=student, json=question(slot=slot))
    assert result.status_code == 200, result.text
    assert calls[0]["game"] == slug and calls[0]["user_id"] == 17
    if slot == "p1":
        assert calls[0]["character"] == "elf"
    assert "def " not in calls[0]["rules"]
    assert "code" not in client.get(path + "/history").json()["history"][0]
    assert client.get(path, headers=student).json()["history"] == [result.json()]
    for mode in ("debug", "reference", "off"):
        assert client.patch(url, json={"tutor_mode": mode}).json()["tutor_mode"] == mode
        assert (
            client.post(path, headers=student, json=question(slot=slot, intent="idea")).status_code
            == 403
        )
        if mode == "reference":
            assert client.post(
                path, headers=student, json=question(slot=slot, intent="reference")
            ).is_success
            assert calls[-1]["code"] is None and calls[-1]["turn"] is None
            assert calls[-1]["history"][0]["answer"] == ANSWER["answer"]
    assert len(calls) == 2
    assert client.get(path, headers=student).json() == {"history": [], "mode": "off"}


def test_auto_routes_without_conveying_a_tab_or_disclosing_a_draft(client, container, student, monkeypatch):
    calls = []
    monkeypatch.setattr(geekclass, "ask", lambda data: calls.append(data) or ANSWER)
    path = lobby(client, container, student, "enchanted_forest_v1") + "/tutor"
    who = dict(slot="p1", character="elf")

    def ask(prompt, *, draft=False, **changes):
        body = dict(who, question=prompt)
        before = len(calls)
        preview = client.post(path + "/context", headers=student, json=body)
        assert preview.json() == {"draft": draft}
        assert len(calls) == before
        assert len(client.get(path, headers=student).json()["history"]) == before
        # A stale client could send code in every job. The full request must
        # make its own decision before the external call.
        result = client.post(path, headers=student, json=question(intent="auto", **body) | changes)
        assert result.is_success, result.text
        assert result.json()["intent"] == calls[-1]["intent"]
        return result.json()

    assert ask("сделай краткий пересказ кода из правил")["intent"] == "rules"
    assert calls[-1]["turn"] is calls[-1]["code"] is None
    for prompt in ("напиши поиск в ширину", "напиши код", "Помоги мне написать путь к подарку по лесу"):
        row = ask(prompt)
        assert row["input_source"] == "question" and row["intent"] == "chat"
        assert calls[-1]["code"] is None and calls[-1]["character"] == "elf"
        assert {"Олень", "Карта"} <= calls[-1]["chapters"].keys()
        assert calls[-1]["question"] == prompt
        assert not {"before", "state", "last_check", "inspection"} & calls[-1]["turn"].keys()
    assert ask("Почему мой бот стоит?", draft=True)["input_source"] == "draft"
    assert calls[-1]["code"] == "print(x)"
    assert ask("А почему?", draft=True)["input_source"] == "draft"
    assert ask("Как ходит олень?", focus_lines=[1, 1])["input_source"] == "draft"
    assert calls[-1]["turn"]["focus_lines"] == [1, 1]
    assert ask("Как ходит олень?")["input_source"] == "reference"
    assert calls[-1]["code"] is calls[-1]["turn"] is None
    assert client.post(path + "/context", headers=student, json={**who, "question": "?", "code": "x"}).status_code == 422
    assert client.post(path, headers=student, json=question(intent="auto", slot="p2")).status_code == 403


def test_auto_requires_learning_permission_at_each_step(client, container, student, monkeypatch):
    calls = []
    monkeypatch.setattr(geekclass, "ask", lambda data: calls.append(data) or ANSWER)
    base = lobby(client, container, student, "sleigh_chase_v1")
    path = base + "/tutor"
    msg = dict(question="Напиши поиск в ширину", slot="rules")
    body = question(intent="auto", code=None, **msg)
    assert client.post(path, headers=student, json=body).is_success
    assert calls[-1]["intent"] == "chat" and calls[-1]["code"] is None
    for extra in ({"character": "elf"}, {"code": "x"}, {"run_id": "x"}, {"focus_lines": [1, 1]}):
        assert client.post(path, headers=student, json=body | extra).status_code == 422
    assert client.post(path, headers=student, json=body | {"intent": "rules"}).is_success
    assert calls[-1]["intent"] == "rules"
    for mode in ("debug", "reference", "off"):
        assert client.patch(base, json={"tutor_mode": mode}).is_success
        for suffix, payload in (("/context", msg), ("/jobs", body), ("", body)):
            assert client.post(path + suffix, headers=student, json=payload).status_code == 403
    assert len(calls) == 2


def test_draft_changes_reach_only_the_follow_up_prompt(client, container, student, monkeypatch):
    calls = []
    monkeypatch.setattr(geekclass, "ask", lambda data: calls.append(data) or ANSWER)
    path = lobby(client, container, student, "enchanted_forest_v1") + "/tutor"
    original = "def home():\n    return 'stay'"
    changed = "# def home():\n#     return 'stay'"

    def ask(text, code, **values):
        body = question(intent="auto", character="elf", question=text, code=code, **values)
        result = client.post(path, headers=student, json=body)
        assert result.is_success, result.text
        assert "draft_mark" not in result.text and "draft_relation" not in result.text
        return [row.get("draft_relation") for row in calls[-1]["history"]]

    assert ask("Проверь мой код", original) == []
    assert ask("а сейчас?", original) == ["same"]
    assert ask("а сейчас?", "# новое пояснение\n" + original) == ["same_tree"] * 2
    assert ask("а сейчас?", changed) == ["changed"] * 3
    check = {
        "title": "У края карты", "prompt": "Эльф у правого края.", "before": ["." * 33] * 33,
        "start": [32, 2], "error": {"kind": "runtime", "line": 1, "message": "NameError"},
        "action": "context",
        "state": {
            "role": "elf", "tick": 0, "event": "quiet", "gifts": 0, "snow": 1, "reach": 5,
            "actions": ["stay"],
        },
    }
    assert ask("Разбери последнюю проверку", changed, check=check)[-1] == "same"
    assert calls[-1]["turn"]["last_check"]["error"]["message"] == "NameError"
    assert ask("а сейчас?", original) == ["same", "same", "same_tree", "changed", "changed"]
    assert ask("Сколько ходов длится игра?", original) == [None] * 6
    assert calls[-1]["code"] is None
    assert ask("Проверь мой код", original)[-2:] == ["same", None]
    assert "draft_mark" not in json.dumps(calls)
    assert "def home" not in str(calls[-1]["history"])
    for result in (client.get(path, headers=student), client.get(path + "/history")):
        assert result.is_success and len(result.json()["history"]) == len(calls)
        for field in ("draft_mark", "draft_relation", "prior_inspection", "def home", "NameError"):
            assert field not in result.text
    injected = question(intent="chat", draft_relation="same", draft_mark={"text": "fake"})
    assert client.post(path, headers=student, json=injected).status_code == 422


def test_prior_finding_distinguishes_a_partial_fix_from_a_wrong_diagnosis(
    client, container, student, monkeypatch,
):
    calls = []
    monkeypatch.setattr(geekclass, "ask", lambda data: calls.append(data) or ANSWER)
    path = lobby(client, container, student, "enchanted_forest_v1") + "/tutor"
    first = "def step(x): return x\nstep(1, 2)\nstep(2, 3)\nprint(0)"
    second = first.replace("step(1, 2)", "step(1)")
    for code in [first, second, second.replace("print(0)", "print(1)")]:
        prompt = "а сейчас?" if calls else "Проверь код"
        result = client.post(
            path, headers=student, json=question(intent="auto", question=prompt, code=code)
        )
        assert result.is_success, result.text
        assert "prior_inspection" not in result.text

    observation = {"reason": "arity", "line": 2, "given": 2}
    old, recent = calls[-1]["history"]
    assert old["draft_relation"] == recent["draft_relation"] == "changed"
    assert old["prior_inspection"] == calls[1]["history"][0]["prior_inspection"] == observation
    assert recent["prior_inspection"] == {**observation, "line": 3, "unchanged_through": 3}
    assert calls[-1]["turn"]["inspection"]["line"] == 3
    assert "step" not in str(calls[-1]["history"])
    for reply in [client.get(path, headers=student), client.get(path + "/history")]:
        assert "prior_inspection" not in reply.text and "unchanged_through" not in reply.text


def test_auto_uses_only_relevant_checks_even_from_old_clients(client, container, student, monkeypatch):
    calls = []
    monkeypatch.setattr(geekclass, "ask", lambda data: calls.append(data) or ANSWER)
    path = lobby(client, container, student, "sleigh_chase_v1") + "/tutor"
    check = dict(
        title="Доставка", prompt="Ячейка базы свободна.", before=["." * 17] * 21, start=[13, 14],
        state=dict(
            turn=1, actions=["stay", "down"], has_gift=True, enemy_has_gift=False,
            weather="calm", wind=None, frozen=[], covered={},
        ),
        error=dict(kind="runtime", line=1, message="NameError"), logs=["не отправлять"],
    )

    def ask(text, **extra):
        body = question(intent="auto", character="elf", question=text, check=check | extra)
        return client.post(path, headers=student, json=body)

    assert ask("Как работает ветер?", action="context").is_success
    assert calls[-1]["intent"] == "rules" and calls[-1]["turn"] is calls[-1]["code"] is None
    assert ask("Напиши BFS", action="context").is_success
    assert calls[-1]["intent"] == "chat" and calls[-1]["code"] is None
    assert "last_check" not in (calls[-1]["turn"] or {})
    assert ask("Разбери последнюю проверку", action="context").is_success
    assert calls[-1]["turn"]["last_check"]["error"]["line"] == 1
    assert "logs" not in calls[-1]["turn"]["last_check"]
    assert ask("Как работает ветер?").is_success
    assert calls[-1]["intent"] == "chat" and calls[-1]["turn"]["source"] == "local_check"
    assert ask("Напиши BFS", action="context", state=check["state"] | {"extra": "x"}).status_code == 422
    assert len(calls) == 4


def test_local_check_is_draft_only_and_not_persisted(client, container, student, monkeypatch):
    calls = []
    monkeypatch.setattr(geekclass, "ask", lambda data: calls.append(data) or ANSWER)
    url = lobby(client, container, student, "sleigh_chase_v1")
    check = dict(
        title="Доставка",
        prompt="Ячейка базы свободна.",
        before=["." * 17] * 21,
        start=[13, 14],
        state=dict(
            turn=1,
            actions=["stay", "down"],
            has_gift=True,
            enemy_has_gift=False,
            weather="calm",
            wind=None,
            frozen=[],
            covered={},
        ),
        error=dict(kind="runtime", line=1, message="NameError"),
        logs=["13 14"],
    )

    def post(**changes):
        body = question(intent="chat", check=check, character="elf") | changes
        return client.post(url + "/tutor", headers=student, json=body)

    assert post(slot="p2").status_code == 403
    assert post(run_id="other").status_code == 422
    assert post(intent="rules").status_code == 422
    assert post(code=None).status_code == 422
    assert post(check=check | {"before": []}).status_code == 422
    assert post(check=check | {"logs": ["x" * 481]}).status_code == 422
    assert post(check=check | {"error": None}).status_code == 422
    assert post(check=check | {"source": "snapshot"}).status_code == 422
    for template in (
        "Что изменилось и что проверить первым? Если видна ошибка, покажи исправление в рамках режима.",
        "Что получилось и что проверить первым? Дай одну подсказку по приложенному ходу без готового решения.",
    ):
        old = f"Кратко прокомментируй проверки моего черновика. {template}\nДоставка, ход 1."
        assert post(question=old).status_code == 422
        job = client.post(
            url + "/tutor/jobs", headers=student,
            json=question(intent="chat", question=old, check=check, character="elf"),
        )
        assert job.status_code == 422 and "Авторазбор отключён" in job.text
    assert not calls
    assert not client.get(url + "/tutor", headers=student).json().get("job")
    assert post().is_success
    assert calls[0]["code"] == "print(x)"
    assert calls[0]["turn"]["source"] == "local_check"
    assert calls[0]["turn"]["error"] == check["error"]
    assert calls[0]["turn"]["logs"] == check["logs"]
    recent = check | {
        "action": "context",
        "turn_number": 3,
        "scenarios": [{"title": "Доставка", "passed": False, "previous": True}],
    }
    assert post(check=recent, question="Что случилось?").is_success
    assert calls[-1]["question"] == "Что случилось?"
    turn = calls[-1]["turn"]
    assert turn["source"] == "draft" and turn["inspection"]["line"] == 1
    assert turn["last_check"] == {
        "title": "Доставка",
        "prompt": check["prompt"],
        "turn_number": 3,
        "start": (13, 14),
        "error": check["error"],
        "scenarios": {
            "passed": 0, "total": 1, "now_fail": ["Доставка"], "failed": ["Доставка"]
        },
    }
    assert post(check=recent, focus_lines=[1, 1]).status_code == 422
    assert post(check=recent, intent="rules").status_code == 422
    assert post(check=recent | {"turn_number": 0}).status_code == 422
    assert post(check=recent | {"before": ["!"]}).status_code == 422
    item = client.get(url + "/tutor/history").json()["history"][0]
    assert not {"turn", "check", "last_check", "code", "logs"} & item.keys()
    assert client.patch(url, json={"tutor_mode": "reference"}).is_success
    assert post().status_code == 422
    assert post(check=recent).status_code == 422
    assert len(calls) == 2


def test_forest_local_check_matches_game_role_and_board(client, container, student, monkeypatch):
    calls = []
    monkeypatch.setattr(geekclass, "ask", lambda data: calls.append(data) or ANSWER)
    forest = lobby(client, container, student, "enchanted_forest_v1")
    sleigh = lobby(client, container, student, "sleigh_chase_v1")
    check = dict(
        title="У края карты", prompt="Эльф у правого края.", before=["." * 33] * 33,
        start=[32, 2], error=dict(kind="runtime", line=2, message="IndexError"),
        state=dict(role="elf", tick=0, event="quiet", gifts=0, snow=1, reach=5, actions=["stay"]),
    )

    def post(url, **changes):
        body = question(intent="chat", check=check | changes, character="elf")
        return client.post(url + "/tutor", headers=student, json=body)

    assert post(sleigh).status_code == 422
    assert post(forest, state=check["state"] | {"role": "deer"}).status_code == 422
    assert post(forest, start=[33, 2]).status_code == 422
    assert post(forest, before=["." * 32] * 33).status_code == 422
    assert post(forest).is_success
    assert len(calls) == 1 and calls[0]["turn"]["source"] == "local_check"


def test_fix_requires_learn_and_a_checked_replacement(client, container, student, monkeypatch):
    url = lobby(client, container, student, "enchanted_forest_v1")
    source = "def make_move(x, y, field, state):\n    return stay"
    check = {
        "title": "Снегопад",
        "prompt": "Проверь команду.",
        "start": [3, 5],
        "before": ["." * 33] * 33,
        "error": {"kind": "runtime", "line": 2, "message": "NameError"},
        "state": {
            "role": "elf", "tick": 0, "event": "quiet", "gifts": 0,
            "snow": 1, "reach": 5, "actions": ["stay"],
        },
    }
    calls = []
    draft = {
        **ANSWER, "line": 2, "kind": "snippet", "example": '    return "stay"',
        "edit": {"start": 2, "end": 2},
    }

    def service(url, content, **_):
        body = json.loads(content)
        calls.append(body["turn"]["action"])
        assert body["turn"]["inspection"]["line"] == 2
        assert body["code"] == source
        reply = draft if calls[-1] == "fix" else ANSWER
        return httpx.Response(200, json=reply, request=httpx.Request("POST", url))

    monkeypatch.setattr(geekclass.httpx, "post", service)

    def ask(action):
        payload = question(
            intent="chat", character="elf", code=source, check={**check, "action": action}
        )
        return client.post(url + "/tutor", headers=student, json=payload)

    assert ask("run").status_code == 422
    result = ask("fix").json()
    assert result["edit"] == draft["edit"] and result["example"] == draft["example"]
    assert source.splitlines()[0] not in json.dumps(result)
    draft["example"] = "    return another_unknown"
    bad = ask("fix").json()
    assert bad["guided"] and bad["example"] is None and bad["edit"] is None
    assert client.patch(url, json={"tutor_mode": "debug"}).is_success
    assert ask("fix").status_code == 403
    assert ask("explain").json()["example"] is None
    assert calls == ["fix", "fix", "explain"]


def test_off_topic_requests_do_not_become_followup_context():
    turns = [dict(request_id="1", kind="off_topic", question="Посторонняя тема", answer="…")]
    assert prompt_history(turns, turns) == []


def test_single_task_contract(client, container, student, monkeypatch):
    def post(url, content, headers, timeout):
        assert url.endswith("/api/arena/tutor")
        signature = hmac.new(
            b"t" * 32, headers["X-Arena-Time"].encode() + b"." + content, hashlib.sha256
        )
        assert headers["X-Arena-Signature"] == signature.hexdigest()
        body = json.loads(content)
        assert body["game"] == "maze_escape_v1"
        assert body["rules"] == docs["player_instruction"]
        assert "21×21" in body["chapters"]["Общий формат карты"]
        assert "Учебная цель" not in body["rules"]
        return httpx.Response(200, json=ANSWER, request=httpx.Request("POST", url))

    monkeypatch.setattr(geekclass.httpx, "post", post)
    game = container.game_catalog.get_game_by_slug("maze_escape_v1")
    docs = client.get(f"/api/v1/games/{game.game_id}/docs", headers=student).json()
    url = f"/api/v1/single-tasks/{game.game_id}/tutor"
    assert (
        client.post(url, headers=student, json=question(slot="agent")).json()["answer"]
        == ANSWER["answer"]
    )
    assert (
        client.post(url, headers=student, json=question(slot="agent", user_id=12)).status_code
        == 422
    )
    multiplayer = container.game_catalog.get_game_by_slug("sleigh_chase_v1")
    assert (
        client.get(f"/api/v1/single-tasks/{multiplayer.game_id}/tutor", headers=student).status_code
        == 403
    )
    monkeypatch.setattr(settings, "arena_tutor_secret", "")
    assert client.post(url, headers=student, json=question(slot="agent")).status_code == 403


def test_sleigh_frame_only_contains_own_character_in_own_coordinates():
    event = dict(type="bot_print", team_id="a", slot_key="p1", tick=4, message="mine")
    player = dict(team_id="a", slot="p1", pos=[3, 1], side=1, ammo=2, source_code="private")
    frame = dict(players=[player, dict(player, slot="p2", pos=[0, 5])], carrier=1)
    replay = SimpleNamespace(
        frames=[dict(tick=4, frame=frame)],
        events=[
            event,
            dict(event, team_id="b", message="private"),
            dict(event, slot_key="p2", message="private"),
        ],
    )
    turn = project_turn(replay, "sleigh_chase_v1", SimpleNamespace(team_id="a"), "p1", 4)
    assert turn["selected_frame"]["pos"] == [3, 15]
    assert turn["events"] == [dict(type="bot_print", tick=4, message="mine")]
    assert "private" not in str(turn)


@pytest.mark.parametrize(
    "turns, expected",
    [(None, [30, 4]), (0, [30, 4]), (1, [28, 30]), (2, [2, 28]), (3, [4, 2])],
)
def test_forest_tutor_uses_the_coordinate_system_of_the_recorded_bot(turns, expected):
    team = {} if turns is None else {"bot_turns": turns}
    player = dict(team_id="b", slot="p1", pos=[30, 4])
    frame = dict(size=33, teams={"b": team}, players=[player])
    replay = SimpleNamespace(frames=[dict(tick=1, frame=frame)], events=[])
    turn = project_turn(replay, "enchanted_forest_v1", SimpleNamespace(team_id="b"), "p1", 1)
    assert turn["selected_frame"]["pos"] == expected
    assert player["pos"] == [30, 4]


def test_prompt_history_keeps_recent_local_context_and_excerpts_older_turns():
    turns = [
        dict(
            request_id=str(i),
            question="Про лёд " + "вопрос " * 90 + "А если вдвоём?",
            answer="Сначала " + "ответ " * 140 + "Проверь приоритет.",
            kind="explain",
            example="print(x)",
            code="private",
        )
        for i in range(6)
    ]
    turns[1]["question"] = "А потом?"
    previous = prompt_history(turns, turns[:5])
    assert [row["same_chat"] for row in previous] == [True] * 5 + [False]
    assert all("code" not in row and "request_id" not in row for row in previous)
    for i in (0, 5):
        assert len(previous[i]["question"]) <= 200
        assert previous[i]["question"].startswith("Про лёд")
        assert previous[i]["question"].endswith("А если вдвоём?")
        assert len(previous[i]["answer"]) <= 320
        assert previous[i]["answer"].endswith("Проверь приоритет.")
        assert previous[i]["kind"] == "explain" and previous[i]["example"] == "print(x)"
    assert previous[1]["question"] == "А потом?"
    for row in previous[2:5]:
        assert row["question"] == turns[0]["question"] and len(row["question"]) > 320
        assert row["answer"] == turns[0]["answer"] and len(row["answer"]) > 480


def test_persistent_history_is_scoped():
    engine = create_engine("sqlite://")
    TutorTurn.__table__.create(engine)
    db = sessionmaker(engine)
    history = TutorHistory(db)
    for name in ("a", "b", "a"):
        history.add(name, "one", "lobby", dict(name=name))
    assert TutorHistory(db).recent(subject="a", game_id="one") == [{"name": "a"}] * 2
    assert history.recent(subject="a", game_id="two") == []
    assert history.recent(lobby_id="lobby", limit=2) == [{"name": "b"}, {"name": "a"}]


@pytest.mark.parametrize(
    ("slug", "slot"), [("sleigh_chase_v1", "p1"), ("enchanted_forest_v1", "p2")]
)
@pytest.mark.usefixtures("distributed")
def test_practice_replay_uses_the_recorded_hero_only(
    client, container, student, monkeypatch, slug, slot
):
    url = lobby(client, container, student, slug)
    code = "def make_move(x, y, field, state):\n    print('my log')\n    return 'right'\n"
    draft = client.post(
        url + "/roster", headers=student, json=dict(action="draft", character="elf", code=code)
    )
    assert draft.is_success, draft.text
    roster = client.post(url + "/roster", json={"action": "demo"}).json()
    demo = roster["teams"][-1]["id"]
    duel = client.post(
        url + "/duels", headers=student, json=dict(opponent_team_id=demo, practice=True)
    )
    assert duel.is_success, duel.text
    assert worker._pull_and_execute_once()["status"] == "completed"
    rid = duel.json()["run_id"]
    public = client.get("/api/v1/replays/runs/" + rid, headers=student).json()
    assert {e["slot_key"] for e in public["events"] if e["type"] == "debug_snapshot"} == {slot}
    calls = []

    def mock(body):
        calls.append(body)
        return ANSWER

    monkeypatch.setattr(geekclass, "ask", mock)

    def ask(**changes):
        return client.post(
            url + "/tutor",
            headers=student,
            json=question(code=None, run_id=rid, intent="turn", tick=1, slot=slot) | changes,
        )

    assert ask(slot="p3").status_code == 403
    assert ask(code="fake").status_code == 422
    assert ask(tick=9999).status_code == 422
    assert ask(focus_lines=[3, 500]).status_code == 422
    response = ask(focus_lines=[2, 3])
    assert response.is_success, response.text
    assert len(calls) == 1
    assert calls[0]["code"] == code
    assert calls[0]["character"] == "elf"
    turn = calls[0]["turn"]
    assert turn["focus_lines"] == [2, 3]
    assert (
        turn["before_move"]["returned"] == "right" and "right" in turn["before_move"]["neighbors"]
    )
    assert turn["events"][0]["message"] == "my log"
    assert "codes_by_slot" not in str(turn)


def test_free_chat_goal_context_and_limits(client, container, student, monkeypatch):
    calls = []

    def respond(payload):
        calls.append(payload)
        if len(calls) == 1:
            return dict(ANSWER, kind="explain", goal="Хочу запомнить клетки")
        if len(calls) == 3:
            return dict(ANSWER, kind="reset")
        return dict(ANSWER, kind="hint", goal="Выдуманный замысел")

    monkeypatch.setattr(geekclass, "ask", respond)
    monkeypatch.setattr(
        geekclass, "limits", lambda uid: {"daily_tokens_left": 9, "daily_tokens": 15, "user": uid}
    )
    url = lobby(client, container, student, "sleigh_chase_v1") + "/tutor"
    assert client.get(url + "/limits", headers=student).json()["user"] == 17
    chapters = client.get(url, headers=student).json()["chapters"]
    assert "Ветер" in chapters["Погода"]
    for prompt in (
        "Хочу запомнить клетки. Как проверить?",
        "А если их две?",
        "Забудь идею",
        "Как дует ветер?",
    ):
        result = client.post(url, headers=student, json=question(intent="chat", question=prompt))
        assert result.is_success, result.text
    assert calls[1]["history"][0]["same_chat"]
    assert calls[1]["history"][0]["question"].startswith("Хочу")
    assert calls[1]["goal"] == calls[2]["goal"] == "Хочу запомнить клетки"
    assert not calls[3]["goal"]
    assert calls[3]["chapters"]["Погода"] == chapters["Погода"]
    assert calls[3]["chapters"].items() < chapters.items()
    assert "Гринч" in chapters and "Гринч" not in calls[3]["chapters"]
    assert calls[3]["code"] == "print(x)"
    assert (
        client.post(url, headers=student, json=question(intent="chat", goal="fake")).status_code
        == 422
    )
    assert client.patch(url[:-6], json={"tutor_mode": "reference"}).is_success
    assert client.post(url, headers=student, json=question(intent="chat")).is_success
    assert calls[-1]["code"] is None and calls[-1]["turn"] is None and not calls[-1]["goal"]
    assert client.patch(url[:-6], json={"tutor_mode": "off"}).is_success
    assert client.get(url + "/limits", headers=student).status_code == 403


def test_all_packaged_games_use_public_docs_without_guide_solutions():
    from app.dependencies import get_games_root
    from arena_tutor.rules import guide_for
    from game_catalog.infrastructure.manifest_loader import load_game_manifest

    manifests = list(get_games_root().glob("*/manifest.yaml"))
    assert manifests
    for path in manifests:
        manifest = load_game_manifest(path)
        guide = guide_for(manifest.id)
        expected = manifest.player_instruction.strip()
        supplement = path.parent / "tutor_api_ru.md"
        if supplement.is_file():
            expected += "\n\n" + supplement.read_text(encoding="utf-8").strip()
        assert guide and guide.api == expected and len(guide.api) <= 4000, manifest.id
        assert 1 <= len(guide.chapters) <= 24
        assert "API" not in guide.chapters
        for body in guide.chapters.values():
            assert 0 < len(body) <= 5000
            for excluded in ("def ", "```", "<!--", "renderer/", "BFS", "стратегия", "минимальный пример"):
                assert excluded.lower() not in body.lower(), (manifest.id, excluded)
    forest = guide_for("enchanted_forest_v1").chapters
    assert "20 секунд" in forest["Турнир"]
    assert any(span in forest["События на карте"] for span in ("120–149", "от 120 до 149"))
    assert "Погода" not in forest
    sleigh = guide_for("sleigh_chase_v1").chapters
    assert "15 ходов" in sleigh["Введение"]
    assert "11 очков" in sleigh["Первый матч"]
    for chapters in (forest, sleigh):
        assert "создайте команду" not in chapters["Первый матч"]
        assert "Что попробовать первым" not in chapters["Первый матч"]
    assert "скользит" in guide_for("ice_slide_v1").chapters["Общий формат карты"]


def test_new_game_sends_the_same_documentation_as_the_chat(client, container, student, monkeypatch):
    calls = []
    monkeypatch.setattr(geekclass, "ask", lambda data: calls.append(data) or ANSWER)
    game = container.game_catalog.get_game_by_slug("ice_slide_v1")
    url = f"/api/v1/single-tasks/{game.game_id}/tutor"
    thread = client.get(url, headers=student).json()
    assert thread["mode"] == "learn"
    assert client.post(url, headers=student, json=question(slot="agent")).is_success
    assert thread["chapters"] == calls[0]["chapters"] | {"API": calls[0]["rules"]}
    assert "скользит" in str(calls[0]["chapters"])


def test_missing_documentation_disables_previously_supported_game(client, container, student, monkeypatch):
    room = lobby(client, container, student, "sleigh_chase_v1") + "/tutor"
    monkeypatch.setattr("arena_tutor.router.guide_for", lambda _: None)
    assert client.get(room + "/history").json()["available"] is False
    assert client.get(room, headers=student).json() == {"mode": "off", "history": []}
    assert client.post(room, headers=student, json=question(slot="p1")).status_code == 403


def test_chapter_limits_preserve_sections_and_keep_api_separate():
    from arena_tutor.rules import _chapters

    text = "## API\n" + "x" * 4000 + "\n" + "y" * 1300
    chapters = _chapters(text + "".join(f"\n## Страница {i}\nФакт." for i in range(30)))
    assert "API" not in chapters
    assert "x" * 4000 in chapters.values() and "y" * 1300 in chapters.values()
    assert len(chapters) == 24


def test_unknown_multiplayer_format_never_shares_unattributed_diagnostics():
    from execution.domain.model import RunKind

    run = SimpleNamespace(team_id="mine", run_kind=RunKind.TRAINING_MATCH)
    replay = SimpleNamespace(
        frames=[{"tick": 2, "frame": {"private": "other"}}],
        events=[
            dict(tick=2, type="bot_print", message="private"),
            dict(tick=2, type="bot_error", team_id="other", slot_key="p1", message="private"),
            dict(tick=2, type="bot_print", team_id="mine", slot_key="p1", message="mine"),
        ],
    )
    turn = project_turn(replay, "new_game", run, "p1", 2)
    assert turn["events"] == [dict(tick=2, type="bot_print", message="mine")]
    assert "private" not in str(turn)


def test_background_job_restores_question_without_code(client, container, student, monkeypatch):
    import time
    from threading import Event

    path = lobby(client, container, student, "sleigh_chase_v1") + "/tutor"
    assert client.patch(path[:-6], json={"tutor_model": "gpt-6.1-sol"}).is_success
    ready = Event()
    calls = []

    def delayed(payload):
        calls.append(payload)
        ready.wait(timeout=5)
        return ANSWER

    monkeypatch.setattr(geekclass, "ask", delayed)
    draft = "def make_move(x, y, field, state):\n    return 'left'  # ещё не сохранено\n"
    data = question(intent="chat", code=draft, focus_lines=[2, 2], character="elf")
    try:
        assert client.post(path + "/jobs", headers=student, json=data).status_code == 202
        job = client.get(path, headers=student).json()["job"]
        assert job["request_id"] == data["request_id"] and "code" not in job
        assert client.get(
            path, headers=student, params={"waiting_for": job["request_id"]}
        ).json() == {"mode": "learn", "job": job}
        assert client.post(path + "/jobs", headers=student, json=question()).status_code == 409
    finally:
        ready.set()
    for _ in range(100):
        state = client.get(path, headers=student).json()
        if "job" not in state:
            break
        time.sleep(0.01)
    assert state["history"][-1]["request_id"] == data["request_id"]
    assert "code" not in state["history"][-1]
    assert state["history"][-1]["input_source"] == "draft"
    assert state["history"][-1]["queue_ms"] >= 0
    assert len(calls) == 1 and calls[0]["model"] == "gpt-6.1-sol"
    assert calls[0]["code"] == draft
    assert calls[0]["turn"] == {"source": "draft", "focus_lines": [2, 2]}
    assert client.patch(path[:-6], json={"tutor_mode": "off"}).is_success
    assert client.post(path + "/jobs", headers=student, json=question()).status_code == 403


def test_jobs_across_processes_are_private_and_recover_after_failure():
    from arena_tutor.history import TutorJob

    engine = create_engine("sqlite://")
    TutorJob.__table__.create(engine)
    one, two = (TutorHistory(sessionmaker(engine)) for _ in range(2))
    data = dict(game_id="g", lobby_id="l", request_id="q", question="Как?")
    assert one.start("a", data) and not two.start("a", data)
    assert two.job("a", "g", "l") == data
    assert two.job("b", "g", "l") is None
    assert two.job("a", "g", "x") is None
    one.finish("a", data, "Позже")
    assert two.job("a", "g", "l")["error"] == "Позже"
    assert two.start("a", data)
    two.finish("a", data)
    assert one.job("a", "g", "l") is None


def test_guide_reloads_only_approved_sections(tmp_path, monkeypatch):
    from arena_tutor import rules

    monkeypatch.setattr(rules, "find_game_manifest_path", lambda **kwargs: tmp_path / "manifest")
    monkeypatch.setattr(rules, "load_game_manifest", lambda _: SimpleNamespace(player_instruction="Справка"))
    path = tmp_path / "docs/player_guide_ru.md"
    path.parent.mkdir()
    assert rules.guide_for("new_game") is None
    for number in [44, 66]:
        text = f"Снегопад длится {number} ходов."
        path.write_text(
            "# Новая игра\n<!-- page weather -->\n## Погода\n" + text
            + "\n```python\ndef bot(): pass\n## Неверная глава\n```\n<!-- hint -->Совет"
            + "\n## Тактика\nлишнее\n### Шаг\nлишнее\n## Очки\nКаждая монета даёт балл."
        )
        guide = rules.guide_for("new_game")
        assert guide.chapters == {"Погода": text, "Очки": "Каждая монета даёт балл."}
    path.unlink()
    assert rules.guide_for("new_game") is None


def test_model_is_controlled_by_staff_and_saved_per_lobby(client, container, student, monkeypatch):
    from training_lobby.infrastructure.sqlalchemy_repository import (
        _map_lobby_from_orm,
        _map_lobby_to_orm,
    )

    path = lobby(client, container, student, "enchanted_forest_v1")
    calls = []
    monkeypatch.setattr(geekclass, "ask", lambda data: calls.append(data) or ANSWER)
    assert client.get(path).json()["tutor_model"] is None
    assert (
        client.patch(path, headers=student, json={"tutor_model": "gpt-6.1-sol"}).status_code == 403
    )
    assert client.patch(path, json={"tutor_model": "unknown"}).status_code == 422
    assert (
        client.post(
            path + "/tutor/jobs", headers=student, json=question(model="gpt-6.1-sol")
        ).status_code
        == 422
    )
    for option in ("gpt-6.1-sol", "gpt-6.1-terra", "default"):
        expected = None if option == "default" else option
        updated = client.patch(path, json={"tutor_model": option}).json()
        assert updated["tutor_model"] == expected
        assert client.patch(path, json={"tutor_mode": "learn"}).json()["tutor_model"] == expected
        saved = container.training_lobby.get_lobby(updated["lobby_id"])
        assert _map_lobby_from_orm(_map_lobby_to_orm(saved)).tutor_model == expected
        assert client.post(path + "/tutor", headers=student, json=question()).is_success
        assert calls[-1]["model"] == expected
