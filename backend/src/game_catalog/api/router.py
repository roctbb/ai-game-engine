from __future__ import annotations

from fastapi import APIRouter, Depends

from app.auth import get_current_session, require_roles
from app.dependencies import ServiceContainer, get_container, get_games_root
from game_catalog.api.schemas import (
    ActivateVersionRequest,
    AddVersionRequest,
    GameDocumentationLinkResponse,
    PublicGameDocumentationResponse,
    GameDocumentationResponse,
    GameDemoStrategyResponse,
    GameResponse,
    GameSlotTemplateResponse,
    GameTemplatesResponse,
    GameTopicsResponse,
    SingleTaskCatalogGroupResponse,
    SingleTaskCatalogItemResponse,
    SingleTaskLeaderboardEntryResponse,
    SingleTaskLeaderboardResponse,
    SingleTaskSolvedSummaryEntryResponse,
    SingleTaskSolvedSummaryResponse,
    GameVersionResponse,
    PatchGameRequest,
    RegisterGameRequest,
    UpdateCatalogMetadataRequest,
)
from game_catalog.application.single_task_progress import SingleTaskProgressService
from game_catalog.application.service import RegisterGameInput
from game_catalog.domain.model import Game, SlotDefinition
from game_catalog.infrastructure.manifest_loader import find_game_manifest_path, load_game_manifest
from game_catalog.infrastructure.slot_templates import build_slot_template_code
from identity.domain.model import AppSession, UserRole
from shared.kernel import ConflictError, InvariantViolationError, NotFoundError

router = APIRouter(prefix="/games", tags=["game_catalog"], dependencies=[Depends(get_current_session)])
public_docs_router = APIRouter(prefix="/public/games", tags=["game_catalog"])
progress_router = APIRouter(tags=["game_catalog"], dependencies=[Depends(get_current_session)])


def _map_game(game: object) -> GameResponse:
    typed = game if isinstance(game, Game) else None
    assert typed is not None
    return GameResponse(
        game_id=typed.game_id,
        slug=typed.slug,
        title=typed.title,
        mode=typed.mode,
        description=typed.description,
        difficulty=typed.difficulty,
        learning_section=typed.learning_section,
        topics=list(typed.topics),
        min_players_per_match=typed.min_players_per_match,
        max_players_per_match=typed.max_players_per_match,
        active_version_id=typed.active_version.version_id,
        versions=[
            GameVersionResponse(
                version_id=version.version_id,
                semver=version.semver,
                team_play=version.team_play,
                required_slot_keys=list(version.required_slot_keys),
                required_worker_labels=dict(version.required_worker_labels),
            )
            for version in typed.versions.values()
        ],
    )


def _progress(container: ServiceContainer) -> SingleTaskProgressService:
    return SingleTaskProgressService(game_catalog=container.game_catalog, execution=container.execution)


def _can_manage_catalog(session: AppSession) -> bool:
    return session.role in {UserRole.TEACHER, UserRole.ADMIN}


@router.get("", response_model=list[GameResponse])
def list_games(
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> list[GameResponse]:
    games = container.game_catalog.list_games()
    if not _can_manage_catalog(session):
        games = [game for game in games if game.is_multiplayer]
    return [_map_game(item) for item in games]


@router.post("", response_model=GameResponse)
def register_game(
    request: RegisterGameRequest,
    _: object = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> GameResponse:
    game = container.game_catalog.register_game(
        RegisterGameInput(
            slug=request.slug,
            title=request.title,
            mode=request.mode,
            semver=request.semver,
            description=request.description,
            difficulty=request.difficulty,
            learning_section=request.learning_section,
            topics=tuple(request.topics),
            min_players_per_match=request.min_players_per_match,
            max_players_per_match=request.max_players_per_match,
            required_worker_labels=dict(request.required_worker_labels),
            required_slots=tuple(
                SlotDefinition(key=slot.key, title=slot.title, required=slot.required)
                for slot in request.required_slots
            ),
        )
    )
    return _map_game(game)


@router.get("/{game_id}", response_model=GameResponse)
def get_game(
    game_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> GameResponse:
    game = container.game_catalog.get_game(game_id)
    return _map_game(game)


@router.patch("/{game_id}", response_model=GameResponse)
def patch_game(
    game_id: str,
    request: PatchGameRequest,
    _: object = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> GameResponse:
    game = container.game_catalog.update_game(
        game_id=game_id,
        title=request.title,
        description=request.description,
        difficulty=request.difficulty,
        learning_section=request.learning_section,
        topics=tuple(request.topics) if request.topics is not None else None,
        min_players_per_match=request.min_players_per_match,
        max_players_per_match=request.max_players_per_match,
    )
    return _map_game(game)


@router.get("/{game_id}/versions", response_model=list[GameVersionResponse])
def list_game_versions(
    game_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> list[GameVersionResponse]:
    game = container.game_catalog.get_game(game_id)
    return [
        GameVersionResponse(
            version_id=version.version_id,
            semver=version.semver,
            team_play=version.team_play,
            required_slot_keys=list(version.required_slot_keys),
            required_worker_labels=dict(version.required_worker_labels),
        )
        for version in game.versions.values()
    ]


@router.get("/{game_id}/versions/{version_id}", response_model=GameVersionResponse)
def get_game_version(
    game_id: str,
    version_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> GameVersionResponse:
    version = container.game_catalog.get_version(game_id=game_id, version_id=version_id)
    return GameVersionResponse(
        version_id=version.version_id,
        semver=version.semver,
        team_play=version.team_play,
        required_slot_keys=list(version.required_slot_keys),
        required_worker_labels=dict(version.required_worker_labels),
    )


@router.get("/{game_id}/topics", response_model=GameTopicsResponse)
def get_game_topics(
    game_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> GameTopicsResponse:
    game = container.game_catalog.get_game(game_id)
    return GameTopicsResponse(game_id=game.game_id, topics=list(game.topics))


@router.get("/{game_id}/templates", response_model=GameTemplatesResponse)
def get_game_templates(
    game_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> GameTemplatesResponse:
    game = container.game_catalog.get_game(game_id)
    code_api_mode: str = "script_based" if game.mode.value == "single_task" else "turn_based"
    player_instruction: str | None = None
    try:
        manifest_path = find_game_manifest_path(games_root=get_games_root(), game_id=game.slug)
        manifest = load_game_manifest(manifest_path)
    except InvariantViolationError:
        manifest = None
    can_view_demo_strategies = session.role in {UserRole.TEACHER, UserRole.ADMIN}
    if manifest is not None:
        code_api_mode = manifest.code_api_mode
        player_instruction = manifest.player_instruction
        if can_view_demo_strategies:
            demo_strategies = [
                GameDemoStrategyResponse(
                    strategy_id=strategy.id,
                    slot_key=strategy.slot_key,
                    title=strategy.title,
                    language=strategy.language,
                    description=strategy.description,
                    code=(manifest_path.parent / strategy.path).read_text(encoding="utf-8"),
                )
                for strategy in manifest.demo_strategies
            ]
        else:
            demo_strategies = []
    else:
        demo_strategies = []

    active_slots = game.active_version.required_slots
    templates = [
        GameSlotTemplateResponse(
            slot_key=slot.key,
            title=slot.title,
            language="python",
            code=build_slot_template_code(
                slot_key=slot.key,
                code_api_mode=code_api_mode,
                package_root=manifest_path.parent if manifest is not None else None,
            ),
        )
        for slot in active_slots
    ]
    return GameTemplatesResponse(
        game_id=game.game_id,
        game_title=game.title,
        game_slug=game.slug,
        code_api_mode=code_api_mode,
        player_instruction=player_instruction,
        templates=templates,
        demo_strategies=demo_strategies,
    )


@router.get("/{game_id}/docs", response_model=GameDocumentationResponse)
def get_game_docs(
    game_id: str,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
) -> GameDocumentationResponse:
    game = container.game_catalog.get_game(game_id)
    return _read_game_docs(game, include_readme=True)


@public_docs_router.get("/presentation")
def public_presentations(
    container: ServiceContainer = Depends(get_container),
) -> dict[str, dict[str, object]]:
    """Also serves new packages installed after the current browser bundle was built."""
    return container.game_catalog.presentations()


@public_docs_router.get("/{game_slug}/docs")
def get_public_game_docs(
    game_slug: str,
    container: ServiceContainer = Depends(get_container),
) -> PublicGameDocumentationResponse:
    game = container.game_catalog.get_game_by_slug(game_slug)
    if game is None:
        raise NotFoundError("Игра не найдена")
    docs = _read_game_docs(game, include_readme=False)
    return PublicGameDocumentationResponse(
        title=game.title,
        slug=game.slug,
        player_instruction=docs.player_instruction,
        links=docs.links,
    )


def _read_game_docs(game: Game, *, include_readme: bool) -> GameDocumentationResponse:
    links: list[GameDocumentationLinkResponse] = []
    player_instruction: str | None = None
    try:
        manifest_path = find_game_manifest_path(games_root=get_games_root(), game_id=game.slug)
        manifest = load_game_manifest(manifest_path)
    except InvariantViolationError:
        manifest = None
    if manifest is not None:
        player_instruction = manifest.player_instruction
        docs_candidates = [
            ("Руководство игрока", "docs/player_guide_ru.md"),
            ("Руководство игрока", "player_guide_ru.md"),
            ("SDK", "docs/sdk_guide_ru.md"),
            ("SDK", "sdk_guide_ru.md"),
        ]
        if include_readme:
            docs_candidates.append(("README", "README.md"))
        used_titles: set[str] = set()
        for title, relative_path in docs_candidates:
            if title in used_titles:
                continue
            candidate = manifest_path.parent / relative_path
            if candidate.exists() and candidate.is_file():
                used_titles.add(title)
                links.append(
                    GameDocumentationLinkResponse(
                        title=title,
                        path=relative_path,
                        content=candidate.read_text(encoding="utf-8"),
                    )
                )
    return GameDocumentationResponse(
        game_id=game.game_id,
        slug=game.slug,
        player_instruction=player_instruction,
        links=links,
    )


@router.post("/{game_id}/versions", response_model=GameResponse)
def add_version(
    game_id: str,
    request: AddVersionRequest,
    _: object = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> GameResponse:
    container.game_catalog.add_game_version(
        game_id=game_id,
        semver=request.semver,
        required_worker_labels=dict(request.required_worker_labels),
        required_slots=tuple(
            SlotDefinition(key=slot.key, title=slot.title, required=slot.required)
            for slot in request.required_slots
        ),
    )
    return _map_game(container.game_catalog.get_game(game_id))


@router.post("/{game_id}/activate", response_model=GameResponse)
def activate_version(
    game_id: str,
    request: ActivateVersionRequest,
    _: object = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> GameResponse:
    if container.competition.has_running_competition_for_game(game_id=game_id):
        raise ConflictError("Нельзя обновлять активную игру во время running-соревнования")
    game = container.game_catalog.activate_game_version(game_id=game_id, version_id=request.version_id)
    return _map_game(game)


@router.patch("/{game_id}/catalog-metadata", response_model=GameResponse)
def update_catalog_metadata(
    game_id: str,
    request: UpdateCatalogMetadataRequest,
    _: object = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
) -> GameResponse:
    game = container.game_catalog.update_catalog_metadata(
        game_id=game_id,
        description=request.description,
        difficulty=request.difficulty,
        learning_section=request.learning_section,
        topics=tuple(request.topics),
    )
    return _map_game(game)


@progress_router.get("/catalog/single-tasks", response_model=list[SingleTaskCatalogItemResponse], dependencies=[Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN))])
def list_single_task_catalog(container: ServiceContainer = Depends(get_container)) -> list[SingleTaskCatalogItemResponse]:
    items = _progress(container).build_single_task_catalog_items()
    return [
        SingleTaskCatalogItemResponse(
            game_id=item.game_id,
            slug=item.slug,
            title=item.title,
            description=item.description,
            difficulty=item.difficulty,
            learning_section=item.learning_section,
            topics=list(item.topics),
            attempts_finished=item.attempts_finished,
            solved_users=item.solved_users,
            has_score_model=item.has_score_model,
        )
        for item in items
    ]


@progress_router.get("/catalog/single-tasks/grouped", response_model=list[SingleTaskCatalogGroupResponse], dependencies=[Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN))])
def list_single_task_catalog_grouped(
    container: ServiceContainer = Depends(get_container),
) -> list[SingleTaskCatalogGroupResponse]:
    items = list_single_task_catalog(container=container)
    groups: dict[str, list[SingleTaskCatalogItemResponse]] = {}
    for item in items:
        learning_section = item.learning_section or "Другое"
        groups.setdefault(learning_section, []).append(item)

    payload: list[SingleTaskCatalogGroupResponse] = []
    for learning_section, group_items in sorted(groups.items(), key=lambda it: it[0].lower()):
        sorted_items = sorted(group_items, key=lambda item: (item.title.lower(), item.slug))
        payload.append(
            SingleTaskCatalogGroupResponse(
                learning_section=learning_section,
                items=sorted_items,
            )
        )
    return payload


@progress_router.get("/catalog/single-tasks/solved-summary", response_model=SingleTaskSolvedSummaryResponse, dependencies=[Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN))])
def get_single_task_solved_summary(
    limit: int = 20,
    container: ServiceContainer = Depends(get_container),
) -> SingleTaskSolvedSummaryResponse:
    summary = _progress(container).build_solved_summary(limit=max(1, min(limit, 200)))
    return SingleTaskSolvedSummaryResponse(
        total_single_tasks=summary.total_single_tasks,
        entries=[
            SingleTaskSolvedSummaryEntryResponse(
                place=entry.place,
                user_id=entry.user_id,
                solved_tasks_count=entry.solved_tasks_count,
                solved_game_ids=list(entry.solved_game_ids),
            )
            for entry in summary.entries
        ],
    )


@progress_router.get("/single-tasks/{game_id}/leaderboard", response_model=SingleTaskLeaderboardResponse)
def get_single_task_leaderboard(
    game_id: str,
    limit: int = 20,
    container: ServiceContainer = Depends(get_container),
) -> SingleTaskLeaderboardResponse:
    leaderboard = _progress(container).build_leaderboard(game_id=game_id, limit=max(1, min(limit, 200)))
    return SingleTaskLeaderboardResponse(
        game_id=leaderboard.game_id,
        leaderboard_kind=leaderboard.leaderboard_kind,
        entries=[
            SingleTaskLeaderboardEntryResponse(
                place=entry.place,
                user_id=entry.user_id,
                solved=entry.solved,
                solved_attempts=entry.solved_attempts,
                finished_attempts=entry.finished_attempts,
                best_score=entry.best_score,
                best_run_id=entry.best_run_id,
                last_finished_at=entry.last_finished_at,
            )
            for entry in leaderboard.entries
        ],
    )
