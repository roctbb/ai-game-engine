import ast
import json
from pathlib import Path

import pytest

from game_catalog.infrastructure.manifest_loader import (
    find_game_manifest_path,
    load_game_manifest,
    load_game_manifests,
)
from shared.kernel import InvariantViolationError


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def test_manifest_lookup_reuses_validation_and_tracks_package_changes(tmp_path, monkeypatch):
    import shutil
    from game_catalog.infrastructure import manifest_loader as loader

    package = tmp_path / "maze_escape"
    shutil.copytree(_repo_root() / "games/maze_escape", package)
    path = package / "manifest.yaml"
    calls = []
    original = loader._ensure_package_file

    def counted(*args):
        calls.append(args)
        return original(*args)

    monkeypatch.setattr(loader, "_ensure_package_file", counted)
    assert loader.find_game_manifest_path(tmp_path, "maze_escape_v1") == path
    cold = len(calls)
    assert cold > 0
    for _ in range(20):
        loader.load_game_manifest(loader.find_game_manifest_path(tmp_path, "maze_escape_v1"))
    assert len(calls) == cold
    engine = package / "engine.py"
    engine.write_text(engine.read_text() + "\n# changed package\n")
    loader.load_game_manifest(path)
    assert len(calls) > cold
    path.write_text(path.read_text().replace("maze_escape_v1", "maze_escape_v2"))
    assert loader.find_game_manifest_path(tmp_path, "maze_escape_v2") == path
    with pytest.raises(InvariantViolationError):
        loader.find_game_manifest_path(tmp_path, "maze_escape_v1")
    engine.unlink()
    with pytest.raises(InvariantViolationError, match="отсутствующий файл"):
        loader.load_game_manifest(path)


def test_cached_manifest_is_not_mutated_by_its_callers(tmp_path):
    import shutil

    package = tmp_path / "maze_escape"
    shutil.copytree(_repo_root() / "games/maze_escape", package)
    path = package / "manifest.yaml"
    manifest = load_game_manifest(path)
    manifest.id = "changed-by-caller"
    assert load_game_manifest(path).id == "maze_escape_v1"


def test_loads_repository_game_manifests() -> None:
    manifests = load_game_manifests(_repo_root() / "games")
    by_id = {manifest.id: manifest for manifest in manifests}

    assert {
        "coins_right_down_v1",
        "maze_escape_v1",
        "tanks_ctf_v1",
        "tower_defense_v1",
        "ttt_connect5_v1",
    }.issubset(by_id)
    assert by_id["ttt_connect5_v1"].code_api_mode == "turn_based"
    assert by_id["maze_escape_v1"].code_api_mode == "script_based"
    assert by_id["tanks_ctf_v1"].to_register_input().required_slots[0].key == "driver"
    assert by_id["tanks_ctf_v1"].to_register_input().mode.value == "multiplayer"
    assert by_id["tanks_ctf_v1"].match_player_bounds == (2, 16)
    assert by_id["maze_escape_v1"].difficulty == "medium"
    assert by_id["maze_escape_v1"].learning_section == "Поиск пути BFS"
    assert "поиск пути" in by_id["maze_escape_v1"].topics
    assert by_id["maze_escape_v1"].demo_strategies[0].slot_key == "agent"
    assert by_id["tanks_ctf_v1"].demo_strategies[1].slot_key == "support"


def test_old_manifest_publication_status_does_not_affect_registration():
    from game_catalog.infrastructure.manifest_loader import GameManifest

    payload = load_game_manifest(_repo_root() / "games/maze_escape/manifest.yaml").model_dump()
    payload["catalog_metadata_status"] = "draft"
    manifest = GameManifest.model_validate(payload)
    assert "catalog_metadata_status" not in manifest.model_dump()
    assert manifest.to_register_input().slug == "maze_escape_v1"


def test_manifest_rejects_template_with_wrong_entrypoint_signature(tmp_path):
    import shutil
    package = tmp_path / "gate_keys"
    shutil.copytree(_repo_root() / "games/gate_keys", package)
    (package / "templates/agent.py").write_text('def make_move(state):\n    return "stay"\n')
    with pytest.raises(InvariantViolationError, match="аргументы make_move"):
        load_game_manifest(package / "manifest.yaml")


def test_repository_learning_sections_match_course_topics() -> None:
    manifests = load_game_manifests(_repo_root() / "games")
    by_id = {manifest.id: manifest for manifest in manifests}

    expected_sections = {
        "apple_market_v1": "Соревновательные стратегии",
        "courier_v1": "Состояния: время, ключи, ресурсы",
        "garden_harvest_v1": "Состояния: время, ключи, ресурсы",
        "snake_v1": "Симуляции мира",
        "trap_coin_duel_v1": "Соревновательные стратегии",
        "coins_right_down_v1": "Динамическое программирование",
    }

    for game_id, section in expected_sections.items():
        assert by_id[game_id].learning_section == section

    assert "графы" not in by_id["coins_right_down_v1"].topics
    assert {"матрицы", "динамическое программирование", "оптимальный путь"}.issubset(
        by_id["coins_right_down_v1"].topics
    )


def test_manifest_loader_rejects_duplicate_slot_keys(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(
        """
id: broken_game
title: Broken Game
game_mode: small_match
semver: 1.0.0
code_api_mode: turn_based
engine_entrypoint: engine.py
slots:
  - key: bot
    title: Bot A
  - key: bot
    title: Bot B
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(InvariantViolationError):
        load_game_manifest(manifest)


def test_manifest_loader_rejects_missing_entrypoint(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(
        """
id: missing_entrypoint
title: Missing Entrypoint
game_mode: single_task
semver: 1.0.0
code_api_mode: script_based
engine_entrypoint: engine.py
slots:
  - key: agent
    title: Agent
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(InvariantViolationError):
        load_game_manifest(manifest)


def test_bulk_manifest_loading_skips_invalid_packages_unless_strict(tmp_path: Path) -> None:
    valid_dir = tmp_path / "valid_game"
    valid_dir.mkdir()
    (valid_dir / "engine.py").write_text("", encoding="utf-8")
    (valid_dir / "manifest.yaml").write_text(
        """
id: valid_game
title: Valid Game
game_mode: single_task
semver: 1.0.0
code_api_mode: script_based
engine_entrypoint: engine.py
slots:
  - key: agent
    title: Agent
""".strip(),
        encoding="utf-8",
    )

    broken_dir = tmp_path / "broken_game"
    broken_dir.mkdir()
    (broken_dir / "manifest.yaml").write_text("id: [", encoding="utf-8")

    assert [manifest.id for manifest in load_game_manifests(tmp_path)] == ["valid_game"]
    assert find_game_manifest_path(tmp_path, "valid_game") == valid_dir / "manifest.yaml"
    with pytest.raises(InvariantViolationError):
        load_game_manifests(tmp_path, strict=True)


def test_new_reference_game_graphics_are_svg() -> None:
    games_root = _repo_root() / "games"
    for game_dir in ("maze_escape", "coins_right_down", "tower_defense"):
        renderer_assets = list((games_root / game_dir / "renderer").glob("*.svg"))
        assert renderer_assets, f"{game_dir} must provide SVG renderer assets"


def test_repository_game_demo_strategies_point_to_existing_slots_and_files() -> None:
    for manifest in load_game_manifests(_repo_root() / "games"):
        assert manifest.demo_strategies, f"{manifest.id} must provide at least one demo strategy"
        slot_keys = {slot.key for slot in manifest.slots}
        manifest_path = find_game_manifest_path(_repo_root() / "games", manifest.id)
        for strategy in manifest.demo_strategies:
            assert strategy.slot_key in slot_keys
            assert (manifest_path.parent / strategy.path).is_file()


def test_repository_renderers_have_initial_preview_frames() -> None:
    for manifest in load_game_manifests(_repo_root() / "games"):
        if not manifest.renderer_entrypoint:
            continue

        manifest_path = find_game_manifest_path(_repo_root() / "games", manifest.id)
        renderer_root = manifest_path.parent / Path(manifest.renderer_entrypoint).parent
        preview_path = renderer_root / "preview.json"

        assert preview_path.is_file(), f"{manifest.id} must show a map before the first run"
        preview = json.loads(preview_path.read_text(encoding="utf-8"))
        assert isinstance(preview.get("frame"), dict), manifest.id
        assert preview["frame"], manifest.id


def test_repository_game_turn_limits_do_not_exceed_platform_cap() -> None:
    max_allowed_turns = 1200
    limit_names = {"_MAX_TURNS", "_MAX_STEPS", "_MAX_TICKS"}

    for engine_path in sorted((_repo_root() / "games").glob("*/engine.py")):
        tree = ast.parse(engine_path.read_text(encoding="utf-8"), filename=str(engine_path))
        constants: dict[str, int] = {}
        for node in tree.body:
            if not isinstance(node, ast.Assign) or len(node.targets) != 1:
                continue
            target = node.targets[0]
            if not isinstance(target, ast.Name):
                continue
            value = _eval_int_constant(node.value, constants)
            if value is not None:
                constants[target.id] = value

        for name in limit_names:
            if name in constants:
                assert constants[name] <= max_allowed_turns, f"{engine_path}:{name}={constants[name]}"


def _eval_int_constant(node: ast.AST, constants: dict[str, int]) -> int | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    if isinstance(node, ast.BinOp):
        left = _eval_int_constant(node.left, constants)
        right = _eval_int_constant(node.right, constants)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.FloorDiv) and right != 0:
            return left // right
    return None


def test_closed_lineups_need_more_than_one_possible_composition():
    fixed = load_game_manifest(_repo_root() / "games/sleigh_chase/manifest.yaml")
    assert fixed.team_play and not fixed.team_play.closed_lineups
    data = fixed.model_dump()
    data["team_play"]["closed_lineups"] = {"initiative": "Бонус первой готовой команде"}
    with pytest.raises(ValueError, match="multiple valid team compositions"):
        type(fixed).model_validate(data)


def test_same_version_can_enable_closed_lineups_for_an_existing_catalog(container):
    manifest = load_game_manifest(_repo_root() / "games/enchanted_forest/manifest.yaml")
    catalog = container.game_catalog
    game = catalog.get_game_by_slug(manifest.id)
    version = game.active_version
    version.team_play.pop("closed_lineups")
    version.team_play.pop("captain_fills_vacancies")
    for role in version.team_play["character_types"]:
        if role.get("maximum") is None:
            role.pop("maximum", None)
    catalog._repository.save(game)
    catalog.sync_metadata_from_manifest(game.game_id, manifest.to_register_input())
    current = catalog.get_game_by_slug(manifest.id).active_version
    assert current.version_id == version.version_id
    assert current.team_play["captain_fills_vacancies"] is True
    assert current.team_play["closed_lineups"]["initiative"] == manifest.team_play.closed_lineups.initiative


@pytest.mark.parametrize("slug, previous, frame_ms", [("enchanted_forest", 180, 457), ("sleigh_chase", 220, 400)])
def test_existing_winter_lobby_follows_manifest_team_settings(container, slug, previous, frame_ms):
    from training_lobby.application.service import CreateLobbyInput
    from training_lobby.domain.model import LobbyAccess, LobbyKind

    manifest = load_game_manifest(_repo_root() / "games" / slug / "manifest.yaml")
    catalog = container.game_catalog
    game = catalog.get_game_by_slug(manifest.id)
    game.active_version.team_play["frame_ms"] = previous
    game.active_version.team_play.pop("captain_fills_vacancies")
    catalog._repository.save(game)
    service = container.training_lobby
    lobby = service.create_lobby(CreateLobbyInput(
        game.game_id, "Зимний матч", LobbyKind.TRAINING, LobbyAccess.PUBLIC, None, 2,
    ))
    lobby.roster["frame_ms"] = previous
    service._repository.save(lobby)
    catalog.sync_metadata_from_manifest(game.game_id, manifest.to_register_input())
    version = catalog.get_version(game.game_id, lobby.game_version_id)
    assert version.team_play["captain_fills_vacancies"] is True
    assert version.frame_ms == frame_ms
    assert service.get_live_view(lobby.lobby_id, "viewer").cycle_frame_ms == frame_ms


def test_manifest_checks_the_documented_call_even_when_demo_has_defaults(tmp_path):
    import shutil

    package = tmp_path / "knight_duel"
    shutil.copytree(_repo_root() / "games/knight_duel", package)
    (package / "templates/player.py").write_text('def make_move(x, y, board):\n    return "stay"\n')
    with pytest.raises(InvariantViolationError, match="аргументы make_move"):
        load_game_manifest(package / "manifest.yaml")


def test_manifest_checks_the_editor_fallback_if_a_template_is_missing(tmp_path):
    import shutil

    package = tmp_path / "gem_race"
    shutil.copytree(_repo_root() / "games/gem_race", package)
    load_game_manifest(package / "manifest.yaml")
    (package / "templates/player.py").unlink()
    with pytest.raises(InvariantViolationError, match="аргументы make_move"):
        load_game_manifest(package / "manifest.yaml")


@pytest.mark.parametrize("signature", [
    "def make_move(x, y, board, *, extra)",
    "async def make_move(x, y, board)",
])
def test_manifest_requires_a_synchronous_positional_call(tmp_path, signature):
    import shutil

    package = tmp_path / "gem_race"
    shutil.copytree(_repo_root() / "games/gem_race", package)
    (package / "templates/player.py").write_text(f'{signature}:\n    return "stay"\n')
    with pytest.raises(InvariantViolationError, match="make_move"):
        load_game_manifest(package / "manifest.yaml")
