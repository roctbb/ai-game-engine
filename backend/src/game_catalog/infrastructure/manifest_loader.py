from __future__ import annotations

import ast
import builtins
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from game_catalog.application.service import RegisterGameInput
from game_catalog.domain.features import GameFeatures
from game_catalog.domain.model import GameMode, SlotDefinition
from game_catalog.infrastructure.slot_templates import build_slot_template_code
from shared.kernel import InvariantViolationError


class ManifestSlot(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=120)
    required: bool = True
    function: str | None = Field(default=None, pattern=r"^[a-zA-Z_]\w*$")
    arity: int | None = Field(default=None, ge=0)


class ManifestDemoStrategy(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    slot_key: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=120)
    language: Literal["python"] = "python"
    path: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=500)


class CharacterType(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    title: str = Field(min_length=1, max_length=80)
    title_accusative: str | None = Field(default=None, min_length=1, max_length=80)
    description: str = Field(max_length=400)
    maximum: int | None = Field(default=None, ge=1)


class ClosedLineups(BaseModel):
    model_config = ConfigDict(extra="forbid")
    initiative: str = Field(min_length=1, max_length=240)


class TeamPlay(BaseModel):
    captain_fills_vacancies: bool = False
    closed_lineups: ClosedLineups | None = None
    model_config = ConfigDict(extra="forbid")
    function: str = Field(default="make_move", pattern=r"^[a-zA-Z_][a-zA-Z0-9_]*$")
    character_types: list[CharacterType] = Field(min_length=1)
    demo_lineup: list[str]
    frame_ms: int = Field(default=500, ge=80, le=2000)


class GameManifest(BaseModel):
    features: GameFeatures = Field(default_factory=GameFeatures, exclude=True)
    team_play: TeamPlay | None = None
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=2, max_length=255)
    game_mode: GameMode
    semver: str = Field(min_length=1, max_length=32)
    code_api_mode: Literal["turn_based", "script_based"]
    engine_entrypoint: str = Field(min_length=1, max_length=255)
    slots: tuple[ManifestSlot, ...] = Field(min_length=1)
    renderer_entrypoint: str | None = Field(default=None, max_length=255)
    player_instruction: str | None = Field(default=None, max_length=1024)
    description: str | None = Field(default=None, max_length=2000)
    difficulty: str | None = Field(default=None, max_length=32)
    learning_section: str | None = Field(default=None, max_length=80)
    topics: tuple[str, ...] = ()
    min_players_per_match: int | None = Field(default=None, ge=2, le=64)
    max_players_per_match: int | None = Field(default=None, ge=2, le=64)
    required_worker_labels: dict[str, str] = Field(default_factory=dict)
    demo_strategies: tuple[ManifestDemoStrategy, ...] = ()

    @model_validator(mode="before")
    @classmethod
    def ignore_legacy_publication_status(cls, value: object) -> object:
        # Existing game repositories may still include this obsolete field.
        if isinstance(value, dict):
            return {key: item for key, item in value.items() if key != "catalog_metadata_status"}
        return value

    @field_validator("slots")
    @classmethod
    def validate_unique_slot_keys(cls, slots: tuple[ManifestSlot, ...]) -> tuple[ManifestSlot, ...]:
        keys = [slot.key for slot in slots]
        if len(keys) != len(set(keys)):
            raise ValueError("slot keys must be unique")
        return slots

    @field_validator("topics")
    @classmethod
    def validate_topics(cls, topics: tuple[str, ...]) -> tuple[str, ...]:
        normalized = tuple(topic.strip() for topic in topics if topic.strip())
        if len(normalized) != len(set(normalized)):
            raise ValueError("topics must be unique")
        return normalized

    @field_validator("required_worker_labels")
    @classmethod
    def validate_required_worker_labels(cls, value: dict[str, str]) -> dict[str, str]:
        normalized: dict[str, str] = {}
        for key, raw in value.items():
            label_key = str(key).strip()
            label_value = str(raw).strip()
            if not label_key or not label_value:
                raise ValueError("required_worker_labels must contain non-empty key/value")
            normalized[label_key] = label_value
        return normalized

    @model_validator(mode="after")
    def validate_manifest(self) -> GameManifest:
        self._validate_match_player_bounds()
        if self.team_play:
            types = self.team_play.character_types
            keys = {item.key for item in types}
            lineup = self.team_play.demo_lineup
            if (self.normalized_game_mode != GameMode.MULTIPLAYER or len(types) != len(keys)
                    or not all(slot.required for slot in self.slots)
                    or len(lineup) != len(self.slots) or not set(lineup) <= keys
                    or any(item.maximum and lineup.count(item.key) > item.maximum for item in types)):
                raise ValueError("Invalid team_play configuration")
            # With a valid demo lineup, a spare place under a role limit means
            # that at least one other role composition is possible.
            if self.team_play.closed_lineups and (
                len(keys) < 2 or sum(item.maximum or len(lineup) for item in types) <= len(lineup)
            ):
                raise ValueError("closed_lineups requires multiple valid team compositions")
        slot_keys = {slot.key for slot in self.slots}
        strategy_ids: set[str] = set()
        strategy_paths: set[str] = set()
        for strategy in self.demo_strategies:
            if strategy.slot_key not in slot_keys:
                raise ValueError(f"demo strategy {strategy.id} references unknown slot {strategy.slot_key}")
            if strategy.id in strategy_ids:
                raise ValueError("demo strategy ids must be unique")
            if strategy.path in strategy_paths:
                raise ValueError("demo strategy paths must be unique")
            strategy_ids.add(strategy.id)
            strategy_paths.add(strategy.path)
        return self

    def _validate_match_player_bounds(self) -> None:
        if self.game_mode is GameMode.SINGLE_TASK:
            if self.min_players_per_match is not None or self.max_players_per_match is not None:
                raise ValueError("single_task manifest must not define min/max players per match")
            return
        min_players, max_players = self.match_player_bounds
        if min_players is None or max_players is None:
            raise ValueError("multiplayer manifest must define min_players_per_match and max_players_per_match")
        if max_players < min_players:
            raise ValueError("max_players_per_match must be >= min_players_per_match")

    @property
    def normalized_game_mode(self) -> GameMode:
        if self.game_mode is GameMode.SINGLE_TASK:
            return GameMode.SINGLE_TASK
        return GameMode.MULTIPLAYER

    @property
    def match_player_bounds(self) -> tuple[int | None, int | None]:
        if self.game_mode is GameMode.SINGLE_TASK:
            return None, None
        if self.game_mode is GameMode.SMALL_MATCH:
            return self.min_players_per_match or 2, self.max_players_per_match or 2
        if self.game_mode is GameMode.MASSIVE_LOBBY:
            return self.min_players_per_match or 2, self.max_players_per_match or 64
        return self.min_players_per_match, self.max_players_per_match

    def to_register_input(self) -> RegisterGameInput:
        min_players, max_players = self.match_player_bounds
        team_play = self.team_play.model_dump() if self.team_play else None
        if team_play and any(slot.function for slot in self.slots):
            # Match the editor's templateSlot. A unique role keeps its template
            # on changing seats. Repeated or unassigned roles use the seat.
            lineup = team_play["demo_lineup"]
            functions = {slot.key: slot.function or team_play["function"] for slot in self.slots}
            team_play["slot_functions"] = functions
            team_play["role_functions"] = {
                role: functions[slot.key] for role, slot in zip(lineup, self.slots, strict=True)
                if lineup.count(role) == 1
            }
        return RegisterGameInput(
            slug=self.id,
            team_play=team_play,
            title=self.title,
            mode=self.normalized_game_mode,
            semver=self.semver,
            description=self.description,
            difficulty=self.difficulty,
            learning_section=self.learning_section,
            topics=self.topics,
            min_players_per_match=min_players,
            max_players_per_match=max_players,
            required_worker_labels=self.required_worker_labels,
            required_slots=tuple(
                SlotDefinition(key=slot.key, title=slot.title, required=slot.required)
                for slot in self.slots
            ),
        )


def load_game_manifests(games_root: Path, *, strict: bool = False) -> list[GameManifest]:
    manifests: list[GameManifest] = []
    if not games_root.exists():
        return manifests

    for manifest_path in sorted(games_root.glob("*/manifest.yaml")):
        try:
            manifests.append(load_game_manifest(manifest_path))
        except InvariantViolationError:
            if strict:
                raise
            continue
    return manifests


def _file_revision(path: Path) -> tuple[int, int]:
    try:
        stat = path.stat()
        return stat.st_mtime_ns, stat.st_size
    except FileNotFoundError:
        return -1, -1


@lru_cache(maxsize=16)
def _manifest_index(revisions: tuple[tuple[str, int, int], ...]) -> dict[str, tuple[Path, ...]]:
    index: dict[str, list[Path]] = {}
    for name, mtime, size in revisions:
        try:
            manifest = _read_manifest(name, mtime, size)
        except InvariantViolationError:
            continue
        index.setdefault(manifest.id, []).append(Path(name))
    return {key: tuple(paths) for key, paths in index.items()}


def find_game_manifest_path(games_root: Path, game_id: str) -> Path:
    revisions = tuple((str(path.resolve()), *_file_revision(path))
                      for path in sorted(games_root.glob("*/manifest.yaml")))
    for path in _manifest_index(revisions).get(game_id, ()):
        try:
            load_game_manifest(path)
        except InvariantViolationError:
            continue
        return path
    raise InvariantViolationError(f"Manifest для игры {game_id} не найден")


def _preview_path(entrypoint: str) -> str:
    return Path(entrypoint).with_name("preview.json").as_posix()


def load_game_manifest(manifest_path: Path) -> GameManifest:
    path = manifest_path.resolve()
    mtime, size = _file_revision(path)
    manifest = _read_manifest(str(path), mtime, size)
    files = [
        "arena.json", "bots/easy.py", "bots/medium.py", manifest.engine_entrypoint,
        *(strategy.path for strategy in manifest.demo_strategies),
        *(f"templates/{slot.key}.py" for slot in manifest.slots),
    ]
    if manifest.renderer_entrypoint:
        files += [manifest.renderer_entrypoint, _preview_path(manifest.renderer_entrypoint)]
    dependencies = tuple((str((path.parent / name).resolve()), *_file_revision(path.parent / name))
                         for name in files)
    return _validated_manifest(str(path), mtime, size, dependencies).model_copy(deep=True)


@lru_cache(maxsize=512)
def _read_manifest(name: str, mtime: int, size: int) -> GameManifest:
    manifest_path = Path(name)
    try:
        raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise InvariantViolationError(f"Некорректный YAML manifest: {manifest_path}") from exc

    if not isinstance(raw, dict):
        raise InvariantViolationError(f"Manifest должен быть объектом: {manifest_path}")

    try:
        if "features" in raw:
            raise InvariantViolationError("Возможности игры указываются в arena.json")
        manifest = GameManifest.model_validate(raw)
    except ValidationError as exc:
        raise InvariantViolationError(f"Некорректный manifest {manifest_path}: {exc}") from exc

    return manifest


@lru_cache(maxsize=512)
def _validated_manifest(name: str, mtime: int, size: int,
                        dependencies: tuple[tuple[str, int, int], ...]) -> GameManifest:
    manifest_path = Path(name)
    manifest = _read_manifest(name, mtime, size)
    _ensure_package_file(manifest_path.parent, manifest.engine_entrypoint, manifest_path)
    if manifest.renderer_entrypoint:
        _ensure_package_file(manifest_path.parent, manifest.renderer_entrypoint, manifest_path)
    for strategy in manifest.demo_strategies:
        _ensure_package_file(manifest_path.parent, strategy.path, manifest_path)
    _validate_slot_templates(manifest_path.parent, manifest)
    profile = manifest_path.with_name("arena.json")
    levels = tuple(level for level in ("easy", "medium") if (profile.parent / "bots" / f"{level}.py").is_file())
    try:
        features = GameFeatures()
        if profile.exists():
            _ensure_package_file(manifest_path.parent, "arena.json", manifest_path)
            features = GameFeatures.model_validate_json(profile.read_bytes(), strict=True)
        entry = manifest.renderer_entrypoint
        preview = _preview_path(entry) if entry else None
        if preview and not (profile.parent / preview).is_file():
            preview = None
        features = features.model_copy(update={
            "bot_levels": (*levels, "hard"),
            "renderer_entry": entry, "renderer_preview": preview,
        })
        bots = features.isolated_bots
        bounds = (1, 1) if manifest.game_mode is GameMode.SINGLE_TASK else manifest.match_player_bounds
        if bots is not None and (
            bots.slots != len(manifest.slots)
            or (bots.min_players, bots.max_players) != bounds
            or bots.slots * bots.max_players > 32
        ):
            raise ValueError("isolated_bots must match the slots and players (up to 32 processes)")
        if features.replay_draws and manifest.match_player_bounds != (2, 2):
            raise ValueError("replay_draws requires a two-player game")
        aliases = [alias for source in features.diagnostics for alias in source.aliases]
        if len(aliases) != len(set(aliases)):
            raise ValueError("diagnostic aliases must be unique")
    except (ValueError, OSError) as exc:
        raise InvariantViolationError(f"Некорректный {profile}: {exc}") from exc
    return manifest.model_copy(update={"features": features})


def retired_games(games_root: Path) -> frozenset[str]:
    path = games_root / "retired.json"
    if not path.is_file():
        return frozenset()
    ids = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(ids, list) or not all(isinstance(item, str) and item for item in ids):
        raise InvariantViolationError(f"Некорректный {path}")
    return frozenset(ids)


@lru_cache(maxsize=512)
def _template_functions(source: str) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    return {
        node.name: node for node in ast.parse(source).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _positional_range(args: ast.arguments) -> tuple[int, int | None]:
    count = len(args.posonlyargs) + len(args.args)
    return count - len(args.defaults), None if args.vararg else count


def _documented_arity(instruction: str | None) -> dict[str, int]:
    """Only treat explicit calls with plain parameter names as a contract."""
    calls = re.findall(r"\b([a-zA-Z_]\w*)\s*\(\s*([a-zA-Z_]\w*(?:\s*,\s*[a-zA-Z_]\w*)*)?\s*\)", instruction or "")
    return {name: args.count(",") + 1 if args else 0 for name, args in calls}


def _validate_slot_templates(package_root: Path, manifest: GameManifest) -> None:
    """Validate without executing third-party strategy code at import/publication time."""
    documented = _documented_arity(manifest.player_instruction)
    for slot in manifest.slots:
        template = package_root / "templates" / f"{slot.key}.py"
        try:
            # Check exactly the source a new player receives from the editor API.
            source = build_slot_template_code(
                slot_key=slot.key, code_api_mode=manifest.code_api_mode,
                package_root=package_root,
            )
            functions = _template_functions(source)
            name = slot.function or (manifest.team_play.function if manifest.team_play else None)
            if slot.arity is not None and not name:
                raise ValueError("для arity необходимо указать function")
            if name and name not in functions:
                raise ValueError(f"нет функции {name}")
            calls = {key: count for key, count in documented.items()
                     if key == name or (not name and key in functions)}
            for strategy in manifest.demo_strategies:
                if strategy.slot_key != slot.key:
                    continue
                expected = _template_functions((package_root / strategy.path).read_text(encoding="utf-8"))
                # Helper functions in a demo are not part of the player API.
                candidates = {name} if name else (documented.keys() & expected.keys())
                if not candidates and len(expected) == 1:
                    candidates = set(expected)
                for key in candidates:
                    if key not in expected:
                        raise ValueError(f"нет функции {key} в примере")
                    calls[key] = documented.get(key, _positional_range(expected[key].args)[0])
            if name:
                calls = {name: slot.arity} if slot.arity is not None else {
                    name: calls.get(name, _positional_range(functions[name].args)[0])
                }
            elif not calls and not template.is_file() and documented.keys() - vars(builtins).keys():
                raise ValueError("нет функции из инструкции")
            for name, required in calls.items():
                if name not in functions:
                    raise ValueError(f"нет функции {name}")
                entry = functions[name]
                if isinstance(entry, ast.AsyncFunctionDef):
                    raise ValueError(f"функция {name} должна быть синхронной")
                minimum, maximum = _positional_range(entry.args)
                if None in entry.args.kw_defaults or minimum > required or (maximum is not None and maximum < required):
                    raise ValueError(f"аргументы {name} не соответствуют API игры")
        except (SyntaxError, ValueError) as exc:
            raise InvariantViolationError(f"Некорректный шаблон {template}: {exc}") from exc


def _ensure_package_file(package_root: Path, relative_path: str, manifest_path: Path) -> None:
    candidate = (package_root / relative_path).resolve()
    package_root = package_root.resolve()
    if package_root not in candidate.parents or not candidate.is_file():
        raise InvariantViolationError(
            f"Manifest {manifest_path} ссылается на отсутствующий файл: {relative_path}"
        )
