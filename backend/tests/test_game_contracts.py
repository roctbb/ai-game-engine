"""Contract tests use a package unknown to the application or the bundled UI."""
import json
import re
from pathlib import Path

import pytest

from game_catalog.infrastructure.manifest_loader import (
    find_game_manifest_path, load_game_manifest, load_game_manifests,
)
from shared.kernel import InvariantViolationError
from training_lobby.application.roster import validate_role_source


@pytest.fixture
def port(tmp_path):
    package = tmp_path / "folder_different_from_id"
    (package / "templates").mkdir(parents=True)
    (package / "visual").mkdir()
    (package / "visual/frame.html").write_text("<p>Груз</p>")
    (package / "rules.py").write_text("# Private simulation")
    (package / "manifest.yaml").write_text("""
id: port_trials
title: Порт
game_mode: multiplayer
min_players_per_match: 2
max_players_per_match: 4
semver: 1.0.0
code_api_mode: script_based
engine_entrypoint: rules.py
renderer_entrypoint: visual/frame.html
player_instruction: 'Проверьте len(cargo).'
team_play:
  frame_ms: 625
  function: navigate
  character_types:
    - {key: pilot, title: Старший штурман, title_accusative: Старшего штурмана, description: Ведёт судно.}
    - {key: drone, title: БПЛА, description: Наблюдает за фарватером.}
  demo_lineup: [pilot, drone]
slots:
  - {key: bridge, title: Мостик, arity: 1}
  - {key: watch, title: Вахта, function: scan, arity: 0}
""")
    (package / "templates/bridge.py").write_text('def navigate(cargo): return "ждать"')
    (package / "templates/watch.py").write_text("def scan(): return 42")
    (package / "arena.json").write_text(json.dumps({
        "training_debug": True,
        "diagnostics": [{"aliases": ["internal_source"]}],
        "isolated_bots": {"slots": 2, "min_players": 2, "max_players": 4},
        "ui": {"turns": 42, "replay": {"events": {"anchor": "Поднят якорь"}}},
    }))
    return package


def test_new_package_defines_its_own_roles_actions_and_visualization(port):
    path = find_game_manifest_path(port.parent, "port_trials")
    manifest = load_game_manifest(path)
    assert manifest.match_player_bounds == (2, 4)
    cfg = manifest.to_register_input().team_play
    pilot, drone = cfg["character_types"]
    assert pilot["title_accusative"] == "Старшего штурмана"
    assert drone["title"] == "БПЛА" and drone["title_accusative"] is None
    # Moving seats must change neither the program nor its public interface.
    validate_role_source("def navigate(cargo): pass", cfg, "pilot", "watch")
    validate_role_source("def scan(): pass", cfg, "drone", "bridge")
    with pytest.raises(InvariantViolationError, match="Добавьте функцию scan"):
        validate_role_source("def navigate(cargo): pass", cfg, "drone", "bridge")
    assert manifest.features.presentation() == {
        "turns": 42, "replay": {"events": {"anchor": "Поднят якорь"}},
        "replayDraws": False, "botLevels": ["hard"],
        "rendererEntry": "visual/frame.html", "preview": None,
    }
    preview = port / "visual/preview.json"
    preview.write_text("{}")
    assert load_game_manifest(path).features.presentation()["preview"] == "visual/preview.json"
    preview.unlink()
    assert load_game_manifest(path).features.presentation()["preview"] is None


@pytest.mark.parametrize("data", [
    {"isolated_bots": {"slots": 1, "min_players": 2, "max_players": 4}},
    {"ui": {"replay": {"problems": "error"}}},
    {"ui": {"scoreboard": {"lifeMax": 0}}},
    {"ui": {"misspelled": 4}},
    {"diagnostics": [{"aliases": ["x"]}, {"aliases": ["x"]}]},
    {"replay_draws": True},
])
def test_bad_capabilities_fail_validation(port, data):
    (port / "arena.json").write_text(json.dumps(data))
    with pytest.raises(InvariantViolationError, match="arena.json"):
        load_game_manifest(port / "manifest.yaml")


def test_public_game_profiles_do_not_expose_execution_settings(client, container):
    response = client.get("/api/v1/public/games/presentation", headers={"X-Test-No-Session": "1"})
    assert response.status_code == 200
    assert response.json() == json.loads(json.dumps(container.game_catalog.presentations()))
    assert response.json()
    for profile in response.json().values():
        assert not {"engine_entrypoint", "diagnostics", "isolated_bots", "training_debug"} & profile.keys()


def test_platform_does_not_dispatch_on_packaged_games_or_roles():
    root = Path(__file__).resolve().parents[2]
    manifests = load_game_manifests(root / "games", strict=True)
    # A new game may have a short id such as "score", which is also a valid
    # field name. Check such ids in dispatch expressions only.
    games = "|".join(re.escape(m.id) for m in manifests)
    versioned = "|".join(re.escape(m.id) for m in manifests if re.search(r"_v\d+$", m.id))
    roles = "|".join(re.escape(c.key) for m in manifests if m.team_play for c in m.team_play.character_types)
    explicit_game = re.compile(r"""["'`]/?(?:%s)["'`]""" % (versioned or "(?!)"))
    dispatched_game = re.compile(
        r"""\b(?:game_id|game_slug|gameSlug|slug)\s*(?:={2,3}|!={1,2}|is)\s*["'`](?:%s)["'`]""" % games
    )
    explicit_role = re.compile(r"""\b(?:role|character)\s*(?:={2,3}|!={1,2}|is)\s*["'`](?:%s)["'`]""" % roles)
    candidates = [
        *(root / "backend/src").rglob("*.py"), *(root / "services").glob("*/src/**/*.py"),
        *(root / "frontend/src").rglob("*.ts"), *(root / "frontend/src").rglob("*.vue"),
        *(root / "frontend/src").rglob("*.py"),
        root / "frontend/public/game-renderer-ui.js", root / "frontend/turnPackages.ts",
    ]
    for path in candidates:
        if ".test." not in path.name and path.is_file():
            source = path.read_text()
            assert not explicit_game.search(source), path
            assert not dispatched_game.search(source), path
            assert not explicit_role.search(source), path
