from __future__ import annotations


def test_game_docs_endpoint_returns_manifest_payload(client) -> None:
    games = client.get("/api/v1/games")
    assert games.status_code == 200
    maze = next(item for item in games.json() if item["slug"] == "maze_escape_v1")

    docs = client.get(f"/api/v1/games/{maze['game_id']}/docs")
    assert docs.status_code == 200
    payload = docs.json()
    assert payload["game_id"] == maze["game_id"]
    assert payload["slug"] == maze["slug"]
    assert payload["player_instruction"]
    assert payload["links"]
    assert payload["links"][0]["path"] == "player_guide_ru.md"
    assert "make_move" in payload["links"][0]["content"]


def test_public_game_docs_require_only_the_slug(client) -> None:
    guest = {"X-Test-No-Session": "1"}
    games = client.get("/api/v1/games").json()
    game = next(item for item in games if item["slug"] == "sleigh_chase_v1")
    private = f"/api/v1/games/{game['game_id']}"
    response = client.get("/api/v1/public/games/sleigh_chase_v1/docs", headers=guest)
    assert response.status_code == 200
    docs = client.get(f"{private}/docs").json()
    assert response.json() == {
        "title": game["title"],
        "slug": game["slug"],
        "player_instruction": docs["player_instruction"],
        "links": [link for link in docs["links"] if link["path"] != "README.md"],
    }
    assert "<!-- page elf -->" in response.json()["links"][0]["content"]
    assert client.get("/api/v1/public/games/missing/docs", headers=guest).status_code == 404
    for url in ("/api/v1/games", private, f"{private}/docs", f"{private}/templates", "/api/v1/lobbies"):
        assert client.get(url, headers=guest).status_code == 401


def test_embedded_games_have_player_docs(client) -> None:
    games = client.get("/api/v1/games")
    assert games.status_code == 200
    for game in games.json():
        docs = client.get(f"/api/v1/games/{game['game_id']}/docs")
        assert docs.status_code == 200
        payload = docs.json()
        assert payload["player_instruction"], game["slug"]
        assert payload["links"], game["slug"]
        assert payload["links"][0]["content"], game["slug"]


def test_grouped_single_task_catalog_endpoint(client) -> None:
    grouped = client.get("/api/v1/catalog/single-tasks/grouped")
    assert grouped.status_code == 200
    payload = grouped.json()
    assert isinstance(payload, list)
    if not payload:
        return
    first = payload[0]
    assert "learning_section" in first
    assert "items" in first
    assert all("difficulty" in item and "topics" in item for item in first["items"])
