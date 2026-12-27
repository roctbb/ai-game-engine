"""Apply the same admission to direct API routes and the browser UI."""
from __future__ import annotations

import hashlib
import json

from fastapi import Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from app.auth import get_current_session
from app.dependencies import ServiceContainer, get_container
from identity.domain.model import AppSession, UserRole
from shared.kernel import ForbiddenError
from training_lobby.application.guard import request_admissions
from training_lobby.domain.model import LobbyStatus


async def require_guard_network(request: Request, session: AppSession = Depends(get_current_session),
                                container: ServiceContainer = Depends(get_container)):
    params = request.path_params
    path = request.url.path
    if session.role in {UserRole.TEACHER, UserRole.ADMIN} and not params.get("lobby_id"):
        yield
        return
    safe_exit = path.endswith(("/stop", "/leave", "/cancel"))
    lobby_ids: list[str] = []
    if params.get("lobby_id") and not safe_exit and "/guard/" not in path:
        lobby_ids = [params["lobby_id"]]
    elif params.get("team_id") and request.method == "PUT":
        team = await run_in_threadpool(container.team_workspace.get_team, params["team_id"])
        if session.role is UserRole.STUDENT and team.captain_user_id != session.nickname:
            raise ForbiddenError("Можно изменять только свою команду")
        lobby_ids = [lobby.lobby_id for lobby in await run_in_threadpool(container.training_lobby.list_lobbies)
                     if params["team_id"] in lobby.teams and lobby.fair_mode and lobby.status not in {LobbyStatus.STOPPED, LobbyStatus.CLOSED}]
    elif params.get("run_id") and path.endswith("/queue"):
        run = await run_in_threadpool(container.execution.get_run, params["run_id"])
        if run.lobby_id:
            if run.run_kind.value == "competition_match":
                competition = await run_in_threadpool(container.competition.get_competition, run.lobby_id)
                lobby_ids = [competition.lobby_id] if competition.lobby_id else []
            else:
                lobby_ids = [run.lobby_id]
    admissions = {}
    challenges = []
    try:
        proofs = json.loads(request.headers.get("X-Guard-Admissions", "{}"))
        if not isinstance(proofs, dict):
            raise ValueError()
    except (ValueError, TypeError):
        raise ForbiddenError("Некорректное подтверждение учебной сети") from None
    for lobby_id in lobby_ids:
        lobby = await run_in_threadpool(container.training_lobby.get_lobby, lobby_id)
        if not lobby.fair_mode:
            # Remember even disabled conditions so a concurrent enable cannot admit a guest.
            admissions[lobby_id] = (lobby.guard_version, lobby.guard_room_id, lobby.guard_actor_id)
            continue
        if session.role in {UserRole.TEACHER, UserRole.ADMIN}:
            if path.endswith(("/join", "/play", "/ready")):
                def staff_admission():
                    with container.training_lobby._lobby_mutation(lobby_id):
                        current = container.training_lobby.get_lobby(lobby_id)
                        current.guard_bindings[current.actor(session)] = {"staff": True}
                        container.training_lobby._repository.save(current)
                await run_in_threadpool(staff_admission)
            continue
        if request.method == "GET" and lobby.status in {LobbyStatus.STOPPED, LobbyStatus.CLOSED}:
            continue
        if params.get("team_id"):
            team = await run_in_threadpool(container.team_workspace.get_team, params["team_id"])
            if team.captain_user_id != session.nickname:
                raise ForbiddenError("Участник может управлять только своей командой")
        if path.endswith("/stream"):
            from training_lobby.application.guard import team_has_network
            binding = lobby.guard_bindings.get(lobby.actor(session), {})
            if binding.get("app_session_id") != session.session_id or not team_has_network(lobby, lobby.actor(session)):
                raise ForbiddenError("Подтвердите учебную сеть, открыв лобби заново.")
            continue
        # A proof authorizes this exact payload, URL and app session, for one operation.
        operation = request.method + " " + path + "?" + request.url.query + " " + hashlib.sha256(await request.body()).hexdigest()
        proof = proofs.get(lobby_id, {})
        if not isinstance(proof, dict) or not isinstance(proof.get("proof_ids", []), list):
            raise ForbiddenError("Некорректное подтверждение учебной сети")
        challenge = await run_in_threadpool(container.guard.authorize, lobby_id, session, operation,
                                          proof.get("ticket") or request.headers.get("X-Guard-Ticket"),
                                          proof.get("proof_ids") or request.headers.get("X-Guard-Proofs", "").split(","),
                                          cacheable=request.method == "GET")
        if challenge:
            challenges.append({**challenge, "lobby_id": lobby_id})
        admissions[lobby_id] = (lobby.guard_version, lobby.guard_room_id, lobby.guard_actor_id)
    if challenges:
        detail = challenges[0] if len(challenges) == 1 else {"code": "guard_proof_required", "challenges": challenges}
        raise HTTPException(428, detail=detail, headers={"Cache-Control": "no-store"})
    token = request_admissions.set(admissions)
    try:
        yield
    finally:
        request_admissions.reset(token)
