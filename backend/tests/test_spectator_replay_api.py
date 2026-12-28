from spectator_replay.application.service import ListReplaysQuery


def _student_headers(client, nickname: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/dev-login",
        json={"nickname": nickname, "role": "student"},
    )
    assert response.status_code == 200
    return {"X-Session-Id": response.json()["session_id"]}


def _create_single_task_run(client, *, requested_by: str = "captain-replay") -> tuple[dict, dict]:
    games = client.get("/api/v1/games").json()
    game = next(item for item in games if item["slug"] == "maze_escape_v1")

    team = client.post(
        "/api/v1/teams",
        json={
            "game_id": game["game_id"],
            "name": f"Replay Team {requested_by}",
            "captain_user_id": requested_by,
        },
    ).json()
    run = client.post(
        "/api/v1/runs",
        json={
            "team_id": team["team_id"],
            "game_id": game["game_id"],
            "requested_by": requested_by,
            "run_kind": "single_task",
        },
    ).json()
    update_slot_response = client.put(
        f"/api/v1/teams/{team['team_id']}/slots/agent",
        json={"actor_user_id": requested_by, "code": "def make_move(state):\n    return 'right'\n"},
    )
    assert update_slot_response.status_code == 200, update_slot_response.json()
    queued_response = client.post(f"/api/v1/runs/{run['run_id']}/queue")
    assert queued_response.status_code == 200, queued_response.json()
    queued = queued_response.json()
    return game, queued


def test_replay_created_for_finished_run_and_available_via_api(client) -> None:
    game, run = _create_single_task_run(client, requested_by="captain-replay-finished")

    finish_response = client.post(
        f"/api/v1/internal/runs/{run['run_id']}/finished",
        json={
            "payload": {
                "status": "finished",
                "metrics": {"duration_ms": 42},
                "frames": [{"tick": 1, "phase": "running", "frame": {"x": 1}}],
                "events": [{"type": "move", "payload": {"dx": 1}}],
            }
        },
    )
    assert finish_response.status_code == 200

    replay_response = client.get(f"/api/v1/replays/runs/{run['run_id']}")
    assert replay_response.status_code == 200
    replay = replay_response.json()
    assert replay["run_id"] == run["run_id"]
    assert replay["status"] == "finished"
    assert replay["run_kind"] == "single_task"
    assert replay["summary"]["metrics"]["duration_ms"] == 42
    assert replay["frames"][0]["tick"] == 1
    assert replay["events"][0]["type"] == "move"

    captain_replay = client.get(
        f"/api/v1/replays/runs/{run['run_id']}",
        headers=_student_headers(client, "captain-replay-finished"),
    )
    assert captain_replay.status_code == 200

    anonymous_replay = client.get(
        f"/api/v1/replays/runs/{run['run_id']}",
        headers={"X-Test-No-Session": "1"},
    )
    assert anonymous_replay.status_code == 401

    unrelated_replay = client.get(
        f"/api/v1/replays/runs/{run['run_id']}",
        headers=_student_headers(client, "unrelated-replay"),
    )
    assert unrelated_replay.status_code == 403

    listing = client.get(f"/api/v1/replays?game_id={game['game_id']}&run_kind=single_task")
    assert listing.status_code == 200
    items = listing.json()
    assert any(item["run_id"] == run["run_id"] for item in items)
    listed_replay = next(item for item in items if item["run_id"] == run["run_id"])
    assert listed_replay["frames"] == []
    assert listed_replay["events"] == []
    assert listed_replay["summary"]["frame_count"] == len(replay["frames"]) == 1
    assert listed_replay["summary"]["event_count"] == len(replay["events"]) == 1
    assert listed_replay["summary"]["participant_names"] == ["captain-replay-finished"]
    assert "participant_names" not in replay["summary"]
    assert listed_replay["summary"]["metrics"]["duration_ms"] == 42

    student_listing = client.get(
        f"/api/v1/replays?game_id={game['game_id']}&run_kind=single_task",
        headers=_student_headers(client, "captain-replay-finished"),
    )
    assert student_listing.status_code == 403


def test_replay_not_created_for_failed_run(client) -> None:
    _, run = _create_single_task_run(client, requested_by="captain-replay-failed")

    fail_response = client.post(
        f"/api/v1/internal/runs/{run['run_id']}/failed",
        json={"message": "engine crashed"},
    )
    assert fail_response.status_code == 200

    replay_response = client.get(f"/api/v1/replays/runs/{run['run_id']}")
    assert replay_response.status_code == 404


def test_finished_run_is_watchable_before_replay_record_is_saved(client, container, monkeypatch):
    _, run = _create_single_task_run(client, requested_by="captain-replay-pending")
    record_run = container.spectator_replay.record_run
    observed = []
    frames = [{"tick": 0, "frame": {"x": 0}}, {"tick": 1, "frame": {"x": 1}}]

    def read_during_completion(finished_run):
        response = client.get(f"/api/v1/replays/runs/{finished_run.run_id}")
        observed.append(response.status_code)
        assert response.status_code == 200, response.text
        assert response.json()["frames"] == frames
        # Reading the pending replay must not create a competing database record.
        assert container.spectator_replay.list_replays(ListReplaysQuery()) == []
        record_run(finished_run)

    monkeypatch.setattr(container.spectator_replay, "record_run", read_during_completion)
    response = client.post(f"/api/v1/internal/runs/{run['run_id']}/finished", json={
        "payload": {"status": "finished", "frames": frames, "metrics": {}},
    })
    assert response.status_code == 200, response.text
    assert observed == [200]
    summary = client.get("/api/v1/replays").json()[0]["summary"]
    assert summary["event_count"] == 0
    assert summary["frame_count"] == len(frames)
