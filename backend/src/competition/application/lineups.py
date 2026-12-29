"""Bridge immutable team publications and the server-owned match ballot."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from competition.domain.lineups import LineupSelection
from competition.domain.model import Competition
from competition.domain.show import ShowPhase
from shared.kernel import ForbiddenError, InvariantViolationError
from team_workspace.application.service import TeamWorkspaceService


@dataclass(frozen=True, slots=True)
class PublishedLineup:
    team_id: str
    authors: dict[str, str]
    defaults: dict[str, str]
    revisions: dict[str, dict[str, int]]


class ClosedLineups:
    def __init__(self, workspace: TeamWorkspaceService) -> None:
        self.workspace = workspace
        # Snapshot IDs are immutable. Repeated private refreshes need metadata,
        # never the source of all the programs on a team.
        self._options = lru_cache(maxsize=128)(self._load_options)

    def _load_options(self, snapshot_id: str) -> PublishedLineup:
        library = self.workspace.get_snapshot(snapshot_id)
        defaults = library.lineup["characters"]
        return PublishedLineup(
            library.team_id, library.lineup.get("authors", {}).copy(), defaults.copy(),
            {
                slot: {key: p.revision for key, p in library.programs_for(slot).items()}
                for slot in defaults
            },
        )

    def freeze(self, competition: Competition, version) -> None:
        rules = competition.lineup_rules
        assert rules
        for tid in competition.eligible_team_ids():
            team = self.workspace.get_team(tid)
            rules.validate(team.lineup.get("characters", {}))
            authors = team.lineup.get("authors", {})
            if not team.captain_user_id.startswith("bot:"):
                individual = list(authors.values())
                if version.team_play.get("captain_fills_vacancies"):
                    individual = [uid for uid in individual if uid != team.captain_user_id]
                if set(authors) != set(rules.slots) or len(set(individual)) != len(individual):
                    raise InvariantViolationError("У каждой программы должен быть автор")
            library = self.workspace.capture(team, version, include_reserves=True)
            entrant = competition.entrants[tid]
            entrant.program_snapshot_id = library.snapshot_id
            if names := library.lineup.get("names_by_slot"):
                entrant.member_names = tuple(names.get(slot, slot) for slot in rules.slots)

    @staticmethod
    def _library_id(competition: Competition, team_id: str) -> str:
        key = competition.entrants[team_id].program_snapshot_id
        if not key:
            raise InvariantViolationError("Программы команды не зафиксированы")
        return key

    def open(self, competition: Competition) -> LineupSelection:
        match = competition.shown_match
        if not competition.lineup_rules or match.selection is not None:
            raise InvariantViolationError("Для этого матча выбор недоступен")
        selection = LineupSelection()
        for tid in match.team_ids:
            library = self._options(self._library_id(competition, tid))
            selection.add(tid, library.defaults, automatic=not library.authors)
        match.selection = selection
        return selection

    def participant(
        self, competition: Competition, team_id: str | None, subject: str
    ) -> tuple[PublishedLineup, str] | None:
        if not competition.lineup_rules or not team_id or team_id not in competition.shown_match.team_ids:
            return None
        library = self._options(self._library_id(competition, team_id))
        for slot, uid in library.authors.items():
            if subject == uid:
                return library, slot
        return None

    def personal_view(
        self, competition: Competition, team_id: str | None, subject: str, now
    ) -> dict | None:
        participant = self.participant(competition, team_id, subject)
        if not participant:
            return None
        library, slot = participant
        match = competition.shown_match
        selection = match.selection
        show = competition.hosted_show
        assert show
        remaining = None
        if show.phase is ShowPhase.SELECTION:
            remaining = max(0, int((show.duration_ms or 0) - show.elapsed_ms(now)))
        return {
            "remaining_ms": remaining,
            "paused": show.paused_at is not None,
            "sealed": bool(selection and selection.sealed),
            "match_id": match.match_id,
            "team_id": library.team_id,
            "slot": slot,
            "programs": library.revisions[slot].copy(),
            "programs_by_slot": {
                key: library.revisions[key].copy()
                for key, uid in library.authors.items() if uid == subject
            },
            "choices": (selection.choices[library.team_id] if selection else library.defaults).copy(),
            "confirmed": list(selection.confirmed[library.team_id]) if selection else [],
        }

    def choose(
        self, competition: Competition, team_id: str | None, subject: str,
        character: str, *, confirm: bool, slot: str | None = None,
    ) -> bool:
        participant = self.participant(competition, team_id, subject)
        if not participant:
            raise ForbiddenError("Выбирать роль могут только участники этого матча")
        library, default_slot = participant
        slot = slot or default_slot
        if library.authors.get(slot) != subject:
            raise ForbiddenError("Можно выбирать только свои программы")
        if character not in library.revisions[slot]:
            raise InvariantViolationError("Эта программа не была опубликована до начала турнира")
        selection = competition.shown_match.selection
        assert selection and competition.lineup_rules
        selection.choose(competition.lineup_rules, library.team_id, slot, character, confirm=confirm)
        return selection.everyone_ready

    def match_snapshots(self, competition: Competition) -> dict[str, str]:
        match = competition.shown_match
        selection = match.selection
        if not selection or not selection.sealed:
            raise InvariantViolationError("Выбор состава ещё не завершён")
        return {
            tid: self.workspace.select_programs(
                self._library_id(competition, tid), selection.choices[tid],
                initiative=selection.initiative_team_id == tid,
            ).snapshot_id
            for tid in match.team_ids
        }
