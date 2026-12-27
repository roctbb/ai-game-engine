from copy import deepcopy
from datetime import timedelta
import time
from uuid import uuid4

import jwt
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from shared.config.settings import settings
from shared.db.base import Base
from shared.kernel import ForbiddenError, utc_now
from training_lobby.application import guard
from training_lobby.domain.model import LobbyStatus
from training_lobby.infrastructure.sqlalchemy_repository import SqlAlchemyLobbyRepository


def sso(client, user_id, name, role):
    token = jwt.encode({"id": user_id, "name": name, "role": role, "iat": int(time.time())}, settings.jwt_secret, algorithm="HS256")
    response = client.post("/api/v1/auth/login/geekclass", headers={"Authorization": "Bearer " + token})
    assert response.status_code == 200
    return {"X-Session-Id": response.json()["session_id"]}


@pytest.fixture
def fair(client, container, monkeypatch):
    teacher = sso(client, 2, "Учитель", "teacher")
    student = sso(client, 4, "Ученик", "student")
    state = {"authorized": True, "device_id": "device-a", "session_id": "session-a", "rounds": {}, "calls": [], "snapshot": None}

    def call(path, actor_id, **payload):
        state["calls"].append((path, actor_id, payload))
        assert actor_id == 2
        if path == "rooms":
            return {"items": [{"id": "room-a", "name": "Кабинет 409"}]}
        if path == "proofs/start":
            handle = str(uuid4())
            state["rounds"][handle] = payload
            return {"state": "ready", "items": [{"id": handle, "token": "lan-token", "url": "https://lan.example/v1/browser-proof"}]}
        if path == "proofs/consume":
            if not state["authorized"] or payload["proof_id"] not in state["rounds"]:
                raise ForbiddenError("Сеть не подтверждена")
            state["rounds"].pop(payload["proof_id"])
            if callback := state.get("on_consume"):
                callback()
            return {"authorized": True, "user_id": 4, "session_id": state["session_id"], "device_id": state["device_id"],
                    "router_id": "router-a", "proved_at": utc_now().isoformat(), "last_confirmed_at": utc_now().isoformat()}
        if path == "snapshot":
            if state["snapshot"] is None:
                raise guard.GuardUnavailable("Нет связи")
            return deepcopy(state["snapshot"])
        raise AssertionError(path)

    monkeypatch.setattr(guard, "call_guard", call)
    game = client.post("/api/v1/games", headers=teacher, json={"slug": "fair-game", "title": "Fair game", "mode": "small_match",
                       "semver": "1.0.0", "required_slots": [{"key": "bot", "title": "Bot", "required": True}]}).json()
    created = client.post("/api/v1/lobbies", headers=teacher, json={"game_id": game["game_id"], "title": "Сеть кабинета", "access": "public",
                          "fair_mode": True, "guard_room_id": "room-a"})
    assert created.status_code == 200, created.text
    assert created.json()["fair_mode"] and created.json()["guard_room_name"] == "Кабинет 409"
    return teacher, student, created.json()["lobby_id"], state


def challenge(client, path, headers, body=None, method="POST"):
    kwargs = {"json": body or {}} if method != "GET" else {}
    response = client.request(method, path, headers=headers, **kwargs)
    assert response.status_code == 428, response.text
    proof = response.json()["detail"]
    return {**headers, "X-Guard-Ticket": proof["ticket"], "X-Guard-Proofs": proof["items"][0]["id"]}


def join(client, lobby_id, student):
    path = f"/api/v1/lobbies/{lobby_id}/join"
    headers = challenge(client, path, student)
    response = client.post(path, headers=headers, json={})
    assert response.status_code == 200, response.text
    return response.json()["my_team_id"]


def snapshot(container, lobby_id, state="offline", event_id="disconnect-1", fresh=True):
    binding = container.training_lobby.get_lobby(lobby_id).guard_bindings["Ученик"]
    return {"server_time": utc_now().isoformat(), "history_complete": True,
            "room": {"id": "room-a", "routers": [{"id": "router-a", "fresh": fresh}]},
            "items": [{"session_id": binding["session_id"], "user_id": 4, "device_id": "device-a", "router_id": "router-a", "state": state}],
            "events": [{"id": event_id, "kind": "device_disconnected", "router_id": "router-a", "session_id": binding["session_id"], "occurred_at": utc_now().isoformat()}]}


def test_fair_mode_requires_real_sso_and_teacher_room(client, fair):
    teacher, student, lobby_id, state = fair
    path = f"/api/v1/lobbies/{lobby_id}/join"
    assert client.post(path, headers={"X-Test-No-Session": "1"}, json={}).status_code == 401
    dev = client.post("/api/v1/auth/dev-login", json={"nickname": "guest", "role": "student"}).json()
    assert client.post(path, headers={"X-Session-Id": dev["session_id"]}, json={}).status_code == 403
    assert client.put(f"/api/v1/lobbies/{lobby_id}/guard/settings", headers=student, json={"fair_mode": False}).status_code == 403
    assert client.put(f"/api/v1/lobbies/{lobby_id}/guard/settings", headers=teacher, json={"fair_mode": "true"}).status_code == 422
    assert client.put(f"/api/v1/lobbies/{lobby_id}/guard/settings", headers=teacher, json={"fair_mode": True, "guard_room_id": "room-b"}).status_code == 403
    assert client.get("/api/v1/lobbies", headers=student).json()[0]["fair_mode"]


def test_proof_bound_to_operation_payload_and_app_session_and_one_use(client, fair, container):
    teacher, student, lobby_id, state = fair
    path = f"/api/v1/lobbies/{lobby_id}/join"
    headers = challenge(client, path, student)
    assert client.post(path.replace("/join", "/play"), headers=headers, json={}).status_code == 403
    assert client.post(path, headers=headers, json={"access_code": "changed"}).status_code == 403
    other_session = sso(client, 4, "Ученик", "student")
    assert client.post(path, headers={**headers, **other_session}, json={}).status_code == 403
    state["authorized"] = False
    assert client.post(path, headers=headers, json={}).status_code == 403
    assert not container.training_lobby.get_lobby(lobby_id).teams
    state["authorized"] = True
    assert client.post(path, headers=headers, json={}).status_code == 200
    assert client.post(path, headers=headers, json={}).status_code == 403
    assert all(actor == 2 for _, actor, _ in state["calls"])


def test_all_gameplay_routes_require_proof_and_reject_device_switch(client, fair, container):
    teacher, student, lobby_id, state = fair
    team_id = join(client, lobby_id, student)
    for path, body in [(f"/api/v1/lobbies/{lobby_id}/play", {}),
                       (f"/api/v1/lobbies/{lobby_id}/teams/{team_id}/ready", {"ready": True}),
                       (f"/api/v1/lobbies/{lobby_id}/duels", {"opponent_team_id": "another"}),
                       (f"/api/v1/teams/{team_id}/slots/bot", {"code": "print(1)"})]:
        method = "PUT" if "/slots/" in path else "POST"
        headers = challenge(client, path, student, body, method)
        state["device_id"] = "other-device"
        assert client.request(method, path, headers=headers, json=body).status_code == 403
        state["device_id"] = "device-a"
    assert client.put(f"/api/v1/lobbies/{lobby_id}/guard/settings", headers=teacher, json={"fair_mode": False}).status_code == 422
    # Leaving stays possible when the classroom network cannot be proved.
    assert client.post(f"/api/v1/lobbies/{lobby_id}/teams/{team_id}/leave", headers=student).status_code == 200
    assert not container.training_lobby.get_lobby(lobby_id).guard_bindings


def test_monitor_without_student_browser_notifies_once_and_blocks_queue(client, fair, container):
    teacher, student, lobby_id, state = fair
    team_id = join(client, lobby_id, student)
    lobby = container.training_lobby.get_lobby(lobby_id)
    lobby.mark_ready(team_id, True)
    state["snapshot"] = snapshot(container, lobby_id)
    container.guard.poll_all()
    container.guard.poll_all()
    assert not container.training_lobby.get_lobby(lobby_id).teams[team_id].ready
    assert not container.training_lobby.team_has_network(lobby, team_id)
    path = f"/api/v1/lobbies/{lobby_id}/guard/presence"
    data = client.get(path, headers=teacher).json()
    assert len(data["events"]) == 1 and not data["events"][0]["acknowledged"]
    assert data["participants"][0]["state"] == "offline"
    assert client.get(path, headers=student).status_code == 403
    assert client.get(f"/api/v1/lobbies/{lobby_id}/stream?max_events=1", headers=student).status_code == 403
    event_id = data["events"][0]["id"]
    assert client.post(f"/api/v1/lobbies/{lobby_id}/guard/events/{event_id}/acknowledge", headers=teacher).status_code == 204
    assert client.get(path, headers=teacher).json()["events"][0]["acknowledged"]


@pytest.mark.parametrize("problem", ["service_down", "stale", "wrong_room", "wrong_user", "source_lost"])
def test_guard_outage_and_bad_data_never_accuse_student(client, fair, container, problem):
    _, student, lobby_id, state = fair
    join(client, lobby_id, student)
    data = snapshot(container, lobby_id)
    if problem == "stale": data["server_time"] = (utc_now() - timedelta(minutes=1)).isoformat()
    elif problem == "wrong_room": data["room"]["id"] = "room-b"
    elif problem == "wrong_user": data["items"][0]["user_id"] = 999
    elif problem == "source_lost": data["room"]["routers"][0]["fresh"] = False; data["items"][0]["state"] = "unknown"
    state["snapshot"] = None if problem == "service_down" else data
    container.guard.poll_all()
    assert not container.guard.presence(lobby_id)["events"]
    assert container.guard.presence(lobby_id)["participants"][0]["state"] == "unknown"


def test_short_disconnect_survives_reconnection_between_polls(client, fair, container):
    _, student, lobby_id, state = fair
    join(client, lobby_id, student)
    state["snapshot"] = snapshot(container, lobby_id, state="online")
    container.guard.poll_all()
    assert len(container.guard.presence(lobby_id)["events"]) == 1


def test_stop_during_network_request_prevents_late_admission(client, fair, container):
    _, student, lobby_id, state = fair
    path = f"/api/v1/lobbies/{lobby_id}/join"
    headers = challenge(client, path, student)
    state["on_consume"] = lambda: container.training_lobby.set_status(lobby_id, LobbyStatus.STOPPED)
    assert client.post(path, headers=headers, json={}).status_code == 403
    assert not container.training_lobby.get_lobby(lobby_id).teams


def test_fair_mode_settings_bindings_alerts_survive_repository_reload(client, fair, container):
    _, student, lobby_id, state = fair
    join(client, lobby_id, student)
    state["snapshot"] = snapshot(container, lobby_id)
    container.guard.poll_all()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    repository = SqlAlchemyLobbyRepository(sessionmaker(engine))
    repository.save(container.training_lobby.get_lobby(lobby_id))
    restored = repository.get(lobby_id)
    assert restored.fair_mode and restored.guard_actor_id == 2
    assert restored.guard_bindings["Ученик"]["device_id"] == "device-a"
    assert len(restored.guard_events) == 1


def test_competition_waits_for_confirmed_network_and_resumes_after_proof(client, fair, container):
    teacher, student, lobby_id, state = fair
    team_id = join(client, lobby_id, student)
    path = f"/api/v1/teams/{team_id}/slots/bot"
    body = {"actor_user_id": "Ученик", "code": "def move():\n    return None\n"}
    assert client.put(path, headers=challenge(client, path, student, body, "PUT"), json=body).status_code == 200
    lobby = container.training_lobby.get_lobby(lobby_id)
    bot = container.team_workspace.create_team(game_id=lobby.game_id, name="Бот", captain_user_id="bot:fair-test")
    container.team_workspace.update_slot_code(team_id=bot.team_id, actor_user_id="bot:fair-test", slot_key="bot", code="def move():\n    return None\n")
    container.training_lobby.join_team(lobby_id, bot.team_id, None)
    state["snapshot"] = snapshot(container, lobby_id)
    container.guard.poll_all()
    body = {"title": "Соревнование в учебной сети", "participant_selection": "all", "match_size": 2}
    path = f"/api/v1/lobbies/{lobby_id}/competitions/start"
    response = client.post(path, headers=teacher, json=body)
    assert response.status_code == 422 and "сеть" in response.json()["error"]["message"]
    # A fresh LAN proof restores eligibility, without silently restoring the queue.
    join(client, lobby_id, student)
    assert not container.training_lobby.get_lobby(lobby_id).teams[team_id].ready
    response = client.post(path, headers=teacher, json=body)
    assert response.status_code == 200, response.text


def test_migration_preserves_existing_lobbies_and_disables_mode_by_default():
    import importlib.util
    from pathlib import Path
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    spec = importlib.util.spec_from_file_location("fair_migration", Path(__file__).parents[1] / "alembic/versions/0021_lobby_fair_mode.py")
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE training_lobbies (lobby_id TEXT PRIMARY KEY, title TEXT NOT NULL)"))
        connection.execute(sa.text("INSERT INTO training_lobbies VALUES ('existing', 'Обычное лобби')"))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            row = connection.execute(sa.text("SELECT title, guard_json FROM training_lobbies")).one()
            assert row == ("Обычное лобби", "{}")
            migration.downgrade()
        assert connection.execute(sa.text("SELECT title FROM training_lobbies")).scalar_one() == "Обычное лобби"


def test_code_save_can_prove_all_fair_lobbies_for_the_same_team(client, fair, container):
    import json
    teacher, student, lobby_id, state = fair
    team_id = join(client, lobby_id, student)
    game_id = container.training_lobby.get_lobby(lobby_id).game_id
    second = client.post("/api/v1/lobbies", headers=teacher, json={"game_id": game_id, "title": "Второе лобби", "access": "public",
                          "fair_mode": True, "guard_room_id": "room-a"})
    assert second.status_code == 200
    assert join(client, second.json()["lobby_id"], student) == team_id
    path = f"/api/v1/teams/{team_id}/slots/bot"
    body = {"actor_user_id": "Ученик", "code": "def move():\n    return None\n"}
    response = client.put(path, headers=student, json=body)
    assert response.status_code == 428
    challenges = response.json()["detail"]["challenges"]
    assert len(challenges) == 2
    proofs = {item["lobby_id"]: {"ticket": item["ticket"], "proof_ids": [item["items"][0]["id"]]} for item in challenges}
    assert client.put(path, headers={**student, "X-Guard-Admissions": json.dumps(proofs)}, json=body).status_code == 200


def test_network_revocation_closes_open_sse_without_stream_exception(client, fair, monkeypatch):
    import training_lobby.api.router as lobby_router
    _, student, lobby_id, _ = fair
    join(client, lobby_id, student)
    original = lobby_router._ensure_lobby_detail_access
    calls = 0

    def check(**kwargs):
        nonlocal calls
        calls += 1
        if calls > 1:
            raise ForbiddenError("Сеть больше не подтверждена")
        return original(**kwargs)

    monkeypatch.setattr(lobby_router, "_ensure_lobby_detail_access", check)
    response = client.get(f"/api/v1/lobbies/{lobby_id}/stream?max_events=1", headers=student)
    assert response.status_code == 200
    assert "event: agp.terminal" in response.text and "guard_required" in response.text
