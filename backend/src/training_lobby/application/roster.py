"""Membership and publication inside the lobby mutation boundary."""

import ast
from copy import deepcopy
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from identity.domain.model import UserRole
from shared.kernel import ForbiddenError, InvariantViolationError, NotFoundError, new_id
from team_workspace.domain.model import Team
from training_lobby.domain.model import CrestId, LobbyAccess, LobbyStatus


class RosterAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal[
        "create",
        "create_training",
        "observe",
        "rename",
        "crest",
        "invite",
        "accept",
        "decline",
        "revoke",
        "remove",
        "transfer",
        "leave",
        "disband",
        "choose",
        "draft",
        "publish",
        "queue",
        "stop",
        "demo",
        "refresh_demo",
    ]
    target: str = Field(default="", max_length=280)
    name: str = Field(default="", max_length=48)
    slot: str = Field(default="", max_length=64)
    character: str = Field(default="", max_length=32)
    reserve: bool = False
    crest: CrestId | None = None
    revision: int = Field(default=0, ge=0)
    code: str = Field(default="", max_length=50000)
    team_id: str | None = None


def require(condition, message):
    if not condition:
        raise InvariantViolationError(message)


def validate_source(source, function):
    try:
        tree = ast.parse(source)
        compile(tree, "<bot>", "exec")
    except (SyntaxError, ValueError, RecursionError) as error:
        raise InvariantViolationError(f"Ошибка Python — {error}") from error
    require(
        any(isinstance(node, ast.FunctionDef) and node.name == function for node in tree.body),
        f"Добавьте функцию {function}",
    )


class Roster:
    def __init__(self, lobby, session, catalog, workspace, repository):
        self.lobby = deepcopy(lobby)
        require(lobby.roster is not None, "В этой игре нет совместных команд")
        self.members = self.lobby.roster["members"]
        self.invites = self.lobby.roster["invites"]
        self.actor = session.subject
        self.staff = session.role != UserRole.STUDENT
        self.workspace = workspace
        self.repo = repository
        version = catalog.get_version(lobby.game_id, lobby.game_version_id)
        self.config = version.team_play
        self.slots = version.required_slot_keys
        self.bounds = catalog.get_game(lobby.game_id).match_player_bounds

    def join(self, session, code):
        if self.actor in self.members:
            return
        require(
            self.staff or self.lobby.access != LobbyAccess.CODE or self.lobby.access_code == code,
            "Неверный код доступа к лобби",
        )
        require(
            self.lobby.status in (LobbyStatus.DRAFT, LobbyStatus.OPEN, LobbyStatus.RUNNING),
            "Вход в лобби закрыт",
        )
        self.members[self.actor] = {"name": session.nickname}
        self.repo.save_roster(self.lobby)

    def _member_view(self, uid, member, own, revisions):
        result = deepcopy(member)
        if not self.staff and own != member.get("team_id"):
            return result
        # The individual draft follows its author between teams. A single author
        # controlling the entire lineup has a distinct draft for every position.
        for key, position in result.get("positions", {"": result}).items():
            if role := position.get("character"):
                position["revision"] = revisions.get((uid, role, key), 0)
                if uid == self.actor:
                    position["revision"], position["code"] = self.repo.draft(
                        self.lobby.lobby_id, uid, role, key
                    )
        return result

    def view(self, locked):
        if not self.staff and self.actor not in self.members:
            raise ForbiddenError("Сначала войдите в лобби")
        own = self.lobby.member_team(self.actor)
        teams = []
        revisions = self.repo.draft_revisions(self.lobby.lobby_id)
        people = {uid: self._member_view(uid, member, own, revisions) for uid, member in self.members.items()}
        lineups = self.workspace.lobby_teams(self.lobby)
        # A reserve belongs to its author, never to the public roster.
        me = people.get(self.actor)
        if self.config.get("closed_lineups") and own and me and me.get("slot"):
            programs = lineups[own].role_programs.get(me["slot"], {})
            me["reserves"] = {}
            for role in self.config["character_types"]:
                key = role["key"]
                if key == me.get("character"):
                    continue
                revision, code = self.repo.draft(self.lobby.lobby_id, self.actor, key)
                program = programs.get(key)
                me["reserves"][key] = dict(
                    slot=me["slot"], character=key, revision=revision, code=code,
                    published=program.revision if program else None,
                )
        for tid, state in self.lobby.teams.items():
            team = lineups[tid]
            teams.append(
                dict(
                    id=tid,
                    name=team.name,
                    captain=team.captain_user_id,
                    crest=state.crest,
                    queued=state.ready,
                    training_only=state.training_only,
                    ready=team.compatibility(self.slots).compatible,
                    bot=team.captain_user_id.startswith("bot:"),
                )
            )
        return dict(
            me=self.actor,
            staff=self.staff,
            members=people,
            teams=teams,
            locked=locked,
            size=len(self.slots),
            bounds=self.bounds,
            types=self.config["character_types"],
            closed_lineups=self.config.get("closed_lineups"),
            invites={
                key: item
                for key, item in self.invites.items()
                if item["to"] == self.actor
                or (item["team_id"] == own and lineups[own].captain_user_id == self.actor)
            },
        )

    def read_slot(self, team_id: str, slot: str) -> dict:
        """Read the selected character's current work without exposing it in roster updates."""
        if not self.staff:
            raise ForbiddenError("Программы участников доступны преподавателю и администратору")
        state = self.lobby.teams.get(team_id)
        if state is None or slot not in self.slots:
            raise NotFoundError("Такого персонажа в лобби нет")
        team = self.workspace.get_team(team_id)
        role = team.lineup["characters"].get(slot)
        if not role:
            raise NotFoundError("Участник ещё не выбрал персонажа")
        published = team.slots.get(slot)
        author = team.lineup["authors"].get(slot)
        draft = None
        if author:
            revision, code = self.repo.draft(
                self.lobby.lobby_id, author, role, slot if state.training_only else ""
            )
            if revision and (not published or revision != published.revision):
                draft = {"revision": revision, "code": code}
        return {
            "slot": slot,
            "character": role,
            "author": author,
            "published": {"revision": published.revision, "code": published.code} if published else None,
            "draft": draft,
        }

    def clear_invites(self, *, uid=None, team_id=None):
        for key, invite in list(self.invites.items()):
            if invite["to"] == uid or invite["team_id"] == team_id:
                del self.invites[key]

    def assign(self, team):
        authors = team.lineup["authors"]
        slot = next((key for key in self.slots if key not in authors), None)
        require(slot, "Свободных мест в команде уже нет")
        authors[slot] = self.actor
        self.members[self.actor].update(team_id=team.team_id, slot=slot)
        self.clear_invites(uid=self.actor)
        if len(authors) == len(self.slots):
            self.clear_invites(team_id=team.team_id)

    def unique_name(self, raw, skip=None):
        name = " ".join(raw.split())
        require(
            name
            and all(
                self.workspace.get_team(tid).name.casefold() != name.casefold()
                for tid in self.lobby.teams
                if tid != skip
            ),
            "Укажите уникальное название команды",
        )
        return name

    def apply(self, request, demo=None):
        action, target = request.action, request.target
        lobby = self.lobby
        me = self.members.get(self.actor)
        if me is None and not self.staff:
            raise ForbiddenError("Войдите в лобби")
        own = lobby.member_team(self.actor)
        tid = request.team_id if self.staff and request.team_id else own
        if action == "observe":
            require(self.staff and me and not own, "Сначала выйдите из команды")
            self.clear_invites(uid=self.actor)
            del self.members[self.actor]
            self.repo.save_roster(lobby)
            return
        if action in ("create", "create_training", "demo"):
            training = action == "create_training"
            if training and not self.staff:
                raise ForbiddenError("Тренировочную команду создаёт преподаватель")
            if action == "demo":
                if not self.staff:
                    raise ForbiddenError("Ботов добавляет преподаватель")
                name, codes = demo()
                captain = new_id("bot:demo")
            else:
                require(me is not None and not own, "Нужно быть свободным участником")
                name, captain = request.name, self.actor
            team = Team.create(lobby.game_id, self.unique_name(name), captain)
            tid = team.team_id
            team.lobby_id = lobby.lobby_id
            team.lineup = {"name": team.name, "authors": {}, "characters": {}}
            lobby.join_team(tid, bypass_access_code=True, training_only=training)
            if request.crest and action != "demo":
                lobby.set_crest(tid, request.crest)
            if training:
                self.clear_invites(uid=self.actor)
                roles = dict(zip(self.slots, self.config["demo_lineup"], strict=True))
                me.update(
                    team_id=tid,
                    positions={k: {"slot": k, "character": v} for k, v in roles.items()},
                )
                team.lineup.update(
                    training_only=True,
                    authors=dict.fromkeys(self.slots, self.actor),
                    characters=roles,
                )
            elif action == "create":
                self.assign(team)
            else:
                for slot, character in zip(self.slots, self.config["demo_lineup"]):
                    team.publish(slot, codes[slot])
                    team.lineup["characters"][slot] = character
        elif action in ("accept", "decline", "revoke"):
            invite = self.invites.get(target)
            require(invite, "Приглашение уже недействительно")
            tid = invite["team_id"]
            team = deepcopy(self.workspace.get_team(tid))
            if action == "revoke":
                require(team.captain_user_id == self.actor, "Отозвать приглашение может капитан")
            else:
                require(invite["to"] == self.actor, "Это приглашение для другого участника")
            if action == "accept":
                require(me is not None and not own, "Вы уже в команде")
                self.assign(team)
            else:
                del self.invites[target]
        else:
            require(tid in lobby.teams, "Сначала вступите в команду")
            team = deepcopy(self.workspace.get_team(tid))
            captain = team.captain_user_id == self.actor
            if action in ("choose", "draft", "publish", "leave"):
                require(own == tid, "Можно изменять только своего персонажа")
            elif not captain and not self.staff:
                raise ForbiddenError("Действие доступно капитану")
            training = lobby.teams[tid].training_only
            if training:
                if not self.staff:
                    raise ForbiddenError("Тренировочная команда доступна преподавателю")
                require(
                    action not in ("invite", "remove", "transfer", "leave"),
                    "У этой команды один автор",
                )
            if action in ("choose", "draft", "publish"):
                if training:
                    require(request.slot in me["positions"], "Выберите персонажа команды")
                    me = me["positions"][request.slot]
                else:
                    require(not request.slot, "Можно изменять только своего персонажа")
            authors = team.lineup["authors"]
            characters = team.lineup["characters"]
            if action == "refresh_demo":
                if not self.staff or not team.captain_user_id.startswith("bot:"):
                    raise ForbiddenError("Обновить можно только демонстрационную команду")
                codes = demo()[1]
                for slot in self.slots:
                    if slot not in team.slots or team.slots[slot].code != codes[slot].rstrip() + "\n":
                        team.publish(slot, codes[slot])
                team.lineup["characters"] = dict(zip(self.slots, self.config["demo_lineup"], strict=True))
            elif action == "invite":
                require(
                    target in self.members and not lobby.member_team(target),
                    "Выберите свободного участника лобби",
                )
                require(len(authors) < len(self.slots), "Команда укомплектована")
                invite = {"team_id": tid, "to": target}
                require(invite not in self.invites.values(), "Приглашение уже отправлено")
                self.invites[new_id("invite")] = invite
            elif action == "crest":
                require(not team.captain_user_id.startswith("bot:"), "У бота нет герба")
                require(request.crest, "Выберите герб команды")
                lobby.set_crest(tid, request.crest)
            elif action == "rename":
                team.name = team.lineup["name"] = self.unique_name(request.name, tid)
            elif action in ("remove", "transfer", "leave"):
                uid = self.actor if action == "leave" else target
                require(
                    lobby.member_team(uid) == tid and uid != team.captain_user_id,
                    "Выберите участника команды. Перед выходом капитан передаёт полномочия",
                )
                if action == "transfer":
                    team.captain_user_id = uid
                else:
                    member = self.members[uid]
                    slot = member["slot"]
                    self.members[uid] = {"name": member["name"]}
                    del authors[slot]
                    characters.pop(slot, None)
                    team.slots.pop(slot, None)
                    team.role_programs.pop(slot, None)
            elif action == "disband":
                for uid in set(authors.values()):
                    self.members[uid] = {"name": self.members[uid]["name"]}
                self.clear_invites(team_id=tid)
                lobby.leave_team(tid)
                team.slots.clear()
                team.role_programs.clear()
                authors.clear()
                characters.clear()
            elif action == "choose":
                role = next(
                    (r for r in self.config["character_types"] if r["key"] == request.character),
                    None,
                )
                require(role, "Неизвестный тип персонажа")
                if me.get("character") == request.character:
                    return
                require(
                    not role.get("maximum")
                    or list(characters.values()).count(request.character) < role["maximum"],
                    "Достигнут лимит персонажей этого типа",
                )
                team.switch_character(
                    me["slot"], request.character,
                    keep_programs=bool(self.config.get("closed_lineups")) and not training,
                )
                me["character"] = request.character
                me.pop("published", None)
                if published := team.slots.get(me["slot"]):
                    me["published"] = published.revision
            elif action in ("draft", "publish"):
                if request.reserve:
                    require(
                        not training and self.config.get("closed_lineups")
                        and me.get("character") and me["character"] != request.character
                        and any(r["key"] == request.character for r in self.config["character_types"]),
                        "Запасная программа для этого героя недоступна",
                    )
                else:
                    require(
                        me.get("character") == request.character,
                        "Персонаж изменился, обновите страницу",
                    )
                revision, code = self.repo.draft(lobby.lobby_id, self.actor, request.character, request.slot)
                require(
                    request.revision == revision,
                    "Черновик изменён в другой вкладке. Скопируйте свой код и обновите страницу",
                )
                if action == "draft":
                    self.repo.save_draft(
                        lobby.lobby_id,
                        self.actor,
                        request.character,
                        revision + 1,
                        request.code,
                        request.slot,
                    )
                    return
                validate_source(code, self.config["function"])
                if request.reserve:
                    team.publish_reserve(me["slot"], request.character, code, revision)
                else:
                    team.publish(me["slot"], code).revision = revision
                    me["published"] = revision
        if action in ("accept", "leave", "remove", "choose", "transfer"):
            lobby.mark_ready(tid, False)
        if action == "queue":
            require(
                team.compatibility(self.slots).compatible,
                "Каждому участнику нужно опубликовать код",
            )
            lobby.mark_ready(tid, True)
        if action == "stop":
            lobby.mark_ready(tid, False)
        # A match snapshot must keep the original authors' public names even
        # when the captain later replaces somebody in the same slot.
        team.lineup["names_by_slot"] = {
            slot: self.members[uid]["name"] for slot, uid in team.lineup["authors"].items()
        }
        self.repo.save_roster(lobby, team)
