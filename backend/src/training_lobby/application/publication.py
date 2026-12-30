"""Coalesce concurrent editor writes without relaxing the lobby mutation boundary."""
from concurrent.futures import Future
from copy import copy
from threading import Lock

from shared.kernel import DomainError, ForbiddenError, InvariantViolationError
from training_lobby.application.guard import request_admissions
from training_lobby.application.roster import Roster
from training_lobby.domain.model import LobbyStatus


class CodeEdits:
    """One reader/writer per burst. Other requests wait without holding DB sessions."""

    def __init__(self):
        self._lock = Lock()
        self._pending = {}

    def submit(self, service, lobby_id, session, action, can_access, locked):
        future = Future()
        with self._lock:
            group = self._pending.setdefault(lobby_id, [])
            leader = not group
            group.append((session, action, request_admissions.get().get(lobby_id), future))
            if len(group) == 24:
                del self._pending[lobby_id]
        if leader:
            self._run(service, lobby_id, group, can_access, locked)
        # Each caller renders its own immutable point-in-time view outside the lock.
        return future.result().view(False)

    def _seal(self, lobby_id, group):
        with self._lock:
            if self._pending.get(lobby_id) is group:
                del self._pending[lobby_id]

    def _run(self, service, lobby_id, group, can_access, locked):
        try:
            # The leader's request context cannot authorize the other editors.
            # Capture each admission on its own thread and recheck under the same lock.
            with service._lobby_mutation(lobby_id):
                lobby = service.get_lobby(lobby_id)
                frozen = lobby.status not in (LobbyStatus.DRAFT, LobbyStatus.OPEN, LobbyStatus.RUNNING) or locked()
                # Collect only requests arriving during normal lock acquisition and reads.
                self._seal(lobby_id, group)
                outcomes = []
                state = None
                for session, action, admission, _ in group:
                    try:
                        service.check_admission(lobby, admission)
                        if not can_access(session, lobby):
                            raise ForbiddenError("Для просмотра лобби нужен код входа или участие в лобби")
                        if frozen:
                            raise InvariantViolationError("Состав и программы зафиксированы")
                        if action.action == "draft" and "\x00" in action.code:
                            raise InvariantViolationError("В коде недопустим нулевой байт")
                        if state is None:
                            state = _Changes(service, lobby, {row[0].subject for row in group})
                        editor = state.editor(session)
                        editor.apply(action)
                        state.freeze_view(editor)
                        outcomes.append(editor)
                    except DomainError as exc:
                        # A stale tab or invalid program must not reject another author.
                        outcomes.append(exc)
                if state is not None:
                    state.flush()
        except BaseException as exc:
            self._seal(lobby_id, group)
            for _, _, _, future in group:
                future.set_exception(exc)
            return
        for (_, _, _, future), result in zip(group, outcomes, strict=True):
            if isinstance(result, DomainError):
                future.set_exception(result)
            else:
                future.set_result(result)


class _Changes:
    """Request-local repository for Roster.apply and Roster.view, restricted to code edits."""

    def __init__(self, service, lobby, subjects):
        self.lobby = lobby
        self.repository = service._repository
        self.teams = service._team_workspace.lobby_teams(lobby)
        self.revisions, self.drafts = self.repository.editor_drafts(lobby.lobby_id, subjects)
        self.changed_teams = {}
        self.changed_drafts = {}
        self.publications_to_save = []
        self.catalog = service._game_catalog
        self.template = None

    def editor(self, session):
        if self.template is None:
            self.template = Roster(self.lobby, session, self.catalog, self, self)
        return self.template.for_editor(self.lobby, session)

    def freeze_view(self, editor):
        # Roster replaces edited teams and drafts instead of mutating the old values.
        view = copy(self)
        view.teams = self.teams.copy()
        view.revisions = self.revisions.copy()
        view.drafts = self.drafts.copy()
        editor.repo = editor.workspace = view

    def get_team(self, team_id):
        return self.teams[team_id]

    def lobby_teams(self, lobby):
        return self.teams

    def draft_revisions(self, lobby_id):
        return self.revisions

    def draft(self, lobby_id, subject, character, slot_key=""):
        return self.drafts.get((subject, character, slot_key), (0, ""))

    def save_draft(self, lobby_id, subject, character, revision, code, slot_key=""):
        key = subject, character, slot_key
        self.changed_drafts.setdefault(key, revision - 1)
        self.revisions[key] = revision
        self.drafts[key] = revision, code

    def save_roster(self, lobby, team):
        self.lobby = lobby
        self.changed_teams[team.team_id] = self.teams[team.team_id] = team

    def save_publication(self, row):
        self.publications_to_save.append(row)

    def publication(self, scope, publication_id):
        return self.repository.publication(scope, publication_id)

    def flush(self):
        if self.changed_teams or self.changed_drafts:
            drafts = {key: (old, *self.drafts[key]) for key, old in self.changed_drafts.items()}
            self.repository.save_edits(self.lobby, self.changed_teams.values(), drafts, self.publications_to_save)
