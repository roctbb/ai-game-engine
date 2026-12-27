from __future__ import annotations

from datetime import datetime
from typing import Protocol

from execution.domain.model import (
    BuildJob,
    MatchExecution,
    Run,
    RunKind,
    RunStatus,
    RunSummaryRecord,
    WorkerNode,
)


class RunRepository(Protocol):
    def save(self, run: Run) -> None: ...

    def list_pending(self, *, completed_before: datetime | None = None) -> list[Run]: ...

    def confirm_completion(self, run: Run) -> None: ...

    def get(self, run_id: str, *, include_result_payload: bool = True) -> Run | None: ...

    def list(self) -> list[Run]: ...

    def run_times(self, run_ids: set[str]) -> dict[str, datetime]: ...

    def list_filtered(
        self,
        *,
        run_ids: set[str] | None = None,
        team_id: str | None = None,
        game_id: str | None = None,
        lobby_id: str | None = None,
        run_kind: RunKind | None = None,
        status: RunStatus | None = None,
        requested_by: str | None = None,
        include_result_payload: bool = True,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[Run]: ...

    def list_active_by_requested_by_and_kind(
        self, requested_by: str, run_kind: RunKind
    ) -> list[Run]: ...

    def list_summary_records(
        self,
        *,
        game_id: str | None = None,
        run_kind: RunKind | None = None,
        status: RunStatus | None = None,
        requested_by: str | None = None,
    ) -> list[RunSummaryRecord]: ...

    def delete_many(self, run_ids: list[str]) -> None: ...


class MatchExecutionRepository(Protocol):
    def save(self, match: MatchExecution) -> None: ...

    def get(
        self, match_execution_id: str, *, include_result_payload: bool = True
    ) -> MatchExecution | None: ...

    def find_by_run_id(
        self, run_id: str, *, include_result_payload: bool = True
    ) -> MatchExecution | None: ...

    def delete_many(self, match_execution_ids: list[str]) -> None: ...


class WorkerRepository(Protocol):
    def save(self, worker: WorkerNode) -> None: ...

    def get(self, worker_id: str) -> WorkerNode | None: ...

    def list(self) -> list[WorkerNode]: ...


class BuildRepository(Protocol):
    def save(self, build: BuildJob) -> None: ...

    def get(self, build_id: str) -> BuildJob | None: ...
