from __future__ import annotations

from typing import Protocol
from execution.domain.model import Run
from team_workspace.domain.model import Team, TeamSnapshot

from training_lobby.domain.model import Lobby


class DuelQueue(Protocol):
    """Durable hand-off to a separate matchmaking process."""

    def active(self, lobby_id: str) -> list[Run]: ...

    def enqueue(self, bot: Team | None, snapshots: list[TeamSnapshot], runs: list[Run]) -> None: ...


class LobbyRepository(Protocol):
    def save_roster(self, lobby: Lobby, team: Team | None = None) -> None: ...

    def editor_drafts(self, lobby_id: str, subjects: set[str]) -> tuple[dict, dict]: ...

    def save_edits(self, lobby: Lobby, teams, drafts: dict) -> None: ...

    def draft_revisions(self, lobby_id: str) -> dict[tuple[str, str, str], int]: ...

    def draft(self, lobby_id: str, subject: str, character: str, slot_key: str = "") -> tuple[int, str]: ...

    def save_draft(self, lobby_id: str, subject: str, character: str, revision: int, code: str, slot_key: str = "") -> None: ...

    def save(self, lobby: Lobby) -> None:
        ...

    def get(self, lobby_id: str) -> Lobby | None:
        ...

    def list(self) -> list[Lobby]:
        ...

    def delete(self, lobby_id: str) -> None:
        ...
