"""Only one team in a lobby can use a crest, including simultaneous selections."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import get_args

import pytest

from shared.kernel import InvariantViolationError
from training_lobby.domain.model import CrestId, Lobby, LobbyAccess, LobbyKind, LobbyTeamState


def _lobby():
    lobby = Lobby.create("game", "v1", "Teams", LobbyKind.TRAINING, LobbyAccess.PUBLIC, None, 50)
    lobby.roster = {"members": {}, "invites": {}}
    return lobby


def test_legacy_teams_and_overflow_shields_are_distinct():
    # The reordered team ids have the same default offset.
    def restore(ids):
        lobby = _lobby()
        lobby.teams = {tid: LobbyTeamState(team_id=tid) for tid in ids}
        lobby.teams["reserved"] = LobbyTeamState(team_id="reserved", crest="stag")
        lobby.__post_init__()
        return {key: team.crest for key, team in lobby.teams.items()}

    assert restore(["abc", "cab"]) == restore(["cab", "abc"])
    assert len(set(restore(["abc", "cab"]).values())) == 3
    lobby = _lobby()
    symbols = get_args(CrestId)
    for i in range(len(symbols) + 2):
        lobby.join_team(str(i))
    assert {s.crest for s in lobby.teams.values()} == {*symbols, "shield-1", "shield-2"}
    numbered = str(len(symbols))
    with pytest.raises(InvariantViolationError, match="занят"):
        lobby.set_crest(numbered, "stag")
    lobby.leave_team(next(tid for tid, s in lobby.teams.items() if s.crest == "stag"))
    lobby.set_crest(numbered, "stag")
    lobby.join_team("extra")
    assert lobby.teams["extra"].crest == "shield-1"
    other = _lobby()
    other.join_team("other")
    other.set_crest("other", "stag")
    assert other.teams["other"].crest == "stag"


@pytest.mark.parametrize("action", ["create", "crest"])
def test_two_captains_pick_one_symbol_at_the_same_time(action, client, container, teacher_headers):
    game = next(g for g in container.game_catalog.list_games() if g.slug == "enchanted_forest_v1")
    created = client.post(
        "/api/v1/lobbies",
        headers=teacher_headers,
        json=dict(game_id=game.game_id, title="Гербы", access="public", max_teams=5, kind="training"),
    )
    assert created.status_code == 200, created.text
    url = "/api/v1/lobbies/" + created.json()["lobby_id"]
    sessions = []
    for i, initial in enumerate(("oak", "sun")):
        login = client.post("/api/v1/auth/dev-login", json=dict(nickname=f"captain{i}", role="student"))
        headers = {"X-Session-Id": login.json()["session_id"]}
        sessions.append(headers)
        assert client.post(url + "/join", headers=headers, json={}).status_code == 200
        if action == "crest":
            data = dict(action="create", name=f"Team {i}", crest=initial)
            assert client.post(url + "/roster", headers=headers, json=data).status_code == 200

    ready = Barrier(2, timeout=5)

    def choose(i):
        ready.wait()
        data = dict(action=action, name=f"Team {i}", crest="stag")
        return client.post(url + "/roster", headers=sessions[i], json=data)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(choose, range(2)))
    success = [r.status_code == 200 for r in responses]
    assert sum(success) == 1
    rejected = responses[success.index(False)]
    assert 400 <= rejected.status_code < 500 and "занят" in rejected.text
    teams = client.get(url + "/roster", headers=teacher_headers).json()["teams"]
    assert sum(t["crest"] == "stag" for t in teams) == 1
    assert len(teams) == (1 if action == "create" else 2)
    if action == "crest":
        assert {team["crest"] for team in teams} == {"stag", ("oak", "sun")[success.index(False)]}
