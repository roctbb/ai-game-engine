def _auth_headers(client, nickname: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/dev-login",
        json={"nickname": nickname, "role": "student"},
    )
    assert response.status_code == 200
    return {"X-Session-Id": response.json()["session_id"]}


def _create_maze_team(client, captain_user_id: str, name: str) -> dict:
    headers = _auth_headers(client, captain_user_id)
    # Students receive this task by link rather than through the game catalog.
    games = client.get("/api/v1/games").json()
    game = next(item for item in games if item["slug"] == "maze_escape_v1")
    team = client.post(
        "/api/v1/teams",
        headers=headers,
        json={
            "game_id": game["game_id"],
            "name": name,
            "captain_user_id": captain_user_id,
        },
    ).json()
    team["_headers"] = headers
    return team


def test_workspace_endpoint_returns_slot_code_and_required_flag(client) -> None:
    team = _create_maze_team(
        client,
        captain_user_id="captain-workspace",
        name="Workspace API Team",
    )

    client.put(
        f"/api/v1/teams/{team['team_id']}/slots/agent",
        headers=team["_headers"],
        json={
            "actor_user_id": "captain-workspace",
            "code": "def make_move(state):\n    return 'right'\n",
        },
    )
    client.put(
        f"/api/v1/teams/{team['team_id']}/slots/legacy_slot",
        headers=team["_headers"],
        json={
            "actor_user_id": "captain-workspace",
            "code": "print('legacy')\n",
        },
    )

    workspace = client.get(f"/api/v1/teams/{team['team_id']}/workspace", headers=team["_headers"])
    assert workspace.status_code == 200
    payload = workspace.json()
    assert payload["team_id"] == team["team_id"]
    assert payload["game_id"] == team["game_id"]
    assert payload["captain_user_id"] == "captain-workspace"

    required_slot = next(item for item in payload["slot_states"] if item["slot_key"] == "agent")
    assert required_slot["required"] is True
    assert required_slot["state"] == "filled"
    assert required_slot["code"] == "def make_move(state):\n    return 'right'\n"
    assert required_slot["revision"] == 1

    incompatible_slot = next(item for item in payload["slot_states"] if item["slot_key"] == "legacy_slot")
    assert incompatible_slot["required"] is False
    assert incompatible_slot["state"] == "incompatible"
    assert incompatible_slot["code"] == "print('legacy')\n"
    assert incompatible_slot["revision"] == 1


def test_workspace_rejects_input_call_in_user_code(client) -> None:
    team = _create_maze_team(
        client,
        captain_user_id="captain-input-guard",
        name="Workspace Input Guard Team",
    )

    response = client.put(
        f"/api/v1/teams/{team['team_id']}/slots/agent",
        headers=team["_headers"],
        json={
            "actor_user_id": "captain-input-guard",
            "code": "name = input('who?')\nprint(name)\n",
        },
    )

    assert response.status_code == 422
    payload = response.json()
    assert payload["error"]["code"] == "invariant_violation"
    assert "input()" in payload["error"]["message"]


def test_workspace_rejects_builtins_input_alias_calls(client) -> None:
    team = _create_maze_team(
        client,
        captain_user_id="captain-builtins-input",
        name="Workspace Builtins Input Guard Team",
    )

    via_module = client.put(
        f"/api/v1/teams/{team['team_id']}/slots/agent",
        headers=team["_headers"],
        json={
            "actor_user_id": "captain-builtins-input",
            "code": "import builtins\nname = builtins.input('who?')\nprint(name)\n",
        },
    )
    assert via_module.status_code == 422
    assert via_module.json()["error"]["code"] == "invariant_violation"

    via_import_alias = client.put(
        f"/api/v1/teams/{team['team_id']}/slots/agent",
        headers=team["_headers"],
        json={
            "actor_user_id": "captain-builtins-input",
            "code": "from builtins import input as ask\nname = ask('who?')\nprint(name)\n",
        },
    )
    assert via_import_alias.status_code == 422
    assert via_import_alias.json()["error"]["code"] == "invariant_violation"

    via_dynamic_import = client.put(
        f"/api/v1/teams/{team['team_id']}/slots/agent",
        headers=team["_headers"],
        json={
            "actor_user_id": "captain-builtins-input",
            "code": "name = __import__('builtins').input('who?')\nprint(name)\n",
        },
    )
    assert via_dynamic_import.status_code == 422
    assert via_dynamic_import.json()["error"]["code"] == "invariant_violation"


def test_workspace_allows_literal_input_text_in_invalid_code(client) -> None:
    team = _create_maze_team(
        client,
        captain_user_id="captain-input-literal",
        name="Workspace Input Literal Team",
    )

    response = client.put(
        f"/api/v1/teams/{team['team_id']}/slots/agent",
        headers=team["_headers"],
        json={
            "actor_user_id": "captain-input-literal",
            "code": "def broken()\n    return 'right'  # input(\n",
        },
    )

    assert response.status_code == 200, response.json()

    workspace = client.get(f"/api/v1/teams/{team['team_id']}/workspace", headers=team["_headers"])
    assert workspace.status_code == 200, workspace.json()
    slot = next(item for item in workspace.json()["slot_states"] if item["slot_key"] == "agent")
    assert slot["state"] == "filled"
    assert slot["revision"] == 1


def test_stale_tab_cannot_overwrite_a_workspace_slot(client):
    owner = "captain-tabs"
    team = _create_maze_team(client, captain_user_id=owner, name="Revision check")
    path = f"/api/v1/teams/{team['team_id']}"
    headers = team["_headers"]

    def put(code, revision):
        return client.put(f"{path}/slots/agent", headers=headers, json={
            "actor_user_id": owner, "code": code, "expected_revision": revision,
        })

    assert put("print(1)", 0).is_success
    assert put("print(2)", 1).is_success
    failed = put("print(3)", 1)
    assert not failed.is_success
    assert failed.json()["error"]["code"] == "stale_draft"
    workspace = client.get(f"{path}/workspace", headers=headers).json()
    assert workspace["slot_states"][0]["code"] == "print(2)\n"
    assert put("print(3)", 2).is_success
