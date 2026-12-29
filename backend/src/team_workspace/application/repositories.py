from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from team_workspace.domain.model import Team, TeamSnapshot


class TeamRepository(Protocol):
    def save(self, team: Team) -> None:
        ...

    def get(self, team_id: str) -> Team | None:
        ...

    def edit(self, team_id: str, change: Callable[[Team], None]) -> Team | None:
        """Read and update the same team within one critical section."""
        ...

    def team_names(self, ids: set[str]) -> dict[str, str]: ...

    def by_ids(self, team_ids: list[str]) -> dict[str, Team]: ...

    def list_by_game(self, game_id: str) -> list[Team]:
        ...

    def list_by_game_and_captain(self, game_id: str, captain_user_id: str) -> list[Team]:
        ...


class TeamSnapshotRepository(Protocol):
    def save(self, snapshot: TeamSnapshot) -> None:
        ...

    def get(self, snapshot_id: str) -> TeamSnapshot | None:
        ...

    def latest_for_team(self, team_id: str) -> TeamSnapshot | None:
        ...
