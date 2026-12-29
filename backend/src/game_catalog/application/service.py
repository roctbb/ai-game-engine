from __future__ import annotations

from dataclasses import dataclass, field, replace

from game_catalog.application.repositories import GameRepository
from game_catalog.domain.features import GameFeatures
from game_catalog.domain.model import (
    Game,
    GameMode,
    GameVersion,
    SlotDefinition,
    evaluate_slot_schema_compatibility,
)
from shared.kernel import ConflictError, InvariantViolationError, NotFoundError


@dataclass(slots=True)
class RegisterGameInput:
    slug: str
    title: str
    mode: GameMode
    semver: str
    required_slots: tuple[SlotDefinition, ...]
    team_play: dict | None = None
    required_worker_labels: dict[str, str] = field(default_factory=dict)
    description: str | None = None
    difficulty: str | None = None
    learning_section: str | None = None
    topics: tuple[str, ...] = ()
    min_players_per_match: int | None = None
    max_players_per_match: int | None = None


class GameCatalogService:
    def __init__(self, repository: GameRepository, *, retired: frozenset[str] = frozenset(),
                 features: dict[str, GameFeatures] | None = None) -> None:
        self._repository = repository
        self._retired = retired
        self._features = dict(features or {})

    def is_retired(self, slug: str) -> bool:
        return slug in self._retired

    def features_for(self, slug: str) -> GameFeatures:
        return self._features.get(slug) or GameFeatures()

    def presentations(self) -> dict[str, dict[str, object]]:
        return {slug: features.presentation() for slug, features in self._features.items() if not self.is_retired(slug)}

    def register_game(self, data: RegisterGameInput) -> Game:
        if self._repository.get_by_slug(data.slug) is not None:
            raise ConflictError(f"Игра со slug={data.slug} уже зарегистрирована")

        game = Game.create(
            slug=data.slug,
            title=data.title,
            mode=data.mode,
            description=data.description,
            difficulty=data.difficulty,
            learning_section=data.learning_section,
            topics=data.topics,
            min_players_per_match=data.min_players_per_match,
            max_players_per_match=data.max_players_per_match,
        )
        game.add_version(
            semver=data.semver,
            required_slots=data.required_slots,
            required_worker_labels=data.required_worker_labels,
            team_play=data.team_play,
        )
        self._repository.save(game)
        return game

    def update_catalog_metadata(
        self,
        game_id: str,
        *,
        description: str | None,
        difficulty: str | None,
        learning_section: str | None,
        topics: tuple[str, ...],
    ) -> Game:
        game = self._get_game(game_id)
        game.description = description.strip() if description is not None and description.strip() else None
        game.difficulty = difficulty.strip().lower() if difficulty is not None and difficulty.strip() else None
        game.learning_section = learning_section.strip() if learning_section is not None and learning_section.strip() else None
        game.topics = tuple(topic.strip() for topic in topics if topic.strip())
        self._repository.save(game)
        return game

    def update_game(
        self,
        game_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        difficulty: str | None = None,
        learning_section: str | None = None,
        topics: tuple[str, ...] | None = None,
        min_players_per_match: int | None = None,
        max_players_per_match: int | None = None,
    ) -> Game:
        game = self._get_game(game_id)
        if title is not None:
            normalized_title = title.strip()
            if not normalized_title:
                raise InvariantViolationError("title не может быть пустым")
            game.title = normalized_title

        if description is not None:
            game.description = description.strip() if description.strip() else None
        if difficulty is not None:
            game.difficulty = difficulty.strip().lower() if difficulty.strip() else None
        if learning_section is not None:
            game.learning_section = learning_section.strip() if learning_section.strip() else None
        if topics is not None:
            game.topics = tuple(topic.strip() for topic in topics if topic.strip())
        if min_players_per_match is not None or max_players_per_match is not None:
            game.set_match_player_bounds(
                min_players_per_match=(
                    min_players_per_match
                    if min_players_per_match is not None
                    else game.min_players_per_match
                ),
                max_players_per_match=(
                    max_players_per_match
                    if max_players_per_match is not None
                    else game.max_players_per_match
                ),
            )
        self._repository.save(game)
        return game

    def add_game_version(
        self,
        game_id: str,
        semver: str,
        required_slots: tuple[SlotDefinition, ...],
        required_worker_labels: dict[str, str] | None = None,
        team_play: dict | None = None,
    ) -> GameVersion:
        game = self._get_game(game_id)
        version = game.add_version(
            semver=semver,
            required_slots=required_slots,
            required_worker_labels=required_worker_labels,
            team_play=team_play,
        )
        self._repository.save(game)
        return version

    def activate_game_version(self, game_id: str, version_id: str) -> Game:
        game = self._get_game(game_id)
        game.activate_version(version_id)
        self._repository.save(game)
        return game

    def get_game(self, game_id: str) -> Game:
        return self._get_game(game_id)

    def get_game_by_slug(self, slug: str) -> Game | None:
        return self._repository.get_by_slug(slug)

    def sync_metadata_from_manifest(self, game_id: str, data: RegisterGameInput) -> Game:
        game = self._get_game(game_id)
        game.title = data.title
        game.description = data.description
        game.difficulty = data.difficulty
        game.learning_section = data.learning_section
        game.topics = data.topics
        game.mode = data.mode
        # Refresh labels, playback speed and optional tournament features for this game version.
        if data.team_play:
            labels = {item["key"]: item for item in data.team_play["character_types"]}
            for key, version in game.versions.items():
                if version.semver != data.semver or not version.team_play:
                    continue
                roles = []
                for item in version.team_play["character_types"]:
                    label = labels.get(item["key"], item)
                    roles.append({**item, "title": label["title"], "description": label["description"],
                                  "title_accusative": label.get("title_accusative")})
                config = {**version.team_play, "character_types": roles, "frame_ms": data.team_play["frame_ms"]}
                config["captain_fills_vacancies"] = data.team_play.get("captain_fills_vacancies", False)
                if {item["key"]: item.get("maximum") for item in roles} == {
                    key: item.get("maximum") for key, item in labels.items()
                }:
                    config["closed_lineups"] = data.team_play.get("closed_lineups")
                game.versions[key] = replace(version, team_play=config)
        game.set_match_player_bounds(
            min_players_per_match=data.min_players_per_match,
            max_players_per_match=data.max_players_per_match,
        )
        self._repository.save(game)
        return game

    def list_games(self) -> list[Game]:
        return [game for game in self._repository.list() if not self.is_retired(game.slug)]

    def get_version(self, game_id: str, version_id: str | None) -> GameVersion:
        game = self._get_game(game_id)
        if version_id is None:
            return game.active_version
        try:
            return game.versions[version_id]
        except KeyError as exc:
            raise NotFoundError(f"Версия {version_id} не найдена") from exc

    def assert_compatible_slot_schema(
        self, game_id: str, current_version_id: str, target_version_id: str
    ) -> None:
        current_version = self.get_version(game_id=game_id, version_id=current_version_id)
        target_version = self.get_version(game_id=game_id, version_id=target_version_id)
        compatible, reason = evaluate_slot_schema_compatibility(
            current_version=current_version,
            target_version=target_version,
        )
        if not compatible:
            detail = reason or "Несовместимая slot schema"
            raise ConflictError(f"GAME_SYNC_INCOMPATIBLE_SLOT_SCHEMA: {detail}")

    def _get_game(self, game_id: str) -> Game:
        game = self._repository.get(game_id)
        if game is None:
            raise NotFoundError(f"Игра {game_id} не найдена")
        return game
