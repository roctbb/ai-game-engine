import json


def _extract_data_lines(payload: str) -> list[dict]:
    items: list[dict] = []
    for line in payload.splitlines():
        if not line.startswith("data: "):
            continue
        items.append(json.loads(line.replace("data: ", "")))
    return items


def _first_non_single_game(client) -> dict:
    games = client.get("/api/v1/games").json()
    return next(item for item in games if item["mode"] != "single_task")


def test_lobby_stream_emits_lobby_event(client, teacher_headers) -> None:
    game = _first_non_single_game(client)
    lobby = client.post(
        "/api/v1/lobbies",
        json={
            "game_id": game["game_id"],
            "title": "Stream Lobby",
            "kind": "training",
            "access": "public",
            "max_teams": 8,
        },
        headers=teacher_headers,
    ).json()

    with client.stream(
        "GET",
        f"/api/v1/lobbies/{lobby['lobby_id']}/stream?poll_interval_ms=10&max_events=1",
        headers=teacher_headers,
    ) as response:
        assert response.status_code == 200
        payload = "".join(response.iter_text())

    assert "event: agp.update" in payload
    data_items = _extract_data_lines(payload)
    assert data_items
    first = data_items[0]
    assert first["channel"] == "lobby"
    assert first["entity_id"] == lobby["lobby_id"]
    assert first["kind"] == "snapshot"
    assert first["status"] == "open"


def _create_public_lobby(client, headers, title: str) -> str:
    response = client.post(
        "/api/v1/lobbies",
        headers=headers,
        json={"game_id": _first_non_single_game(client)["game_id"], "title": title, "access": "public"},
    )
    assert response.status_code == 200
    return response.json()["lobby_id"]


def test_deleted_lobby_ends_open_stream(client, teacher_headers, container, monkeypatch) -> None:
    lobby_id = _create_public_lobby(client, teacher_headers, "Open stream")
    service = container.training_lobby
    mark_online = service.mark_viewer_online

    def delete_after_open(**kwargs):
        mark_online(**kwargs)
        service.delete_lobby(lobby_id=lobby_id)

    monkeypatch.setattr(service, "mark_viewer_online", delete_after_open)
    response = client.get(f"/api/v1/lobbies/{lobby_id}/stream?max_events=1", headers=teacher_headers)
    assert response.status_code == 200
    assert "event: agp.terminal" in response.text
    [terminal] = _extract_data_lines(response.text)
    assert (terminal["channel"], terminal["entity_id"], terminal["status"]) == ("lobby", lobby_id, "deleted")


def test_deleted_lobby_does_not_break_catalog_snapshot(client, teacher_headers, container, monkeypatch) -> None:
    removed = _create_public_lobby(client, teacher_headers, "Removed")
    kept = _create_public_lobby(client, teacher_headers, "Remaining")
    service = container.training_lobby
    snapshot = service.list_lobbies()
    service.delete_lobby(lobby_id=removed)
    monkeypatch.setattr(service, "list_lobbies", lambda: snapshot)
    items = client.get("/api/v1/lobbies", headers=teacher_headers).json()
    stream = client.get("/api/v1/lobbies/stream?max_events=1", headers=teacher_headers)
    for data in (items, _extract_data_lines(stream.text)[0]["payload"]["items"]):
        ids = {item["lobby_id"] for item in data}
        assert kept in ids and removed not in ids


def test_lobbies_stream_emits_lobby_collection_event(client, teacher_headers) -> None:
    game = _first_non_single_game(client)
    lobby = client.post(
        "/api/v1/lobbies",
        json={
            "game_id": game["game_id"],
            "title": "Stream Lobby Collection",
            "kind": "training",
            "access": "public",
            "max_teams": 8,
        },
        headers=teacher_headers,
    ).json()

    with client.stream(
        "GET",
        "/api/v1/lobbies/stream?poll_interval_ms=10&max_events=1",
        headers=teacher_headers,
    ) as response:
        assert response.status_code == 200
        payload = "".join(response.iter_text())

    assert "event: agp.update" in payload
    data_items = _extract_data_lines(payload)
    assert data_items
    first = data_items[0]
    assert first["channel"] == "lobbies"
    assert first["entity_id"] == "collection"
    assert first["kind"] == "snapshot"
    assert any(item["lobby_id"] == lobby["lobby_id"] for item in first["payload"]["items"])


def test_competition_stream_emits_competition_event(client, teacher_headers) -> None:
    game = _first_non_single_game(client)
    competition = client.post(
        "/api/v1/competitions",
        json={
            "game_id": game["game_id"],
            "title": "Stream Competition",
            "format": "single_elimination",
            "tie_break_policy": "manual",
            "advancement_top_k": 1,
            "match_size": 2,
        },
        headers=teacher_headers,
    ).json()

    with client.stream(
        "GET",
        f"/api/v1/competitions/{competition['competition_id']}/stream?poll_interval_ms=10&max_events=1",
        headers=teacher_headers,
    ) as response:
        assert response.status_code == 200
        payload = "".join(response.iter_text())

    assert "event: agp.update" in payload
    data_items = _extract_data_lines(payload)
    assert data_items
    first = data_items[0]
    assert first["channel"] == "competition"
    assert first["entity_id"] == competition["competition_id"]
    assert first["kind"] == "snapshot"
    assert first["status"] == "draft"
