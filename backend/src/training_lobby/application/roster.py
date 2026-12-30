"""Membership and publication inside the lobby mutation boundary."""

import ast
from copy import copy, deepcopy
from dataclasses import replace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from identity.domain.model import UserRole
from shared.kernel import ForbiddenError, InvariantViolationError, NotFoundError, StaleDraftError, new_id, utc_now
from team_workspace.domain.model import RoleProgram, Team, TeamSlotCode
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
        "restore",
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
    published_revision: int | None = Field(default=None, ge=1)
    publication_id: int | None = Field(default=None, ge=0)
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


def validate_role_source(source: str, config: dict, character: str, slot: str) -> None:
    function = (config.get("role_functions", {}).get(character)
                or config.get("slot_functions", {}).get(slot)
                or config["function"])
    validate_source(source, function)


def cover_draft_key(slot: str) -> str:
    # Separate from both the author's personal draft and staff practice drafts.
    return f"cover:{slot}"


def is_published_draft(program: TeamSlotCode | RoleProgram | None, revision: int) -> bool:
    # Older publications used the draft revision as their public version.
    return program is not None and revision == (program.draft_revision or program.revision)


class Roster:
    def __init__(self, lobby, session, catalog, workspace, repository):
        self._bind(lobby, session)
        self.workspace = workspace
        self.repo = repository
        version = catalog.get_version(lobby.game_id, lobby.game_version_id)
        self.config = version.team_play
        self.slots = version.required_slot_keys
        self.bounds = catalog.get_game(lobby.game_id).match_player_bounds

    def for_editor(self, lobby, session):
        editor = copy(self)
        editor._bind(lobby, session)
        return editor

    def _bind(self, lobby, session):
        self.lobby = deepcopy(lobby)
        require(lobby.roster is not None, "В этой игре нет совместных команд")
        self.members = self.lobby.roster["members"]
        self.invites = self.lobby.roster["invites"]
        self.actor = session.subject
        self.staff = session.role != UserRole.STUDENT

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

    def _vacancies(self, team):
        # A captain can write several programs but occupies just one seat.
        occupied = {
            m["slot"] for m in self.members.values()
            if m.get("team_id") == team.team_id and m.get("slot")
        }
        return [slot for slot in self.slots if slot not in occupied]

    def _member_view(self, uid, member, own, revisions, lineups):
        result = deepcopy(member)
        if not self.staff and own != member.get("team_id"):
            return result
        team = lineups.get(member.get("team_id"))
        # The individual draft follows its author between teams. A single author
        # controlling the entire lineup has a distinct draft for every position.
        positions = dict(result.get("positions", {"": result}))
        for slot, position in result.get("covers", {}).items():
            positions[cover_draft_key(slot)] = position
        for key, position in positions.items():
            if role := position.get("character"):
                position["revision"] = revisions.get((uid, role, key), 0)
                if uid == self.actor:
                    position["revision"], position["code"] = self.repo.draft(
                        self.lobby.lobby_id, uid, role, key
                    )
                if team and position.get("published"):
                    position["draft_published"] = is_published_draft(
                        team.slots.get(position["slot"]), position["revision"]
                    )
        return result

    def view(self, locked):
        if not self.staff and self.actor not in self.members:
            raise ForbiddenError("Сначала войдите в лобби")
        own = self.lobby.member_team(self.actor)
        teams = []
        revisions = self.repo.draft_revisions(self.lobby.lobby_id)
        lineups = self.workspace.lobby_teams(self.lobby)
        people = {uid: self._member_view(uid, member, own, revisions, lineups) for uid, member in self.members.items()}
        me = people.get(self.actor)
        if own and me and me.get("slot"):
            team = lineups[own]
            if self.config.get("captain_fills_vacancies") and team.captain_user_id == self.actor:
                for slot in self._vacancies(team):
                    me.setdefault("covers", {}).setdefault(slot, {"slot": slot})
            if self.config.get("closed_lineups"):
                self._add_reserves(team, me, "")
                for slot, position in me.get("covers", {}).items():
                    if position.get("character"):
                        self._add_reserves(team, position, cover_draft_key(slot))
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
            captain_fills_vacancies=self.config.get("captain_fills_vacancies", False),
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

    def _add_reserves(self, team, position, draft_key):
        # A reserve belongs to its author, never to the public roster.
        slot = position["slot"]
        programs = team.role_programs.get(slot, {})
        position["reserves"] = {}
        for role in self.config["character_types"]:
            key = role["key"]
            if key == position.get("character"):
                continue
            revision, code = self.repo.draft(self.lobby.lobby_id, self.actor, key, draft_key)
            program = programs.get(key)
            position["reserves"][key] = dict(
                slot=slot, character=key, revision=revision, code=code,
                published=program.revision if program else None,
                draft_published=is_published_draft(program, revision),
            )

    def _scope(self, team_id: str, slot: str, character: str) -> dict:
        return dict(lobby_id=self.lobby.lobby_id, team_id=team_id, subject=self.actor,
                    slot=slot, character=character)

    def _own_publication(self, team_id: str | None, slot: str, character: str):
        if not team_id or self.lobby.member_team(self.actor) != team_id:
            raise ForbiddenError("Можно открыть только свою публикацию")
        team = self.workspace.get_team(team_id)
        if team.lineup["authors"].get(slot) != self.actor:
            raise ForbiddenError("Можно открыть только свою публикацию")
        current_role = team.lineup["characters"].get(slot)
        primary = current_role == character
        require(current_role and (primary or (
            self.config.get("closed_lineups") and not self.lobby.teams[team_id].training_only
            and any(r["key"] == character for r in self.config["character_types"])
        )), "Роль изменилась, обновите страницу")
        program = team.slots.get(slot) if primary else team.role_programs.get(slot, {}).get(character)
        return team, program, primary, self._scope(team_id, slot, character)

    def _version(self, scope, program, publication_id):
        if publication_id == 0 and program:
            return dict(revision=program.revision, code=program.code)
        if publication_id and (saved := self.repo.publication(scope, publication_id)):
            return saved
        raise NotFoundError("Публикация не найдена")

    def read_publication(self, team_id: str, slot: str, character: str, publication_id: int | None) -> dict:
        _, program, _, scope = self._own_publication(team_id, slot, character)
        versions = self.repo.publications(scope)
        current_id = None
        if program:
            # Also show a live publication created by a pre-history server during rollout.
            if (versions and versions[0]["revision"] == program.revision
                    and self._version(scope, program, versions[0]["id"])["code"] == program.code):
                current_id = versions[0]["id"]
            else:
                current_id = 0
                versions.insert(0, dict(id=0, revision=program.revision, origin="legacy", recorded_at=None))
        if not versions:
            return dict(versions=[], current_id=None, selected_id=None, code=None)
        selected_id = versions[0]["id"] if publication_id is None else publication_id
        selected = self._version(scope, program, selected_id)
        return dict(versions=versions, current_id=current_id, selected_id=selected_id, code=selected["code"])

    def _restore(self, request: RosterAction):
        slot, role = request.slot, request.character
        team, program, primary, scope = self._own_publication(request.team_id, slot, role)
        require((program.revision if program else None) == request.published_revision and primary != request.reserve,
                "Публикация изменилась. Откройте её заново.")
        member = self.members[self.actor]
        if self.lobby.teams[team.team_id].training_only:
            key = slot
        elif slot == member.get("slot"):
            key = ""
        else:
            require(slot in member.get("covers", {}), "Место в команде изменилось")
            key = cover_draft_key(slot)
        revision, _ = self.repo.draft(self.lobby.lobby_id, self.actor, role, key)
        if revision != request.revision:
            raise StaleDraftError()
        source = self._version(scope, program, request.publication_id)
        same = program is not None and program.code == source["code"]
        if same and is_published_draft(program, revision):
            return
        self.repo.save_draft(self.lobby.lobby_id, self.actor, role, revision + 1, source["code"], key)
        if not same:
            return
        # Link the new draft to the same publication without publishing another version.
        team = deepcopy(team)
        linked = replace(program, draft_revision=revision + 1)
        if primary:
            team.slots[slot] = linked
        else:
            team.role_programs[slot][role] = linked
        self.repo.save_roster(self.lobby, team)

    def read_slot(self, team_id: str, slot: str) -> dict:
        """Read the selected character's current work without exposing it in roster updates."""
        if not self.staff:
            raise ForbiddenError("Программы участников доступны преподавателю и администратору")
        state = self.lobby.teams.get(team_id)
        if state is None or slot not in self.slots:
            raise NotFoundError("Такой роли в лобби нет")
        team = self.workspace.get_team(team_id)
        role = team.lineup["characters"].get(slot)
        if not role:
            raise NotFoundError("Участник ещё не выбрал роль")
        published = team.slots.get(slot)
        author = team.lineup["authors"].get(slot)
        draft = None
        if author:
            key = slot if state.training_only else ""
            if slot in self.members[author].get("covers", {}):
                key = cover_draft_key(slot)
            revision, code = self.repo.draft(self.lobby.lobby_id, author, role, key)
            if revision and not is_published_draft(published, revision):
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

    def _clear_slot(self, team, slot):
        team.lineup["authors"].pop(slot, None)
        team.lineup["characters"].pop(slot, None)
        team.slots.pop(slot, None)
        team.role_programs.pop(slot, None)
        captain = self.members[team.captain_user_id]
        if covers := captain.get("covers"):
            covers.pop(slot, None)
            if not covers:
                del captain["covers"]

    def assign(self, team):
        authors = team.lineup["authors"]
        vacancies = self._vacancies(team)
        require(vacancies, "Свободных мест в команде уже нет")
        # Prefer an untouched seat, then an unpublished one. Never transfer code.
        slot = min(vacancies, key=lambda key: (key in team.slots, key in authors))
        self._clear_slot(team, slot)
        authors[slot] = self.actor
        self.members[self.actor].update(team_id=team.team_id, slot=slot)
        self.clear_invites(uid=self.actor)
        if len(vacancies) == 1:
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
        if action == "restore":
            return self._restore(request)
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
                require(own == tid, "Можно изменять только свою программу")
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
            draft_key = request.slot
            if action in ("choose", "draft", "publish"):
                if training:
                    require(request.slot in me["positions"], "Выберите место в команде")
                    me = me["positions"][request.slot]
                elif request.slot:
                    require(
                        captain and self.config.get("captain_fills_vacancies")
                        and request.slot in self._vacancies(team),
                        "Капитан может писать код только за свободные места",
                    )
                    draft_key = cover_draft_key(request.slot)
                    me = me.setdefault("covers", {}).setdefault(request.slot, {"slot": request.slot})
                    team.lineup["authors"][request.slot] = self.actor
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
                require(team.captain_user_id in self.members and self._vacancies(team), "Команда укомплектована")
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
                    for slot in self._vacancies(team):
                        self._clear_slot(team, slot)
                    team.captain_user_id = uid
                else:
                    member = self.members[uid]
                    slot = member["slot"]
                    self.members[uid] = {"name": member["name"]}
                    self._clear_slot(team, slot)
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
                require(role, "Неизвестная роль")
                if me.get("character") == request.character:
                    return
                require(
                    not role.get("maximum")
                    or list(characters.values()).count(request.character) < role["maximum"],
                    "Лимит этой роли исчерпан",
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
                        "Для этой роли недоступна запасная программа",
                    )
                else:
                    require(
                        me.get("character") == request.character,
                        "Роль изменилась, обновите страницу",
                    )
                revision, code = self.repo.draft(lobby.lobby_id, self.actor, request.character, draft_key)
                if request.revision != revision:
                    raise StaleDraftError()
                if action == "draft":
                    self.repo.save_draft(
                        lobby.lobby_id,
                        self.actor,
                        request.character,
                        revision + 1,
                        request.code,
                        draft_key,
                    )
                    return
                slot = me["slot"]
                current = (team.role_programs.get(slot, {}).get(request.character)
                           if request.reserve else team.slots.get(slot))
                if is_published_draft(current, revision):
                    return
                validate_role_source(code, self.config, request.character, slot)
                if request.reserve:
                    team.publish_reserve(slot, request.character, code, revision)
                    program = team.role_programs[slot][request.character]
                else:
                    program = team.publish(slot, code, draft_revision=revision)
                    me["published"] = program.revision
                self.repo.save_publication(dict(
                    **self._scope(tid, slot, request.character), revision=program.revision,
                    code=program.code, origin="published", recorded_at=utc_now(),
                ))
        if action in ("accept", "leave", "remove", "choose", "transfer"):
            lobby.mark_ready(tid, False)
        if action == "queue":
            require(
                team.compatibility(self.slots).compatible,
                "Опубликуйте код для каждого места в команде",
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
