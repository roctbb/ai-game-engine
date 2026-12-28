from __future__ import annotations

from competition.domain.model import Competition, CompetitionPresentationMode


class InMemoryCompetitionRepository:
    def __init__(self) -> None:
        self._items: dict[str, Competition] = {}

    def save(self, competition: Competition) -> None:
        self._items[competition.competition_id] = competition

    def get(self, competition_id: str) -> Competition | None:
        return self._items.get(competition_id)

    def list(self) -> list[Competition]:
        return sorted(self._items.values(), key=lambda item: item.created_at, reverse=True)

    def competition_labels(self, ids: set[str]) -> dict[str, tuple[str, str | None]]:
        return {key: (item.title, item.lobby_id) for key in ids if (item := self._items.get(key))}

    def list_hosted(self, competition_ids: set[str]) -> list[Competition]:
        return [
            item for cid in competition_ids
            if (item := self._items.get(cid)) and item.presentation_mode is CompetitionPresentationMode.HOSTED
        ]

    def list_by_lobby(self, lobby_id: str) -> list[Competition]:
        return [
            item
            for item in self.list()
            if item.lobby_id == lobby_id
        ]
