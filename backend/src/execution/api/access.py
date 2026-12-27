from __future__ import annotations

from app.dependencies import ServiceContainer
from execution.domain.model import Run, RunKind
from identity.domain.model import AppSession, UserRole
from shared.kernel import ForbiddenError, NotFoundError
from training_lobby.domain.model import LobbyAccess

_PRIVATE_EVENTS = {"bot_print", "print", "stdout", "bot_stdout", "console", "bot_error",
                   "compile_error", "runtime_error", "debug_snapshot", "debug_limit", "bot_crash", "bot_timeout"}


def player_names(container: ServiceContainer, lobby_id: str | None, lineup: dict) -> dict[str, str]:
    """Public labels only. Legacy snapshots still identify the original author of each slot."""
    authors = lineup.get("authors", {})
    if "names_by_slot" in lineup:
        return {slot: name for slot, name in lineup["names_by_slot"].items() if slot in authors}
    if not lobby_id or not authors:
        return {}
    try:
        lobby = container.training_lobby.get_lobby(lobby_id)
    except NotFoundError:
        return {}
    members = (lobby.roster or {}).get("members", {})
    return {slot: members[uid]["name"] for slot, uid in authors.items() if uid in members}


def public_frame(value: object) -> object:
    """A projector has no diagnostic privileges, even when opened by a teacher."""
    if isinstance(value, list):
        return [public_frame(item) for item in value
                if not (isinstance(item, dict) and item.get("type") in _PRIVATE_EVENTS)]
    if not isinstance(value, dict):
        return value
    return {key: public_frame(item) for key, item in value.items() if key not in {
        "codes_by_slot", "source_code", "compile_error", "opponent_compile_error",
        "compile_errors", "traceback", "prints", "logs", "stdout", "console",
    }}


def visible_result_payload(
    container: ServiceContainer, session: AppSession, run: Run, payload: dict[str, object],
) -> dict[str, object]:
    """Keep the public game replay while returning diagnostics only to their author."""
    if session.role is not UserRole.STUDENT or run.run_kind is RunKind.SINGLE_TASK:
        return payload
    own_teams = {team.team_id for team in container.team_workspace.list_teams_by_game_and_captain(
        game_id=run.game_id, captain_user_id=session.nickname,
    )}
    aliases = set(own_teams)
    match = container.execution.get_match_execution_for_run(run, include_result_payload=False)
    ordered_teams = [container.execution.get_run(run_id, include_result_payload=False).team_id for run_id in match.run_ids] if match else []
    metrics = payload.get("metrics")
    slots = metrics.get("active_slots") if isinstance(metrics, dict) else None
    if not isinstance(slots, list) and isinstance(metrics, dict) and isinstance(metrics.get("slot_scores"), dict):
        slots = list(metrics["slot_scores"])
    if isinstance(slots, list) and len(slots) == len(ordered_teams):
        aliases.update(str(slot) for slot, team_id in zip(slots, ordered_teams) if team_id in own_teams)
    # Connect-five predates team-scoped diagnostics and uses two fixed source slots.
    is_connect5 = bool(ordered_teams) and container.game_catalog.get_game(run.game_id).slug == "ttt_connect5_v1"
    legacy_errors = set()
    if is_connect5:
        if ordered_teams[0] in own_teams:
            aliases.update({"bot", "player", "1"})
            if isinstance(metrics, dict) and metrics.get("compile_error"):
                legacy_errors.add(str(metrics["compile_error"]))
        if len(ordered_teams) > 1 and ordered_teams[1] in own_teams:
            aliases.update({"_enemy_bot", "enemy", "-1"})
            if isinstance(metrics, dict) and metrics.get("opponent_compile_error"):
                legacy_errors.add(str(metrics["opponent_compile_error"]))
    for team_id in own_teams:
        aliases.update({f"{team_id}:driver", f"{team_id}:support"})
    players = metrics.get("players") if isinstance(metrics, dict) else None
    if isinstance(players, list):
        for player in players:
            if isinstance(player, dict) and player.get("team_id") in own_teams:
                aliases.update(str(player[key]) for key in ("id", "key", "role") if player.get(key) is not None)

    authors = {}
    if payload.get("events") and container.game_catalog.get_version(run.game_id, run.snapshot_version_id or run.target_version_id).team_play:
        for rid in match.run_ids if match else (run.run_id,):
            participant = container.execution.get_run(rid, include_result_payload=False)
            if participant.snapshot_id:
                snapshot = container.team_workspace.get_snapshot(participant.snapshot_id)
                authors[participant.team_id] = snapshot.lineup.get("authors", {})

    def owned(item: dict[str, object]) -> bool:
        if authors:
            return authors.get(item.get("team_id"), {}).get(item.get("slot_key")) == session.subject
        actor = item.get("team_id") or item.get("role") or item.get("slot") or item.get("slot_key")
        return str(actor) in aliases or (not actor and item.get("type") == "compile_error" and str(item.get("message")) in legacy_errors)

    def clean(value: object) -> object:
        if isinstance(value, list):
            return [clean(item) for item in value if not (
                isinstance(item, dict) and item.get("type") in _PRIVATE_EVENTS and not owned(item)
            )]
        if not isinstance(value, dict):
            return value
        result = {}
        if value.get("type") == "compile_error" and not (value.get("team_id") or value.get("role") or value.get("slot")) and str(value.get("message")) in legacy_errors:
            result["team_id"] = next((team for team in ordered_teams if team in own_teams), run.team_id)
        for key, item in value.items():
            if key in {"codes_by_slot", "source_code", "compile_error", "opponent_compile_error", "traceback"}:
                continue
            if key == "compile_errors" and isinstance(item, dict):
                result[key] = {role: message for role, message in item.items() if str(role) in aliases}
            elif key in {"prints", "logs", "stdout", "console"}:
                result[key] = [clean(line) for line in item if isinstance(line, dict) and owned(line)] if isinstance(item, list) else []
            else:
                result[key] = clean(item)
        return result

    result = clean(payload)
    assert isinstance(result, dict)
    cleaned_metrics = result.get("metrics")
    if isinstance(cleaned_metrics, dict):
        if legacy_errors:
            cleaned_metrics["compile_error"] = next(iter(legacy_errors))
        errors = cleaned_metrics.get("bot_errors_by_team")
        if isinstance(errors, dict):
            own_errors = {team: count for team, count in errors.items() if team in own_teams}
            cleaned_metrics["bot_errors_by_team"] = own_errors
            cleaned_metrics["bot_errors"] = sum(count for count in own_errors.values() if isinstance(count, int))
    return result


def ensure_run_published(container: ServiceContainer, run: Run) -> None:
    if not container.competition.published_runs([run]):
        raise ForbiddenError("Повтор откроется после показа матча ведущим")


def ensure_can_view_run(container: ServiceContainer, session: AppSession, run: Run) -> None:
    ensure_run_published(container, run)
    if session.role in {UserRole.TEACHER, UserRole.ADMIN}:
        return
    if run.requested_by == session.nickname:
        return
    try:
        team = container.team_workspace.get_team(run.team_id)
        if not team.lobby_id and team.captain_user_id == session.nickname:
            return
    except NotFoundError:
        pass

    if run.run_kind is RunKind.TRAINING_MATCH and run.lobby_id:
        try:
            lobby = container.training_lobby.get_lobby(run.lobby_id)
            if lobby.access is LobbyAccess.PUBLIC or session.subject in (lobby.roster or {}).get("members", {}):
                return
            if container.training_lobby.find_user_team_in_lobby(
                lobby_id=run.lobby_id,
                user_id=session.nickname,
            ):
                return
        except NotFoundError:
            pass

    if run.run_kind is RunKind.COMPETITION_MATCH and run.lobby_id:
        try:
            competition = container.competition.get_competition(run.lobby_id)
            if competition.lobby_id:
                lobby = container.training_lobby.get_lobby(competition.lobby_id)
                if lobby.access is LobbyAccess.PUBLIC or session.subject in (lobby.roster or {}).get("members", {}):
                    return
            user_teams = container.team_workspace.list_teams_by_game_and_captain(
                game_id=run.game_id,
                captain_user_id=session.nickname,
            )
            if any(team.team_id in competition.entrants for team in user_teams):
                return
            if competition.lobby_id and container.training_lobby.find_user_team_in_lobby(
                lobby_id=competition.lobby_id,
                user_id=session.nickname,
            ):
                return
        except NotFoundError:
            pass

    raise ForbiddenError("Просматривать этот запуск может только участник, преподаватель или админ")
