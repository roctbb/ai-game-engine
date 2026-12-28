"""Validate a bounded local observation against the selected game's public contract."""

import re
from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictBool,
    create_model,
    model_validator,
)

from arena_tutor.profile import CommandName, Grid, Profile, StateField
from arena_tutor.rules import guide_for
from shared.kernel import InvariantViolationError

DefaultCommand = Annotated[str, Field(pattern=r"^[a-z_]+( [0-9]+)?$", max_length=32)]
Axis = Annotated[int, Field(ge=0, le=127)]
Board = Annotated[list[Annotated[str, Field(max_length=128)]], Field(min_length=1, max_length=128)]


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CheckMove(Observation):
    command: CommandName
    available: bool
    end: tuple[Axis, Axis]
    target: tuple[Axis, Axis]
    after: Board
    note: str = Field(max_length=200)
    points: int


class CheckError(Observation):
    kind: Literal["compile", "runtime", "command"]
    message: str = Field(min_length=1, max_length=480)
    line: int | None = Field(default=None, ge=1, le=16001)


class ScenarioResult(Observation):
    """Only the outcome of this scenario and its last run in the same scope."""

    title: str = Field(min_length=1, max_length=80, pattern=r"^[^\n\r]+$")
    passed: StrictBool
    previous: StrictBool | None = None


class CheckResult(Observation):
    action: Literal["explain", "fix", "context"] | None = None
    turn_number: int | None = Field(default=None, ge=1, le=10000)
    title: str = Field(min_length=1, max_length=80)
    prompt: str = Field(max_length=240)
    logs: list[Annotated[str, Field(max_length=480)]] = Field(default_factory=list, max_length=4)
    error: CheckError | None = None
    move: CheckMove | None = None
    start: tuple[Axis, Axis]
    before: Board
    state: dict[str, JsonValue] = Field(max_length=64)
    scenarios: list[ScenarioResult] | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def one_outcome(self) -> Self:
        if (self.move is None) == (self.error is None):
            raise ValueError("Нужен ход или ошибка проверки")
        return self


def _state_type(spec: StateField, position, width, row, command):
    lo, hi = spec.bounds or (0, 128)
    if spec.kind == "int":
        return Annotated[int, Field(ge=lo, le=hi)]
    if spec.kind == "bool":
        return bool
    if spec.kind == "text":
        return Annotated[str, Field(max_length=32)]
    if spec.kind == "commands":
        return Annotated[list[command], Field(min_length=lo, max_length=hi)]
    if spec.kind == "steps":
        return Annotated[dict[command, position], Field(min_length=lo, max_length=hi)]
    if spec.kind == "rows":
        return Annotated[list[row], Field(min_length=width, max_length=width)]
    symbol = Literal[spec.values]
    if spec.kind == "positions":
        return dict[symbol, position]
    if spec.kind == "symbols":
        return Annotated[list[symbol], Field(min_length=lo, max_length=hi)]
    return symbol


@lru_cache(maxsize=32)
def _check_model(grid: Grid, symbols, points, fields, commands):
    """Build validation types from bounded data. No package code or annotations are evaluated."""
    width, height = grid.shape
    command = Literal[commands] if commands else DefaultCommand
    x = Annotated[int, Field(ge=0, lt=width)]
    y = Annotated[int, Field(ge=0, lt=height)]
    position = tuple[x, y]
    column = Annotated[str, Field(pattern=rf"^[{re.escape(symbols)}]{{{height}}}$")]
    board = Annotated[list[column], Field(min_length=width, max_length=width)]
    attributes = {}
    for key, spec in fields:
        value = _state_type(spec, position, width, y, command)
        attributes[key] = (value | None if spec.nullable else value, None if spec.optional else ...)
    state = create_model("LocalState", __base__=Observation, **attributes)
    delta = Annotated[int, Field(ge=points[0], le=points[1])]
    move = create_model(
        "LocalMove",
        __base__=CheckMove,
        command=(command, ...),
        end=(position, ...),
        target=(position, ...),
        after=(board, ...),
        points=(delta, ...),
    )
    return create_model(
        "LocalCheck",
        __base__=CheckResult,
        start=(position, ...),
        before=(board, ...),
        state=(state, ...),
        move=(move | None, None),
    )


def check_model(profile: Profile) -> type[CheckResult]:
    spec = profile.local_check
    if not spec or not profile.grid:
        raise InvariantViolationError("В этой игре нет локальной проверки хода")
    return _check_model(
        profile.grid, spec.symbols, spec.points, tuple(spec.state.items()), spec.commands
    )


def model_for_game(slug: str) -> type[CheckResult]:
    guide = guide_for(slug)
    if guide is None:
        raise InvariantViolationError("Нет правил для этой игры")
    return check_model(guide.profile)
