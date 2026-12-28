from __future__ import annotations


def _find_game_id(client, slug: str) -> str:
    games = client.get("/api/v1/games").json()
    return next(item["game_id"] for item in games if item["slug"] == slug)


def _auth_headers(client, nickname: str, role: str = "student") -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/dev-login",
        json={"nickname": nickname, "role": role},
    )
    assert response.status_code == 200
    return {"X-Session-Id": response.json()["session_id"]}


def test_get_game_templates_for_script_based_game(client) -> None:
    game_id = _find_game_id(client, "maze_escape_v1")
    response = client.get(f"/api/v1/games/{game_id}/templates")
    assert response.status_code == 200
    payload = response.json()

    assert payload["code_api_mode"] == "script_based"
    assert payload["templates"][0]["slot_key"] == "agent"
    assert "def make_move(x, y, maze):" in payload["templates"][0]["code"]
    pathfinder = next(item for item in payload["demo_strategies"] if item["strategy_id"] == "pathfinder")
    assert pathfinder["slot_key"] == "agent"
    assert "BFS" in pathfinder["title"]
    assert "def make_move(x, y, maze):" in pathfinder["code"]


def test_get_game_templates_hides_demo_strategies_from_students(client) -> None:
    game_id = _find_game_id(client, "maze_escape_v1")
    student_headers = _auth_headers(client, "templates-student")
    response = client.get(f"/api/v1/games/{game_id}/templates", headers=student_headers)
    assert response.status_code == 200
    payload = response.json()

    assert payload["templates"]
    assert payload["demo_strategies"] == []


def test_get_game_templates_returns_demo_strategies_to_teacher(client, teacher_headers) -> None:
    game_id = _find_game_id(client, "maze_escape_v1")
    response = client.get(f"/api/v1/games/{game_id}/templates", headers=teacher_headers)
    assert response.status_code == 200
    payload = response.json()

    assert payload["demo_strategies"]
    assert "code" in payload["demo_strategies"][0]


def test_get_game_templates_uses_slot_specific_stub_for_defender(client) -> None:
    game_id = _find_game_id(client, "tower_defense_v1")
    response = client.get(f"/api/v1/games/{game_id}/templates")
    assert response.status_code == 200
    payload = response.json()

    defender_template = next(item for item in payload["templates"] if item["slot_key"] == "defender")
    assert "def place_tower(state):" in defender_template["code"]
    assert "return 0" in defender_template["code"]


def test_get_game_templates_for_turn_based_game(client) -> None:
    game_id = _find_game_id(client, "ttt_connect5_v1")
    response = client.get(f"/api/v1/games/{game_id}/templates")
    assert response.status_code == 200
    payload = response.json()

    assert payload["code_api_mode"] == "turn_based"
    bot_template = next(item for item in payload["templates"] if item["slot_key"] == "bot")
    assert "def make_choice(field, role):" in bot_template["code"]
    demo = next(item for item in payload["demo_strategies"] if item["slot_key"] == "bot")
    assert demo["strategy_id"] == "balanced_connect4"
    assert "find_winning_move" in demo["code"]


def test_student_reads_connect4_rules_without_access_to_demo_source(client) -> None:
    game_id = _find_game_id(client, "ttt_connect5_v1")
    session = client.post("/api/v1/auth/dev-login", json={
        "nickname": "connect4-docs-student", "role": "student",
    }).json()
    headers = {"X-Session-Id": session["session_id"]}
    response = client.get(f"/api/v1/games/{game_id}/docs", headers=headers)
    assert response.status_code == 200
    guide = next(link["content"] for link in response.json()["links"]
                 if link["title"] == "Руководство игрока")
    assert "поле 5×5" in guide and "четыре своих знака подряд" in guide
    assert "диагонали со смещением" in guide
    assert client.get(f"/api/v1/games/{game_id}/templates", headers=headers).json()["demo_strategies"] == []


def test_get_game_templates_fallbacks_for_api_created_game_without_manifest(client, teacher_headers) -> None:
    created = client.post(
        "/api/v1/games",
        json={
            "slug": "api_only_templates_game",
            "title": "API Only Templates Game",
            "mode": "small_match",
            "semver": "1.0.0",
            "required_slots": [
                {"key": "bot", "title": "Bot", "required": True},
            ],
        },
        headers=teacher_headers,
    )
    assert created.status_code == 200
    game = created.json()

    response = client.get(f"/api/v1/games/{game['game_id']}/templates")
    assert response.status_code == 200
    payload = response.json()
    assert payload["code_api_mode"] == "turn_based"
    assert payload["player_instruction"] is None
    assert [item["slot_key"] for item in payload["templates"]] == ["bot"]
    assert payload["demo_strategies"] == []


def test_get_game_templates_use_active_version_slots(client, teacher_headers) -> None:
    created = client.post(
        "/api/v1/games",
        json={
            "slug": "active_version_templates_game",
            "title": "Active Version Templates Game",
            "mode": "small_match",
            "semver": "1.0.0",
            "required_slots": [
                {"key": "bot", "title": "Bot", "required": True},
            ],
        },
        headers=teacher_headers,
    )
    assert created.status_code == 200
    game = created.json()

    added = client.post(
        f"/api/v1/games/{game['game_id']}/versions",
        json={
            "semver": "1.1.0",
            "required_slots": [
                {"key": "captain", "title": "Captain", "required": True},
                {"key": "support", "title": "Support", "required": False},
            ],
        },
        headers=teacher_headers,
    )
    assert added.status_code == 200
    new_version = next(item for item in added.json()["versions"] if item["semver"] == "1.1.0")

    activated = client.post(
        f"/api/v1/games/{game['game_id']}/activate",
        json={"version_id": new_version["version_id"]},
        headers=teacher_headers,
    )
    assert activated.status_code == 200

    response = client.get(f"/api/v1/games/{game['game_id']}/templates")
    assert response.status_code == 200
    slots = [item["slot_key"] for item in response.json()["templates"]]
    assert slots == ["captain", "support"]


def test_every_bundled_slot_matches_the_player_instruction(client) -> None:
    import ast
    import re
    from pathlib import Path

    from game_catalog.infrastructure.manifest_loader import load_game_manifest

    game_ids = {game["slug"]: game["game_id"] for game in client.get("/api/v1/games").json()}
    for path in sorted((Path(__file__).resolve().parents[2] / "games").glob("*/manifest.yaml")):
        manifest = load_game_manifest(path)
        response = client.get(f"/api/v1/games/{game_ids[manifest.id]}/templates")
        assert response.status_code == 200
        payload = response.json()
        instruction = re.sub(r"\s+", "", payload["player_instruction"])
        slots = {slot["slot_key"]: slot for slot in payload["templates"]}
        for slot in manifest.slots:
            template = slots[slot.key]
            assert template["title"] == slot.title
            calls = {
                f"{node.name}({','.join(arg.arg for arg in node.args.args)})"
                for node in ast.parse(template["code"]).body if isinstance(node, ast.FunctionDef)
            }
            assert any(call in instruction for call in calls), (manifest.id, slot.key, calls)
