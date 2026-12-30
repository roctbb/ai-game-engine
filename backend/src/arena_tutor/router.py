from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from time import monotonic
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.auth import get_current_session, require_roles
from app.dependencies import ServiceContainer, get_container
from arena_tutor import geekclass
from arena_tutor.harness import check_reply, plan_chat, prepare_request
from arena_tutor.history import prompt_history
from arena_tutor.replay import project_turn
from arena_tutor.rules import guide_for
from arena_tutor.turn_check import CheckResult, check_model
from arena_tutor.versions import draft_version
from execution.api.router import get_run_code
from execution.domain.model import RunKind
from identity.domain.model import AppSession, AuthProvider, UserRole
from shared.config.settings import settings
from shared.kernel import ForbiddenError, InvariantViolationError, utc_now
from spectator_replay.api.router import get_replay_by_run_id
from training_lobby.api.router import _ensure_lobby_detail_access, _has_lobby_locking_competition
from training_lobby.domain.model import LobbyKind, LobbyStatus

router = APIRouter(tags=["arena_tutor"])


workers = ThreadPoolExecutor(max_workers=16, thread_name_prefix="arena-tutor")
capacity = BoundedSemaphore(64)

# Tabs opened before the chat-only release can still submit a paid request after
# every run. Match only the exact headings used by those two browser builds.
_AUTOMATIC_REVIEWS = (
    "Кратко прокомментируй проверки моего черновика. Что изменилось и что проверить первым? "
    "Если видна ошибка, покажи исправление в рамках режима.\n",
    "Кратко прокомментируй проверки моего черновика. Что получилось и что проверить первым? "
    "Дай одну подсказку по приложенному ходу без готового решения.\n",
)


class ChatPrompt(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    question: str = Field(min_length=1, max_length=1200)
    slot: str = Field(min_length=1, max_length=64)
    character: str | None = Field(default=None, max_length=64)


class Question(ChatPrompt):
    request_id: UUID
    intent: Literal["auto", "chat", "debug", "idea", "turn", "reference", "rules"] = "chat"
    code: str | None = Field(default=None, max_length=16000)
    check: CheckResult | None = None
    focus_lines: tuple[int, int] | None = None
    run_id: str | None = Field(default=None, max_length=64)
    tick: int | None = Field(default=None, ge=0)

    def require_manual_request(self) -> None:
        if self.check and self.check.action is None and self.question.startswith(_AUTOMATIC_REVIEWS):
            raise InvariantViolationError(
                "Авторазбор отключён. Обновите страницу и нажмите «Спросить Нейрослава»."
            )


def context(request, session, container):
    lobby_id = request.path_params.get("lobby_id")
    lobby = container.training_lobby.get_lobby(lobby_id) if lobby_id else None
    game = container.game_catalog.get_game(
        lobby.game_id if lobby else request.path_params["game_id"]
    )
    if game.is_multiplayer != bool(lobby):
        raise ForbiddenError("Откройте помощника в своей задаче или лобби")
    mode = "learn"
    team_id = None
    if lobby:
        _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
        team_id = container.training_lobby.find_user_team_in_lobby(lobby_id, lobby.actor(session))
        mode = lobby.effective_tutor_mode
        if (
            not team_id
            or lobby.kind != LobbyKind.TRAINING
            or lobby.status not in {LobbyStatus.OPEN, LobbyStatus.RUNNING}
            or _has_lobby_locking_competition(container, lobby_id)
        ):
            mode = "off"
    if (
        len(settings.arena_tutor_secret) < 32
        or session.role != UserRole.STUDENT
        or session.provider != AuthProvider.GEEKCLASS
        or not session.external_user_id.isdecimal()
    ):
        mode = "off"
    guide = guide_for(game.slug) if mode != "off" else None
    if guide is None:
        mode = "off"
    return game, lobby, team_id, mode, guide


@router.get("/lobbies/{lobby_id}/tutor/history")
def teacher_history(
    lobby_id: str,
    response: Response,
    session: AppSession = Depends(require_roles(UserRole.TEACHER, UserRole.ADMIN)),
    container: ServiceContainer = Depends(get_container),
):
    _ensure_lobby_detail_access(container=container, session=session, lobby_id=lobby_id)
    response.headers["Cache-Control"] = "no-store"
    lobby = container.training_lobby.get_lobby(lobby_id)
    game = container.game_catalog.get_game(lobby.game_id)
    return {
        "available": len(settings.arena_tutor_secret) >= 32 and guide_for(game.slug) is not None,
        "history": container.tutor_history.recent(limit=200, lobby_id=lobby_id),
    }


@router.get("/lobbies/{lobby_id}/tutor")
@router.get("/single-tasks/{game_id}/tutor")
def thread(
    request: Request,
    response: Response,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
):
    game, lobby, _, mode, guide = context(request, session, container)
    response.headers["Cache-Control"] = "no-store"
    job = (
        container.tutor_history.job(
            session.subject, game.game_id, lobby.lobby_id if lobby else None
        )
        if mode != "off"
        else None
    )
    if (
        job
        and not job.get("error")
        and request.query_params.get("waiting_for") == job["request_id"]
    ):
        return {"mode": mode, "job": job}
    history = (
        container.tutor_history.recent(
            subject=session.subject,
            game_id=game.game_id,
            lobby_id=lobby.lobby_id if lobby else None,
        )
        if mode != "off"
        else []
    )
    result = {"mode": mode, "history": history}
    if job and not any(r.get("request_id") == job["request_id"] for r in history):
        result["job"] = job
    if guide and guide.role_titles:
        result["role_titles"] = guide.role_titles
    if guide and mode in {"learn", "reference"}:
        result["chapters"] = guide.chapters | {"API": guide.api}
    return result


@router.get("/lobbies/{lobby_id}/tutor/limits")
@router.get("/single-tasks/{game_id}/tutor/limits")
def limits(
    request: Request,
    response: Response,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
):
    if context(request, session, container)[3] == "off":
        raise ForbiddenError("Помощник недоступен")
    response.headers["Cache-Control"] = "no-store"
    return geekclass.limits(int(session.external_user_id))


@router.post("/lobbies/{lobby_id}/tutor/context")
def chat_context(
    prompt: ChatPrompt,
    request: Request,
    response: Response,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
):
    """Local, stateless preflight. Never request a file just to decide whether to use it."""
    game, lobby, _, mode, guide = context(request, session, container)
    if mode != "learn" or guide is None:
        raise ForbiddenError("Этот вид помощи сейчас недоступен")
    local = container.tutor_history.recent(
        limit=1, subject=session.subject, game_id=game.game_id, lobby_id=lobby.lobby_id
    )
    response.headers["Cache-Control"] = "no-store"
    route = plan_chat(guide, prompt.question, prompt.slot, prompt.character, local)
    return {"draft": route == "draft" and prompt.slot != "rules"}


def snapshot_context(question, session, container, game, lobby, team_id, profile):
    run = container.execution.get_run(question.run_id, include_result_payload=False)
    if (
        run.game_id != game.game_id
        or run.lobby_id != (lobby.lobby_id if lobby else None)
        or (run.run_kind != (RunKind.TRAINING_MATCH if lobby else RunKind.SINGLE_TASK))
        or (lobby and run.team_id != team_id)
    ):
        raise ForbiddenError("Нужен собственный тренировочный запуск")
    if (
        not lobby
        and container.team_workspace.get_team(run.team_id).captain_user_id != session.nickname
    ):
        raise ForbiddenError("Откройте свою попытку")
    codes = get_run_code(run.run_id, session, container)["codes_by_slot"]
    if question.slot not in codes:
        raise ForbiddenError("Можно обсуждать только свой код")
    snapshot = container.team_workspace.get_snapshot(run.snapshot_id)
    character = snapshot.lineup.get("characters", {}).get(question.slot)
    turn = {"source": "snapshot"}
    if question.tick is not None:
        replay = get_replay_by_run_id(run.run_id, session, container)
        alias = None
        if profile.replay and profile.replay.view == "alias":
            aliases = profile.replay.aliases
            match = container.execution.get_match_execution_for_run(
                run, include_result_payload=False
            )
            if match and len(match.run_ids) == len(aliases) and run.run_id in match.run_ids:
                alias = aliases[list(match.run_ids).index(run.run_id)]
        turn.update(project_turn(
            replay, game.slug, run, question.slot, question.tick, alias, profile=profile
        ))
    return codes[question.slot], character, turn


@router.post("/lobbies/{lobby_id}/tutor")
@router.post("/single-tasks/{game_id}/tutor")
def ask(
    question: Question,
    request: Request,
    response: Response,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
):
    return _ask(question, request, response, session, container, queue_ms=0)


def _ask(question, request, response, session, container, *, queue_ms: int):
    question.require_manual_request()
    game, lobby, team_id, mode, guide = context(request, session, container)
    if (
        guide is None
        or (question.intent == "auto" and (not lobby or mode != "learn"))
        or (mode == "debug" and question.intent not in {"chat", "debug", "turn"})
        or (mode == "reference" and question.intent not in {"chat", "rules", "reference"})
    ):
        raise ForbiddenError("Этот вид помощи сейчас недоступен")
    if not question.question.strip() or (question.intent == "turn" and question.tick is None):
        raise InvariantViolationError("Уточните вопрос или выберите ход")
    version = container.game_catalog.get_version(
        game.game_id, lobby.game_version_id if lobby else None
    )
    standalone = mode == "reference" or question.intent in {"rules", "reference"}
    auto = question.intent == "auto"
    # A documentation page has no workspace. It may ask for an algorithm, but
    # cannot supply a draft, a role, a selection, a check or a recording.
    public = auto and question.slot == "rules"
    if public and any(value is not None for value in (
        question.character, question.code, question.check, question.focus_lines,
        question.run_id, question.tick,
    )):
        raise InvariantViolationError("Выберите файл бота")
    if question.slot not in version.slots_by_key and not (
        public or (standalone and question.slot == "rules")
    ):
        raise InvariantViolationError("Выберите файл бота")
    code, character, turn = question.code, None, {"source": "draft"}
    if question.check and (
        not guide.profile.local_check
        or not lobby
        or lobby.roster is None
        or standalone
        or question.intent not in {"chat", "auto"}
        or question.run_id is not None
        or question.tick is not None
        or question.focus_lines is not None
        or code is None
    ):
        raise InvariantViolationError("Проверку хода можно разобрать только со своим черновиком")
    if standalone or public:
        code = turn = None
    elif question.run_id:
        if question.code is not None:
            raise InvariantViolationError("Код запуска загружается из снимка")
        code, character, turn = snapshot_context(
            question, session, container, game, lobby, team_id, guide.profile
        )
    elif question.tick is not None:
        raise InvariantViolationError("Выберите запуск для разбора хода")
    elif lobby and lobby.roster is not None:
        member = lobby.roster["members"][session.subject]
        if member.get("slot") != question.slot:
            member = member.get("covers", {}).get(question.slot, {})
        if not member.get("character"):
            raise ForbiddenError("Выберите свою роль")
        character = member["character"]
        if question.character and question.character != character:
            config = version.team_play or {}
            if not config.get("closed_lineups") or question.character not in {
                r["key"] for r in config["character_types"]
            }:
                raise ForbiddenError("Эта роль недоступна")
            character = question.character
        if question.check:
            check = _validate_check(question.check, guide.profile)
            if check.get("action") == "fix" and mode != "learn":
                raise ForbiddenError("Исправление доступно только в учебном режиме")
            role = guide.profile.local_check.role_field
            if role and check["state"].get(role) != character:
                raise InvariantViolationError("Выберите проверку текущей роли")
            turn = {"source": "local_check", **check}
    if not standalone and question.focus_lines:
        first, last = question.focus_lines
        if not code or not 1 <= first <= last <= code.count("\n") + 1:
            raise InvariantViolationError("Выделите строки в текущей версии кода")
        turn["focus_lines"] = [first, last]
    if len(code or "") > 16000:
        raise InvariantViolationError(
            "Код длиннее 16 000 символов. Сократите черновик для разбора."
        )
    # Prior lobbies matter for cumulative solution checks, never for conversational continuity.
    local = container.tutor_history.recent(
        subject=session.subject, game_id=game.game_id, lobby_id=lobby.lobby_id if lobby else None
    )
    prompt = question.question.strip()
    intent = question.intent
    if auto:
        # Re-evaluate after authorization, even if a stale client included a
        # file. The preflight is advisory, never permission to send extra data.
        explicit = question.run_id or question.focus_lines or (
            question.check and question.check.action != "context"
        )
        route = "draft" if explicit else plan_chat(guide, prompt, question.slot, character, local)
        intent = "rules" if route == "rules" else "chat"
        standalone = intent == "rules"
        if route != "draft" or code is None:
            code = turn = None
    goal = ""
    if mode == "learn" and not standalone:
        goal = next(
            (
                row["goal"]
                for row in reversed(local)
                if row.get("slot") == question.slot
                and row.get("character") == character
                and row.get("intent") not in {"rules", "reference"}
                and "goal" in row
            ),
            "",
        )
    draft = draft_version(
        code, source=(turn or {}).get("source"), secret=settings.arena_tutor_secret,
        subject=session.subject, game_id=game.game_id, lobby_id=lobby.lobby_id if lobby else None,
        slot=question.slot, character=character,
    )
    history = container.tutor_history.recent(
        subject=session.subject, game_id=game.game_id, compare_to=draft
    )
    started = monotonic()
    payload = dict(
        model=lobby.tutor_model if lobby else None,
        user_id=int(session.external_user_id),
        request_id=str(question.request_id),
        game=game.slug,
        rules=guide.api,
        slot=question.slot,
        character=character,
        code=code,
        turn=turn,
        question=prompt,
        goal=goal,
        mode=mode,
        intent=intent,
        history=prompt_history(history, local, editor=(question.slot, character) if draft else None),
    )
    payload = prepare_request(guide, payload)
    reply = check_reply(guide, payload, geekclass.ask(payload))
    # Only retain a verbatim statement from the student, never a model-invented goal.
    proposal = reply.get("goal")
    if mode == "learn" and not standalone and proposal and proposal in prompt:
        goal = proposal
    if reply.get("kind") == "reset":
        goal = ""
    result = dict(
        reply,
        latency_ms=round((monotonic() - started) * 1000),
        queue_ms=queue_ms,
        input_source=(turn or {}).get("source", "reference" if standalone else "question"),
        request_id=str(question.request_id),
        question=prompt,
        goal=goal,
        intent=intent,
        focus_lines=question.focus_lines if not standalone else None,
        slot=question.slot,
        character=character,
        tick=None if standalone else question.tick,
        run_id=None if standalone else question.run_id,
        name=session.nickname,
        created_at=utc_now().isoformat(),
    )
    mark = None
    if draft and reply.get("kind") not in {"reset", "off_topic"}:
        mark = draft.record(payload["turn"].get("inspection"))
    container.tutor_history.add(
        session.subject, game.game_id, lobby.lobby_id if lobby else None, result,
        draft_mark=mark,
    )
    response.headers["Cache-Control"] = "no-store"
    return result


def _validate_check(check, profile):
    try:
        return check_model(profile).model_validate(
            check.model_dump(exclude_unset=True)
        ).model_dump(exclude_unset=True)
    except ValidationError:
        raise InvariantViolationError("Проверка хода не соответствует правилам игры") from None


@router.post("/lobbies/{lobby_id}/tutor/jobs", status_code=202)
@router.post("/single-tasks/{game_id}/tutor/jobs", status_code=202)
def enqueue(
    question: Question,
    request: Request,
    response: Response,
    session: AppSession = Depends(get_current_session),
    container: ServiceContainer = Depends(get_container),
):
    game, lobby, _, mode, guide = context(request, session, container)
    if mode == "off" or (question.intent == "auto" and (not lobby or mode != "learn")):
        raise ForbiddenError("Помощник недоступен")
    question.require_manual_request()
    if question.check:
        _validate_check(question.check, guide.profile)
    history = container.tutor_history
    job = dict(
        game_id=game.game_id,
        lobby_id=lobby.lobby_id if lobby else None,
        question=question.question.strip(),
        request_id=str(question.request_id),
    )
    response.headers["Cache-Control"] = "no-store"
    if not capacity.acquire(blocking=False):
        raise HTTPException(503, "Много вопросов одновременно. Попробуй чуть позже.")
    started = monotonic()

    def process():
        error = None
        try:
            waited = monotonic() - started
            if waited > 85:
                error = "Не удалось дождаться очереди. Повтори вопрос."
            else:
                # Repeat all access checks and load the authoritative snapshot at execution time.
                _ask(question, request, Response(), session, container, queue_ms=round(waited * 1000))
        except HTTPException as exc:
            error = str(exc.detail)
        except (ForbiddenError, InvariantViolationError) as exc:
            error = str(exc)
        except Exception:
            error = "Не удалось получить ответ от GeekClass. Попробуй позже."
        finally:
            capacity.release()
            history.finish(session.subject, job, error)

    try:
        if not history.start(session.subject, job):
            raise HTTPException(409, "Дождись ответа на предыдущий вопрос")
        try:
            workers.submit(process)
        except RuntimeError:
            history.finish(session.subject, job, "Обновление сервера. Повтори вопрос.")
            raise HTTPException(503, "Обновление сервера. Повтори вопрос.") from None
    except Exception:
        capacity.release()
        raise
    return job
