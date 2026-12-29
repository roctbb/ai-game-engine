from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
from threading import RLock, local
from typing import Any, Callable

from competition.application.repositories import CompetitionRepository
from competition.application.lineups import ClosedLineups
from competition.domain.lineups import LineupRules
from competition.application.presentation import as_utc, results_revealed, schedule_round_show
from competition.domain.show import ShowPhase
from competition.domain.model import (
    Competition,
    CompetitionCodePolicy,
    CompetitionFormat,
    CompetitionMatch,
    CompetitionMatchStatus,
    CompetitionPresentationMode,
    CompetitionRound,
    CompetitionStatus,
    TieBreakPolicy,
)
from execution.application.service import CreateRunInput, ExecutionService
from execution.domain.model import Run, RunKind, RunStatus
from execution.domain.result_payload import compact_result_payload, longest_replay
from game_catalog.application.service import GameCatalogService
from shared.kernel import InvariantViolationError, NotFoundError, new_id, utc_now
from team_workspace.application.service import TeamWorkspaceService


@dataclass(slots=True)
class CreateCompetitionInput:
    game_id: str
    title: str
    format: CompetitionFormat
    tie_break_policy: TieBreakPolicy
    code_policy: CompetitionCodePolicy
    advancement_top_k: int
    match_size: int
    lobby_id: str | None = None
    presentation_mode: CompetitionPresentationMode = CompetitionPresentationMode.INSTANT
    version_id: str | None = None
    closed_lineups: bool = False


@dataclass(slots=True)
class ResolveTieInput:
    round_index: int
    match_id: str
    advanced_team_ids: list[str]


@dataclass(slots=True)
class _MatchOutcome:
    scores_by_team: dict[str, float]
    placements_by_team: dict[str, int]
    advanced_team_ids: list[str]
    requires_manual_tiebreak: bool = False
    tiebreak_reason: str | None = None


_TERMINAL_STATUSES = {
    RunStatus.FINISHED,
    RunStatus.FAILED,
    RunStatus.TIMEOUT,
    RunStatus.CANCELED,
}
_ACTIVE_STATUSES = {
    RunStatus.CREATED,
    RunStatus.QUEUED,
    RunStatus.RUNNING,
}
_ACTIVE_COMPETITION_STATUSES = {
    CompetitionStatus.RUNNING,
    CompetitionStatus.PAUSED,
    CompetitionStatus.COMPLETED,
}


def _ensure_competition_match_size_is_allowed(
    *,
    min_players: int,
    max_players: int,
    match_size: int,
) -> None:
    if match_size < min_players or match_size > max_players:
        raise InvariantViolationError(
            f"match_size должен быть в диапазоне {min_players}-{max_players} для выбранной игры"
        )


class CompetitionService:
    def __init__(
        self,
        repository: CompetitionRepository,
        game_catalog: GameCatalogService,
        team_workspace: TeamWorkspaceService,
        execution: ExecutionService,
        mutation_lock_client: Any = None,
        lobby_network_checker: Callable[[str, str], bool] | None = None,
    ) -> None:
        self._repository = repository
        self._game_catalog = game_catalog
        self._team_workspace = team_workspace
        self._lineups = ClosedLineups(team_workspace)
        self._execution = execution
        self._mutation_locks: dict[str, RLock] = {}
        self._mutation_local = local()
        self._mutation_lock_client = mutation_lock_client
        self._lobby_network_checker = lobby_network_checker

    def create_competition(self, data: CreateCompetitionInput) -> Competition:
        if data.format == CompetitionFormat.BALANCED_SERIES:
            if not data.lobby_id or data.code_policy != CompetitionCodePolicy.LOCKED_ON_START or data.tie_break_policy != TieBreakPolicy.SHARED_ADVANCEMENT:
                raise InvariantViolationError("Для серии нужны лобби, фиксация кода на старте и разделение мест")
        elif data.format is not CompetitionFormat.SINGLE_ELIMINATION:
            raise InvariantViolationError(
                "В текущей версии поддерживается только single_elimination"
            )
        game = self._game_catalog.get_game(data.game_id)
        if data.tie_break_policy is TieBreakPolicy.REPLAY_THEN_SHARED and not self._game_catalog.features_for(game.slug).replay_draws:
            raise InvariantViolationError("Игра не поддерживает переигровку при ничьей")
        if not game.is_multiplayer:
            raise InvariantViolationError("Соревнование можно создать только для multiplayer игры")
        min_players, max_players = game.match_player_bounds
        _ensure_competition_match_size_is_allowed(
            min_players=min_players,
            max_players=max_players,
            match_size=data.match_size,
        )
        competition = Competition.create(
            game_id=game.game_id,
            game_version_id=data.version_id or game.active_version.version_id,
            title=data.title,
            format=data.format,
            tie_break_policy=data.tie_break_policy,
            code_policy=data.code_policy,
            advancement_top_k=data.advancement_top_k,
            min_match_size=min_players,
            match_size=data.match_size,
            lobby_id=data.lobby_id,
            presentation_mode=data.presentation_mode,
        )
        if data.closed_lineups:
            version = self._game_catalog.get_version(competition.game_id, competition.game_version_id)
            competition.lineup_rules = LineupRules.from_version(
                version,
                hosted_series=data.format is CompetitionFormat.BALANCED_SERIES
                and data.presentation_mode is CompetitionPresentationMode.HOSTED,
            )
        self._repository.save(competition)
        return competition

    def competition_labels(self, ids: set[str]) -> dict[str, tuple[str, str | None]]:
        return self._repository.competition_labels(ids) if ids else {}

    def list_competitions(self, lobby_id: str | None = None) -> list[Competition]:
        if lobby_id is not None:
            return self._repository.list_by_lobby(lobby_id)
        return self._repository.list()

    def get_competition(self, competition_id: str) -> Competition:
        competition = self._repository.get(competition_id)
        if competition is None:
            raise NotFoundError(f"Соревнование {competition_id} не найдено")
        return competition

    def update_competition(
        self,
        competition_id: str,
        *,
        title: str | None = None,
        tie_break_policy: TieBreakPolicy | None = None,
        code_policy: CompetitionCodePolicy | None = None,
        advancement_top_k: int | None = None,
        match_size: int | None = None,
        presentation_mode: CompetitionPresentationMode | None = None,
    ) -> Competition:
        competition = self.get_competition(competition_id)
        if competition.status is not CompetitionStatus.DRAFT:
            raise InvariantViolationError(
                "Редактирование соревнования доступно только в статусе draft"
            )
        if competition.lineup_rules and (
            presentation_mode not in (None, CompetitionPresentationMode.HOSTED)
            or code_policy not in (None, CompetitionCodePolicy.LOCKED_ON_START)
            or tie_break_policy not in (None, TieBreakPolicy.SHARED_ADVANCEMENT)
        ):
            raise InvariantViolationError("Закрытый выбор требует показа с ведущим и фиксации кода")

        if title is not None:
            normalized_title = title.strip()
            if not normalized_title:
                raise InvariantViolationError("title не может быть пустым")
            competition.title = normalized_title
        if tie_break_policy is not None:
            if tie_break_policy is TieBreakPolicy.REPLAY_THEN_SHARED and not self._game_catalog.features_for(
                self._game_catalog.get_game(competition.game_id).slug
            ).replay_draws:
                raise InvariantViolationError("Игра не поддерживает переигровку при ничьей")
            competition.tie_break_policy = tie_break_policy
        if code_policy is not None:
            competition.code_policy = code_policy
        if presentation_mode is not None:
            competition.presentation_mode = presentation_mode
        if advancement_top_k is not None:
            if advancement_top_k < 1:
                raise InvariantViolationError("advancement_top_k должен быть >= 1")
            competition.advancement_top_k = advancement_top_k
        if match_size is not None:
            game = self._game_catalog.get_game(competition.game_id)
            min_players, max_players = game.match_player_bounds
            _ensure_competition_match_size_is_allowed(
                min_players=min_players,
                max_players=max_players,
                match_size=match_size,
            )
            competition.min_match_size = min_players
            competition.match_size = match_size
        if competition.advancement_top_k > competition.match_size:
            raise InvariantViolationError("advancement_top_k не может быть больше match_size")

        self._repository.save(competition)
        return competition

    def assert_team_code_can_be_updated(self, team_id: str) -> None:
        for competition in self._repository.list():
            if team_id not in competition.entrants:
                continue
            if competition.status is CompetitionStatus.FINISHED:
                continue
            if competition.code_policy is CompetitionCodePolicy.LOCKED_ON_REGISTRATION:
                raise InvariantViolationError(
                    "Код заблокирован политикой соревнования: locked_on_registration"
                )
            if (
                competition.code_policy is CompetitionCodePolicy.LOCKED_ON_START
                and competition.status in _ACTIVE_COMPETITION_STATUSES
            ):
                raise InvariantViolationError(
                    "Код заблокирован политикой соревнования: locked_on_start"
                )
            if competition.code_policy is CompetitionCodePolicy.ALLOWED_BETWEEN_MATCHES:
                if self._team_has_running_competition_match(
                    competition=competition, team_id=team_id
                ):
                    raise InvariantViolationError(
                        "Код можно менять только между матчами соревнования"
                    )
                active_runs = self._execution.list_runs(
                    team_id=team_id,
                    lobby_id=competition.competition_id,
                    run_kind=RunKind.COMPETITION_MATCH,
                )
                if any(run.status in _ACTIVE_STATUSES for run in active_runs):
                    raise InvariantViolationError(
                        "Код можно менять только между матчами соревнования"
                    )

    @staticmethod
    def _team_has_running_competition_match(*, competition: Competition, team_id: str) -> bool:
        if competition.status not in _ACTIVE_COMPETITION_STATUSES:
            return False
        for round_item in competition.rounds:
            for match in round_item.matches:
                if (
                    match.status is CompetitionMatchStatus.RUNNING
                    and team_id in match.team_ids
                    and match.run_ids_by_team.get(team_id) is not None
                ):
                    return True
        return False

    def register_team(
        self, competition_id: str, team_id: str, *, member_names: tuple[str, ...] = (), crest: str | None = None,
    ) -> Competition:
        competition = self.get_competition(competition_id)
        team = self._team_workspace.get_team(team_id)
        if team.game_id != competition.game_id:
            raise InvariantViolationError(
                "Команда может участвовать только в соревновании своей игры"
            )

        if team.lineup.get("training_only"):
            raise InvariantViolationError("Тренировочная команда не участвует в турнирах")
        if team.lobby_id and team.lobby_id != competition.lobby_id:
            raise InvariantViolationError("Команда принадлежит другому лобби")
        competition.register_team(team_id)
        competition.entrants[team_id].display_name = team.name
        competition.entrants[team_id].member_names = member_names
        competition.entrants[team_id].crest = crest
        self._revalidate_one_entrant(competition=competition, team_id=team_id)
        self._repository.save(competition)
        return competition

    def unregister_team(self, competition_id: str, team_id: str) -> Competition:
        competition = self.get_competition(competition_id)
        competition.unregister_team(team_id)
        self._repository.save(competition)
        return competition

    def set_not_ready(self, competition_id: str, team_id: str, reason: str | None) -> Competition:
        competition = self.get_competition(competition_id)
        competition.set_ready(team_id=team_id, ready=False, blocker_reason=reason)
        self._repository.save(competition)
        return competition

    def set_ban(
        self, competition_id: str, team_id: str, banned: bool, reason: str | None
    ) -> Competition:
        competition = self.get_competition(competition_id)
        competition.set_ban(team_id=team_id, banned=banned, blocker_reason=reason)
        if banned:
            active_runs = self._execution.list_runs(
                team_id=team_id,
                lobby_id=competition.competition_id,
                run_kind=RunKind.COMPETITION_MATCH,
            )
            for run in active_runs:
                if run.status in _ACTIVE_STATUSES:
                    self._execution.cancel_run(run.run_id, message="manual_moderation_ban")
        self._repository.save(competition)
        return competition

    def start_competition(self, competition_id: str, requested_by: str) -> Competition:
        competition = self.get_competition(competition_id)
        current_round = competition.get_current_round()
        if current_round is not None and any(match.status is CompetitionMatchStatus.AWAITING_TIEBREAK for match in current_round.matches):
            raise InvariantViolationError("Сначала разрешите ничьи или повторите матчи со сбоем")
        self._revalidate_all_entrants(competition)
        competition.start()

        if competition.current_round_index is None:
            seed_team_ids = self._seed_team_ids(competition)
            competition.seed_first_round(seed_team_ids)
            if competition.lineup_rules:
                version = self._game_catalog.get_version(competition.game_id, competition.game_version_id)
                self._lineups.freeze(competition, version)

        run_ids = self._schedule_current_round(competition=competition, requested_by=requested_by)
        competition.set_last_scheduled_runs(run_ids)
        self._repository.save(competition)
        return competition

    def pause_competition(self, competition_id: str) -> Competition:
        competition = self.get_competition(competition_id)
        if competition.hosted_show:
            raise InvariantViolationError("Поставьте показ на паузу с экрана ведущего")
        competition.pause()
        self._repository.save(competition)
        return competition

    def finish_competition(self, competition_id: str) -> Competition:
        with self._mutation(competition_id):
            competition = self.get_competition(competition_id)
            show = competition.hosted_show
            if show and show.phase not in {ShowPhase.PODIUM, ShowPhase.FINAL}:
                raise InvariantViolationError("Дождитесь награждения на экране ведущего")
            competition.finish()
            if show:
                show.enter(ShowPhase.FINAL, utc_now())
            self._repository.save(competition)
            return competition

    @contextmanager
    def _mutation(self, competition_id: str):
        with self._mutation_locks.setdefault(competition_id, RLock()):
            held = getattr(self._mutation_local, "held", set())
            if competition_id in held or self._mutation_lock_client is None:
                yield
                return
            lock = self._mutation_lock_client.lock(f"competition:mutation:{competition_id}", timeout=60, blocking_timeout=10)
            if not lock.acquire(blocking=True):
                raise InvariantViolationError("Соревнование обновляется, повторите запрос")
            self._mutation_local.held = held | {competition_id}
            try:
                yield
            finally:
                self._mutation_local.held = held
                lock.release()

    def control_show(
        self, competition_id: str, *, round_index: int, revision: int,
        action: str, requested_by: str, speed: int | None = None,
    ) -> Competition:
        with self._mutation(competition_id):
            competition = self.get_competition(competition_id)
            show = competition.hosted_show
            if show is None or competition.status is CompetitionStatus.FINISHED:
                raise InvariantViolationError("В этом турнире нет активного показа с ведущим")
            if show.due(utc_now()):
                self._advance_competition(competition_id, requested_by, start_next_round=False)
                raise InvariantViolationError("Этап уже сменился. Управление обновится автоматически")
            if competition.rounds[-1].round_index != round_index or show.revision != revision:
                raise InvariantViolationError("Показ уже изменился. Управление обновится автоматически")
            if action == "open_selection" and show.phase is ShowPhase.LINEUP:
                selection = self._lineups.open(competition)
                show.enter(ShowPhase.SELECTION, utc_now())
                if selection.everyone_ready:
                    self._seal_selection(competition)
            elif action == "next" and show.phase in {
                ShowPhase.RESULT, ShowPhase.STANDINGS, ShowPhase.BETWEEN_ROUNDS,
            }:
                self._after_intermission(competition, requested_by)
            else:
                show.control(action, utc_now(), speed)
            competition.updated_at = utc_now()
            self._repository.save(competition)
            return competition

    def personal_lineup(
        self, competition: Competition, *, team_id: str | None, subject: str,
    ) -> dict | None:
        return self._lineups.personal_view(competition, team_id, subject, utc_now())

    def choose_program(
        self, competition_id: str, *, match_id: str, team_id: str | None, subject: str,
        character: str, confirm: bool, slot: str | None = None,
    ) -> dict | None:
        # Competing confirmations, the deadline and host commands share the same lock.
        with self._mutation(competition_id):
            competition = self.get_competition(competition_id)
            show = competition.hosted_show
            if (not show or show.phase is not ShowPhase.SELECTION or show.match_id != match_id
                    or competition.status is not CompetitionStatus.RUNNING):
                raise InvariantViolationError("Выбор в этом матче закрыт")
            if show.paused_at:
                raise InvariantViolationError("Ведущий приостановил выбор")
            if show.due(utc_now()):
                self._seal_selection(competition)
                raise InvariantViolationError("Время выбора истекло")
            ready = self._lineups.choose(competition, team_id, subject, character, confirm=confirm, slot=slot)
            if ready:
                self._seal_selection(competition)
            else:
                if confirm:
                    show.revision += 1
                competition.updated_at = utc_now()
                self._repository.save(competition)
            return self._lineups.personal_view(competition, team_id, subject, utc_now())

    def _seal_selection(self, competition: Competition) -> None:
        show = competition.hosted_show
        selection = competition.shown_match.selection
        assert show and selection
        selection.sealed = True
        show.enter(ShowPhase.LINEUP, utc_now())
        competition.updated_at = utc_now()
        # Save before dispatch. A subsequent clock tick can pick up an unscheduled match.
        self._repository.save(competition)
        competition.set_last_scheduled_runs(self._schedule_current_round(competition, "system"))
        self._repository.save(competition)

    def _after_intermission(self, competition: Competition, requested_by: str) -> None:
        show = competition.hosted_show
        assert show is not None
        now = utc_now()
        if competition.status is CompetitionStatus.COMPLETED:
            show.enter(ShowPhase.PODIUM, now)
            return
        if show.phase is ShowPhase.RESULT:
            show.enter(ShowPhase.STANDINGS, now)
            return
        current = competition.rounds[-1]
        upcoming = next((match for match in current.matches if current.unpublished(match)), None)
        if upcoming:
            show.lineup(upcoming.match_id, now)
            return
        # A teacher decides how long students get to edit code between rounds.
        if (competition.code_policy is CompetitionCodePolicy.ALLOWED_BETWEEN_MATCHES
                and show.phase is not ShowPhase.BETWEEN_ROUNDS):
            show.enter(ShowPhase.BETWEEN_ROUNDS, now)
            return
        seed = [team_id for match in current.matches for team_id in match.advanced_team_ids]
        competition.create_next_round(seed)
        competition.set_last_scheduled_runs(self._schedule_current_round(competition, requested_by))

    def _advance_show_clock(self, competition: Competition, requested_by: str) -> bool:
        """Return True only when the current match needs preparation or scoring."""
        show = competition.hosted_show
        assert show is not None
        if competition.status not in {CompetitionStatus.RUNNING, CompetitionStatus.COMPLETED}:
            return False
        now = utc_now()
        if show.phase in {ShowPhase.INTRO, ShowPhase.LINEUP}:
            return not competition.awaiting_selection and show.frame_count == 0
        if not show.due(now):
            return False
        if show.phase is ShowPhase.SELECTION:
            self._seal_selection(competition)
            return False
        if show.phase is ShowPhase.COUNTDOWN:
            show.play_after_countdown()
            # The playback clock shifts on pause and speed changes. Keep the first frame's wall time.
            competition.shown_match.show_started_at = show.started_at
        if show.phase is ShowPhase.PLAYING:
            if show.due(now):
                return True
        else:
            self._after_intermission(competition, requested_by)
        competition.updated_at = now
        self._repository.save(competition)
        return False

    def advance_competition(self, competition_id: str, requested_by: str, *, start_next_round: bool = True) -> Competition:
        with self._mutation(competition_id):
            return self._advance_competition(competition_id, requested_by, start_next_round=start_next_round)

    def _advance_competition(self, competition_id: str, requested_by: str, *, start_next_round: bool = True) -> Competition:
        competition = self.get_competition(competition_id)
        show = competition.hosted_show
        if show and not self._advance_show_clock(competition, requested_by):
            return competition
        showing_with_tiebreak = False
        if competition.status is CompetitionStatus.PAUSED:
            current_round = competition.get_current_round()
            if current_round is not None and any(
                match.status is CompetitionMatchStatus.AWAITING_TIEBREAK
                for match in current_round.matches
            ):
                if competition.presentation_mode is not CompetitionPresentationMode.SEQUENTIAL:
                    return competition
                showing_with_tiebreak = True
        if competition.status is not CompetitionStatus.RUNNING and not showing_with_tiebreak:
            raise InvariantViolationError("Продвижение раунда доступно только в running")

        current_round = competition.get_current_round()
        if current_round is None:
            raise InvariantViolationError("Для соревнования не создан активный раунд")

        pending = [competition.shown_match] if competition.lineup_rules else current_round.matches
        if any(match.status is CompetitionMatchStatus.PENDING and not match.run_ids_by_team for match in pending):
            run_ids = self._schedule_current_round(competition, requested_by)
            competition.set_last_scheduled_runs(run_ids)
            self._repository.save(competition)
            return competition

        current_match = next((match for match in current_round.matches if match.match_id == show.match_id), None) if show else None
        runs = self._execution.list_runs(
            run_ids=set(current_match.run_ids_by_team.values()) if current_match else None,
            lobby_id=competition.competition_id,
            run_kind=RunKind.COMPETITION_MATCH,
            include_result_payload=competition.format != CompetitionFormat.BALANCED_SERIES,
        )
        runs_by_id = {run.run_id: run for run in runs}
        for match in current_round.matches:
            if show and match.match_id != show.match_id:
                continue
            if match.status in {CompetitionMatchStatus.PENDING, CompetitionMatchStatus.RUNNING}:
                if any(run_id not in runs_by_id or runs_by_id[run_id].status not in _TERMINAL_STATUSES for run_id in match.run_ids_by_team.values()):
                    return competition

        if show and not show.frame_count:
            assert current_match is not None
            prepared = self._require_terminal_match_runs(current_match, runs_by_id)
            if all(run.status is RunStatus.FINISHED for run in prepared.values()):
                timing = longest_replay(prepared.values(), self._frame_ms(competition))
                show.prepare(timing.frame_count, timing.frame_ms, timing.holds)
                competition.updated_at = utc_now()
                self._repository.save(competition)
                return competition
            # A failed calculation has no replay. Enter the retry screen directly.

        sequential = competition.presentation_mode is CompetitionPresentationMode.SEQUENTIAL
        changed = schedule_round_show(current_round, runs_by_id, self._frame_ms(competition)) if sequential else False
        now = utc_now()

        next_seed: list[str] = []
        found_tiebreak = False

        for match in list(current_round.matches):
            if match.status in {
                CompetitionMatchStatus.FINISHED,
                CompetitionMatchStatus.AUTO_ADVANCED,
            }:
                next_seed.extend(match.advanced_team_ids)
                continue
            if match.status is CompetitionMatchStatus.AWAITING_TIEBREAK:
                found_tiebreak = True
                continue

            if show and match.match_id != show.match_id:
                continue
            if sequential and not results_revealed(match, now):
                continue

            match_runs = self._require_terminal_match_runs(match=match, runs_by_id=runs_by_id)
            outcome = self._build_match_outcome(
                competition=competition, match=match, runs=match_runs
            )
            if competition.tie_break_policy is TieBreakPolicy.REPLAY_THEN_SHARED:
                series_id = match.replay_of_match_id or match.match_id
                previous = [item for item in current_round.matches
                            if (item.replay_of_match_id or item.match_id) == series_id
                            and item.attempt_number < match.attempt_number]
                match.series_scores_by_team = {
                    team: score + sum(item.scores_by_team.get(team, 0) for item in previous)
                    for team, score in outcome.scores_by_team.items()
                }
            if (outcome.requires_manual_tiebreak
                    and competition.tie_break_policy is TieBreakPolicy.REPLAY_THEN_SHARED
                    and match.attempt_number < 3
                    and not (outcome.tiebreak_reason or "").startswith("Сбой")):
                if sequential and match.show_ends_at and now < as_utc(match.show_ends_at):
                    continue
                competition.mark_match_finished(current_round.round_index, match.match_id,
                    outcome.scores_by_team, outcome.placements_by_team, [])
                replay = CompetitionMatch(
                    match_id=new_id("cmp_match"), round_index=current_round.round_index,
                    team_ids=tuple(reversed(match.team_ids)), status=CompetitionMatchStatus.PENDING,
                    replay_of_match_id=match.replay_of_match_id or match.match_id,
                    attempt_number=match.attempt_number + 1,
                )
                match.replay_match_id = replay.match_id
                match.tie_break_reason = "Ничья. Назначена переигровка"
                current_round.matches.append(replay)
                run_ids = self._schedule_current_round(competition, requested_by,
                    retry_runs_by_team=match_runs, only_match_id=replay.match_id, preserve_seed=False)
                competition.set_last_scheduled_runs(run_ids)
                changed = True
                continue
            if outcome.requires_manual_tiebreak:
                changed = True
                match.scores_by_team = dict(outcome.scores_by_team)
                match.placements_by_team = dict(outcome.placements_by_team)
                competition.mark_match_awaiting_tiebreak(
                    round_index=current_round.round_index,
                    match_id=match.match_id,
                    reason=outcome.tiebreak_reason or "Требуется ручное tie-break решение",
                )
                found_tiebreak = True
                continue

            competition.mark_match_finished(
                round_index=current_round.round_index,
                match_id=match.match_id,
                scores_by_team=outcome.scores_by_team,
                placements_by_team=outcome.placements_by_team,
                advanced_team_ids=outcome.advanced_team_ids,
            )
            changed = True
            next_seed.extend(outcome.advanced_team_ids)

        if show:
            show.enter(ShowPhase.ISSUE if found_tiebreak else ShowPhase.RESULT, now)
            competition.updated_at = now
            start_next_round = False

        if found_tiebreak:
            if competition.status is CompetitionStatus.RUNNING:
                competition.pause()
                changed = True
            reason = next((match.tie_break_reason for match in current_round.matches if match.tie_break_reason), "Требуется решение по матчу")
            if competition.pending_reason != reason:
                competition.set_pending_reason(reason)
                changed = True
            if changed:
                self._repository.save(competition)
            return competition

        if any(match.status in {CompetitionMatchStatus.PENDING, CompetitionMatchStatus.RUNNING}
               for match in current_round.matches):
            if changed:
                self._repository.save(competition)
            return competition

        next_seed = [team_id for team_id in next_seed if team_id]
        self._record_round_result(competition, current_round, next_seed)
        show_in_progress = sequential and any(
            match.show_ends_at and now < as_utc(match.show_ends_at) for match in current_round.matches
        )
        if competition.status is CompetitionStatus.COMPLETED or not start_next_round or show_in_progress:
            self._repository.save(competition)
            return competition
        competition.create_next_round(next_seed)
        run_ids = self._schedule_current_round(competition=competition, requested_by=requested_by)
        competition.set_last_scheduled_runs(run_ids)
        self._repository.save(competition)
        return competition

    @staticmethod
    def _record_round_result(competition: Competition, current_round: CompetitionRound, next_seed: list[str]) -> None:
        competition.mark_round_finished(round_index=current_round.round_index)
        competition.set_pending_reason(None)
        if competition.format == CompetitionFormat.BALANCED_SERIES:
            from competition.domain.series import standings
            competition.complete_with_winners([r["team_id"] for r in standings(competition) if r["rank"] == 1])
            return
        round_teams = {team_id for match in current_round.matches for team_id in match.team_ids}
        if len(next_seed) < competition.min_match_size or set(next_seed) == round_teams:
            competition.complete_with_winners(list(dict.fromkeys(next_seed)))

    def resolve_match_tiebreak(self, competition_id: str, data: ResolveTieInput) -> Competition:
        with self._mutation(competition_id):
            return self._resolve_match_tiebreak(competition_id, data)

    def _resolve_match_tiebreak(self, competition_id: str, data: ResolveTieInput) -> Competition:
        competition = self.get_competition(competition_id)
        current_round = competition.get_current_round()
        if current_round is None or current_round.round_index != data.round_index:
            raise InvariantViolationError("Решение доступно только для текущего раунда")
        match = next((item for item in current_round.matches if item.match_id == data.match_id), None)
        if match and match.tie_break_reason and match.tie_break_reason.startswith("Сбой"):
            raise InvariantViolationError("Матч со сбоем нужно повторить")
        competition.resolve_match_tiebreak(
            round_index=data.round_index,
            match_id=data.match_id,
            advanced_team_ids=data.advanced_team_ids,
        )
        waiting = [item for item in current_round.matches if item.status is CompetitionMatchStatus.AWAITING_TIEBREAK]
        if waiting:
            competition.set_pending_reason(waiting[0].tie_break_reason)
        else:
            competition.resume_after_tiebreak()
            competition.set_pending_reason(None)
            if competition.hosted_show:
                competition.hosted_show.enter(ShowPhase.RESULT, utc_now())
            if all(item.status in {CompetitionMatchStatus.FINISHED, CompetitionMatchStatus.AUTO_ADVANCED} for item in current_round.matches):
                next_seed = [team_id for item in current_round.matches for team_id in item.advanced_team_ids]
                self._record_round_result(competition, current_round, next_seed)
        self._repository.save(competition)
        return competition

    def retry_failed_match(self, competition_id: str, match_id: str, requested_by: str) -> Competition:
        with self._mutation(competition_id):
            return self._retry_failed_match(competition_id, match_id, requested_by)

    def _retry_failed_match(self, competition_id: str, match_id: str, requested_by: str) -> Competition:
        competition = self.get_competition(competition_id)
        current_round = competition.get_current_round()
        if current_round is None or competition.status not in {CompetitionStatus.RUNNING, CompetitionStatus.PAUSED}:
            raise InvariantViolationError("Нет активного раунда")
        match = next((item for item in current_round.matches if item.match_id == match_id), None)
        if match is None or match.status is not CompetitionMatchStatus.AWAITING_TIEBREAK:
            raise InvariantViolationError("Повтор доступен для матча со сбоем")
        previous = {team_id: self._execution.get_run(run_id) for team_id, run_id in match.run_ids_by_team.items()}
        if not any(run.status in {RunStatus.FAILED, RunStatus.TIMEOUT, RunStatus.CANCELED} for run in previous.values()):
            raise InvariantViolationError("В матче нет сбоя выполнения")
        match.status = CompetitionMatchStatus.PENDING
        match.run_ids_by_team = {}
        match.tie_break_reason = None
        match.show_started_at = match.show_reveal_at = match.show_ends_at = None
        match.scores_by_team.clear()
        match.placements_by_team.clear()
        match.series_scores_by_team.clear()
        if competition.hosted_show:
            competition.hosted_show.lineup(match.match_id, utc_now())
        if competition.status is CompetitionStatus.PAUSED:
            competition.start()
        competition.set_pending_reason(None)
        run_ids = self._schedule_current_round(competition, requested_by, retry_runs_by_team=previous)
        competition.set_last_scheduled_runs(run_ids)
        self._repository.save(competition)
        return competition

    def _revalidate_all_entrants(self, competition: Competition) -> None:
        for team_id in list(competition.entrants.keys()):
            self._revalidate_one_entrant(competition=competition, team_id=team_id)

    def _revalidate_one_entrant(self, competition: Competition, team_id: str) -> None:
        compatibility = self._team_workspace.evaluate_compatibility(
            team_id=team_id,
            game_id=competition.game_id,
            version_id=competition.game_version_id,
        )
        if compatibility.compatible:
            competition.set_ready(team_id=team_id, ready=True, blocker_reason=None)
            return
        reason = "Не заполнены обязательные слоты: " + ", ".join(
            compatibility.missing_required_slots
        )
        competition.set_ready(team_id=team_id, ready=False, blocker_reason=reason)

    def published_runs(self, runs: list[Run]) -> list[Run]:
        """Resolve visibility in one query, also for lists spanning many tournaments."""
        ids = {run.lobby_id for run in runs if run.run_kind is RunKind.COMPETITION_MATCH and run.lobby_id}
        if not ids:
            return runs
        visible = {
            item.competition_id: item.published_run_ids()
            for item in self._repository.list_hosted(ids)
        }
        return [run for run in runs if run.lobby_id not in visible or run.run_id in visible[run.lobby_id]]

    def list_competition_runs(self, competition_id: str) -> list[dict[str, object]]:
        competition = self.get_competition(competition_id)
        runs = self._execution.list_runs(
            lobby_id=competition.competition_id,
            run_kind=RunKind.COMPETITION_MATCH,
            include_result_payload=competition.format != CompetitionFormat.BALANCED_SERIES,
        )
        published = competition.published_run_ids()
        hidden = {
            run_id for round_item in competition.rounds for match in round_item.matches
            if competition.presentation_mode is CompetitionPresentationMode.SEQUENTIAL
            and not results_revealed(match, utc_now())
            for run_id in match.run_ids_by_team.values()
        }
        return [
            {
                "run_id": run.run_id,
                "team_id": run.team_id,
                "status": run.status.value,
                "error_message": run.error_message,
                "result_payload": None if run.run_id in hidden else compact_result_payload(run.result_payload or run.result_summary),
            }
            for run in runs if published is None or run.run_id in published
        ]

    def _frame_ms(self, competition: Competition) -> int:
        return self._game_catalog.get_version(competition.game_id, competition.game_version_id).frame_ms

    def broadcast(self, competition: Competition) -> dict[str, object] | None:
        if competition.presentation_mode is not CompetitionPresentationMode.SEQUENTIAL or not competition.rounds:
            return None
        round_item = competition.get_current_round() or competition.rounds[-1]
        runs = {run.run_id: run for run in self._execution.list_runs(
            lobby_id=competition.competition_id, run_kind=RunKind.COMPETITION_MATCH,
            include_result_payload=False,
        )}
        schedule_round_show(round_item, runs, self._frame_ms(competition))
        playable = [match for match in round_item.matches if match.run_ids_by_team]
        now = utc_now()
        for index, match in enumerate(playable):
            if match.show_ends_at and now >= as_utc(match.show_ends_at):
                continue
            run_id = next(iter(match.run_ids_by_team.values()))
            return {
                "run_id": run_id, "match_id": match.match_id, "round_index": round_item.round_index,
                "match_number": index + 1, "match_count": len(playable),
                "phase": "preparing" if match.show_started_at is None or now < as_utc(match.show_started_at)
                else "result" if results_revealed(match, now) else "playing",
            }
        return None

    def first_show_for_run(self, run: Run, *, competition: Competition | None = None) -> dict[str, object] | None:
        if not run.lobby_id:
            return None
        competition = competition or self.get_competition(run.lobby_id)
        if competition.presentation_mode is not CompetitionPresentationMode.SEQUENTIAL:
            return None
        runs = {item.run_id: item for item in self._execution.list_runs(
            lobby_id=competition.competition_id, run_kind=RunKind.COMPETITION_MATCH,
            include_result_payload=False,
        )}
        for round_item in competition.rounds:
            if any(run.run_id in match.run_ids_by_team.values() for match in round_item.matches):
                schedule_round_show(round_item, runs, self._frame_ms(competition))
                match = next(match for match in round_item.matches if run.run_id in match.run_ids_by_team.values())
                return {"started_at": match.show_started_at, "frame_ms": self._frame_ms(competition)}
        return None

    def _seed_team_ids(self, competition: Competition) -> list[str]:
        ready = [
            entrant
            for entrant in competition.entrants.values()
            if entrant.ready and not entrant.banned
        ]
        ready.sort(key=lambda entrant: (entrant.registered_at, entrant.team_id))
        return [entrant.team_id for entrant in ready]

    def _schedule_current_round(self, competition: Competition, requested_by: str, *, retry_runs_by_team: dict[str, Run] | None = None, only_match_id: str | None = None, preserve_seed: bool = True) -> list[str]:
        current_round = competition.get_current_round()
        if current_round is None:
            return []
        if competition.lineup_rules:
            current = competition.shown_match
            if not current.selection or not current.selection.sealed:
                return []
            only_match_id = current.match_id
        matches = [
            match for match in current_round.matches
            if match.status is CompetitionMatchStatus.PENDING
            and (not only_match_id or match.match_id == only_match_id)
        ]
        if not matches:
            return []
        if competition.lobby_id and self._lobby_network_checker:
            teams = {team_id for match in matches for team_id in match.team_ids}
            if not all(self._lobby_network_checker(competition.lobby_id, team_id) for team_id in teams):
                competition.set_pending_reason("Ожидание подтверждения учебной сети участников")
                return []
            competition.set_pending_reason(None)
        run_ids: list[str] = []
        frozen = {team_id: run.snapshot_id for team_id, run in (retry_runs_by_team or {}).items() if run.snapshot_id}
        if competition.lineup_rules and not frozen:
            frozen = self._lineups.match_snapshots(competition)
        elif competition.format == CompetitionFormat.BALANCED_SERIES and not frozen:
            for team_id in competition.eligible_team_ids():
                frozen[team_id] = self._team_workspace.create_snapshot(team_id, competition.game_id, competition.game_version_id).snapshot_id
        # With closed lineups, matches are dispatched separately, possibly
        # across a game update. Keep the rules from the opening match.
        package = {}
        if competition.lineup_rules:
            opener = current_round.matches[0]
            first_team = opener.team_ids[0]
            if opening_run_id := opener.run_ids_by_team.get(first_team):
                opening_run = self._execution.get_run(opening_run_id, include_result_payload=False)
                package = opening_run.game_package_options()
            elif retry_runs_by_team:
                package = retry_runs_by_team[first_team].game_package_options()
        for match in matches:
            group = []
            for team_id in match.team_ids:
                options = package.copy() if not group else {}
                if competition.format == CompetitionFormat.BALANCED_SERIES:
                    options["seed"] = competition.competition_id
                elif preserve_seed and retry_runs_by_team and team_id in retry_runs_by_team:
                    previous = retry_runs_by_team[team_id]
                    options["seed"] = previous.execution_options.get("seed") or previous.run_id
                run = self._execution.create_run(
                    CreateRunInput(
                        team_id=team_id,
                        game_id=competition.game_id,
                        requested_by=requested_by,
                        run_kind=RunKind.COMPETITION_MATCH,
                        lobby_id=competition.competition_id,
                        version_id=competition.game_version_id,
                        execution_options=options,
                    )
                )
                group.append(run.run_id)
                competition.mark_match_scheduled(
                    round_index=current_round.round_index,
                    match_id=match.match_id,
                    team_id=team_id,
                    run_id=run.run_id,
                )
            self._execution.queue_match_group(group, snapshot_ids_by_team=frozen or None)
            run_ids.extend(group)
        return run_ids

    def _require_terminal_match_runs(
        self, match: CompetitionMatch, runs_by_id: dict[str, Run]
    ) -> dict[str, Run]:
        terminal_runs: dict[str, Run] = {}
        for team_id in match.team_ids:
            run_id = match.run_ids_by_team.get(team_id)
            if not run_id:
                raise InvariantViolationError(
                    f"Для команды {team_id} не найден competition-run в матче"
                )
            run = runs_by_id.get(run_id)
            if run is None:
                raise InvariantViolationError(f"competition-run {run_id} не найден")
            if run.status not in _TERMINAL_STATUSES:
                raise InvariantViolationError(
                    f"Нельзя продвинуть раунд: run {run_id} для команды {team_id} не завершен"
                )
            terminal_runs[team_id] = run
        return terminal_runs

    def _build_match_outcome(
        self,
        competition: Competition,
        match: CompetitionMatch,
        runs: dict[str, Run],
    ) -> _MatchOutcome:
        if any(run.status in {RunStatus.FAILED, RunStatus.TIMEOUT, RunStatus.CANCELED} for run in runs.values()):
            return _MatchOutcome(scores_by_team={}, placements_by_team={}, advanced_team_ids=[],
                                 requires_manual_tiebreak=True, tiebreak_reason="Сбой выполнения матча. Требуется повтор.")
        scored: list[tuple[str, int, float]] = []
        provided_placements: dict[str, int] = {}
        provided_scores: dict[str, float] = {}

        for team_id in match.team_ids:
            run = runs[team_id]
            placement, score = self._extract_team_metrics(run=run, team_id=team_id)
            provided_placements[team_id] = placement
            provided_scores[team_id] = score
            scored.append((team_id, placement, score))

        if competition.format == CompetitionFormat.BALANCED_SERIES:
            return _MatchOutcome(scores_by_team=provided_scores, placements_by_team=provided_placements,
                                 advanced_team_ids=[], requires_manual_tiebreak=False)
        scored.sort(key=lambda item: (item[1], -item[2], item[0]))
        placements_by_team: dict[str, int] = {}
        for index, (team_id, placement, _) in enumerate(scored, start=1):
            if placement >= 1_000_000_000:
                placements_by_team[team_id] = index
            else:
                placements_by_team[team_id] = placement

        top_k = min(competition.advancement_top_k, len(scored))
        advanced = [team_id for team_id, _, _ in scored[:top_k]]

        if len(scored) > top_k:
            boundary = scored[top_k - 1]
            next_item = scored[top_k]
            boundary_signature = (boundary[1], boundary[2])
            next_signature = (next_item[1], next_item[2])
            if boundary_signature == next_signature:
                if (competition.tie_break_policy is TieBreakPolicy.SHARED_ADVANCEMENT
                        or (competition.tie_break_policy is TieBreakPolicy.REPLAY_THEN_SHARED and match.attempt_number >= 3)):
                    index = top_k
                    while index < len(scored):
                        candidate = scored[index]
                        if (candidate[1], candidate[2]) != boundary_signature:
                            break
                        advanced.append(candidate[0])
                        index += 1
                else:
                    return _MatchOutcome(
                        scores_by_team=provided_scores,
                        placements_by_team=placements_by_team,
                        advanced_team_ids=[],
                        requires_manual_tiebreak=True,
                        tiebreak_reason=(
                            "Одинаковый результат на границе прохода. Требуется решение по ничьей."
                        ),
                    )

        return _MatchOutcome(
            scores_by_team=provided_scores,
            placements_by_team=placements_by_team,
            advanced_team_ids=advanced,
        )

    @staticmethod
    def _extract_team_metrics(run: Run, team_id: str) -> tuple[int, float]:
        payload = run.result_payload or run.result_summary or {}

        placement = 1_000_000_000
        placements = payload.get("placements")
        if isinstance(placements, dict):
            raw_place = placements.get(team_id)
            if isinstance(raw_place, int) and raw_place > 0:
                placement = raw_place
            elif len(placements) == 1:
                only_value = next(iter(placements.values()))
                if isinstance(only_value, int) and only_value > 0:
                    placement = only_value

        score = float("-inf")
        scores = payload.get("scores")
        if isinstance(scores, dict):
            raw_score = scores.get(team_id)
            if isinstance(raw_score, (int, float)):
                score = float(raw_score)
            elif len(scores) == 1:
                only_value = next(iter(scores.values()))
                if isinstance(only_value, (int, float)):
                    score = float(only_value)

        metrics = payload.get("metrics")
        if score == float("-inf") and isinstance(metrics, dict):
            metric_score = metrics.get("score")
            if isinstance(metric_score, (int, float)):
                score = float(metric_score)

        if score == float("-inf"):
            score = -1_000_000_000.0

        return placement, score

    def list_running_competitions(self) -> tuple[str, ...]:
        return tuple(
            competition.competition_id
            for competition in self._repository.list()
            if competition.status is CompetitionStatus.RUNNING
        )

    def has_running_competition_for_game(self, game_id: str) -> bool:
        return any(
            competition.game_id == game_id and competition.status in _ACTIVE_COMPETITION_STATUSES
            for competition in self._repository.list()
        )
