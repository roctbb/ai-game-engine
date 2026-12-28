from __future__ import annotations

from typing import Protocol

from competition.domain.model import Competition


class CompetitionRepository(Protocol):
    def save(self, competition: Competition) -> None:
        ...

    def get(self, competition_id: str) -> Competition | None:
        ...

    def list(self) -> list[Competition]:
        ...

    def competition_labels(self, ids: set[str]) -> dict[str, tuple[str, str | None]]: ...

    def list_hosted(self, competition_ids: set[str]) -> list[Competition]:
        ...

    def list_by_lobby(self, lobby_id: str) -> list[Competition]:
        ...
