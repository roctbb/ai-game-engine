from __future__ import annotations

from itertools import count

from training_lobby.domain.model import Lobby


class InMemoryLobbyRepository:
    def __init__(self, teams) -> None:
        self.teams = teams
        self._items: dict[str, Lobby] = {}
        self._drafts = {}
        self._publications = {}
        self._ids = count(1)

    def save_roster(self, lobby, team=None):
        self.save(lobby)
        if team:
            self.teams.save(team)

    def editor_drafts(self, lobby_id, subjects):
        revisions = self.draft_revisions(lobby_id)
        return revisions, {key: self.draft(lobby_id, *key) for key in revisions if key[0] in subjects}

    def publications(self, scope):
        return [
            dict(id=pid, revision=row["revision"], origin=row["origin"], recorded_at=row["recorded_at"])
            for pid, row in reversed(self._publications.copy().items())
            if scope.items() <= row.items()
        ]

    def publication(self, scope, publication_id):
        row = self._publications.get(publication_id)
        if row and scope.items() <= row.items():
            return dict(revision=row["revision"], code=row["code"])
        return None

    def save_edits(self, lobby, teams, drafts, publications):
        for row in publications:
            self._publications[next(self._ids)] = row
        for (uid, role, slot), (_, revision, code) in drafts.items():
            self.save_draft(lobby.lobby_id, uid, role, revision, code, slot)
        for team in teams:
            self.save_roster(lobby, team)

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

    def lobby_titles(self, ids: set[str]) -> dict[str, str]:
        return {key: item.title for key in ids if (item := self._items.get(key))}

    def list(self) -> list[Lobby]:
        return sorted(self._items.values(), key=lambda lobby: lobby.created_at, reverse=True)

    def delete(self, lobby_id: str) -> None:
        self._items.pop(lobby_id, None)
        self._publications = {k: v for k, v in self._publications.items() if v["lobby_id"] != lobby_id}
        self._drafts = {k:v for k,v in self._drafts.items() if k[0] != lobby_id}
