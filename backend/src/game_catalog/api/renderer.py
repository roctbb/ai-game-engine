"""The match viewer and the tournament projector use the same renderer assets."""

from pathlib import Path

from app.dependencies import get_games_root
from game_catalog.infrastructure.manifest_loader import (
    GameManifest,
    find_game_manifest_path,
    load_game_manifest,
)


def resolve_manifest_for_slug(game_slug: str) -> tuple[Path, GameManifest]:
    path = find_game_manifest_path(games_root=get_games_root(), game_id=game_slug)
    return path, load_game_manifest(path)


def renderer_url_for(game_slug: str, manifest: GameManifest) -> str | None:
    if not manifest.renderer_entrypoint:
        return None
    return f"/api/v1/renderers/{game_slug}/{manifest.renderer_entrypoint}?v={manifest.semver}"
