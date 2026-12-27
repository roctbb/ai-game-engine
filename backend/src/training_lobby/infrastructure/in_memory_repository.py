from __future__ import annotations

from training_lobby.domain.model import Lobby


class InMemoryLobbyRepository:
    def __init__(self, teams) -> None:
        self.teams = teams
        self._items: dict[str, Lobby] = {}
        self._drafts = {}

    def save_roster(self, lobby, team=None):
        self.save(lobby)
        if team:
            self.teams.save(team)

    def draft_revisions(self, lobby_id):
        return {(uid, role, slot): revision for (lid, uid, role, slot), (revision, _) in self._drafts.items() if lid == lobby_id}

    def draft(self, lobby_id, subject, character, slot_key=""):
        return self._drafts.get((lobby_id, subject, character, slot_key), (0, ""))

    def save_draft(self, lobby_id, subject, character, revision, code, slot_key=""):
        self._drafts[lobby_id, subject, character, slot_key] = (revision, code)

    def save(self, lobby: Lobby) -> None:
        self._items[lobby.lobby_id] = lobby

    def get(self, lobby_id: str) -> Lobby | None:
        return self._items.get(lobby_id)

    def list(self) -> list[Lobby]:
        return sorted(self._items.values(), key=lambda lobby: lobby.created_at, reverse=True)

    def delete(self, lobby_id: str) -> None:
        self._items.pop(lobby_id, None)
        self._drafts = {k:v for k,v in self._drafts.items() if k[0] != lobby_id}
