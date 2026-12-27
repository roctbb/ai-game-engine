"""Bounded, pupil-provided observations from a local check, never a match record."""

from typing import Annotated, Generic, Literal, Self, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

X = Annotated[int, Field(ge=0, le=20)]
Y = Annotated[int, Field(ge=0, le=16)]
Position = tuple[X, Y]
Column = Annotated[str, Field(pattern=r"^[.~T@EGSegsWwBbPp]{17}$")]
Board = Annotated[list[Column], Field(min_length=21, max_length=21)]
Command = Annotated[str, Field(pattern=r"^[a-z_]+( [0-9]+)?$", max_length=32)]
Symbol = Literal["E", "G", "S", "e", "g", "s", "@"]


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CheckState(Observation):
    turn: int = Field(ge=1, le=25)
    actions: list[Command] = Field(min_length=1, max_length=32)
    has_gift: bool
    enemy_has_gift: bool
    gift_turns_left: int | None = Field(default=None, ge=0, le=15)
    weather: str = Field(max_length=32)
    wind: Literal["up", "down"] | None
    frozen: list[Symbol] = Field(max_length=6)
    covered: dict[Symbol, Position]
    ammo: int | None = Field(default=None, ge=0, le=2)
    snow: int | None = Field(default=None, ge=0, le=16)
    moves: dict[Command, Position] | None = Field(default=None, max_length=8)
    bank: list[Y] | None = Field(default=None, min_length=21, max_length=21)
    next_x: X | None = None
    priority: bool | None = None
    enemy_ready: bool | None = None


class CheckMove(Observation):
    command: Command
    available: bool
    end: Position
    target: Position
    after: Board
    note: str = Field(max_length=200)
    points: int = Field(ge=0, le=10)


class CheckError(Observation):
    kind: Literal["compile", "runtime", "command"]
    message: str = Field(min_length=1, max_length=480)
    line: int | None = Field(default=None, ge=1, le=16001)


Move = TypeVar("Move")


class CheckResult(Observation, Generic[Move]):
    title: str = Field(min_length=1, max_length=80)
    prompt: str = Field(max_length=240)
    logs: list[Annotated[str, Field(max_length=480)]] = Field(default_factory=list, max_length=4)
    error: CheckError | None = None
    move: Move | None = None

    @model_validator(mode="after")
    def one_outcome(self) -> Self:
        if (self.move is None) == (self.error is None):
            raise ValueError("Нужен ход или ошибка проверки")
        return self


class TurnCheck(CheckResult[CheckMove]):
    start: Position
    before: Board
    state: CheckState


ForestAxis = Annotated[int, Field(ge=0, le=32)]
ForestPosition = tuple[ForestAxis, ForestAxis]
ForestColumn = Annotated[str, Field(pattern=r"^[.#bHT*123DEG]{33}$")]
ForestBoard = Annotated[list[ForestColumn], Field(min_length=33, max_length=33)]


class ForestState(Observation):
    role: Literal["deer", "elf", "grinch"]
    tick: int = Field(ge=0, le=319)
    event: str = Field(max_length=32)
    snow: int = Field(ge=0, le=10)
    gifts: int = Field(ge=0, le=3)
    reach: int = Field(ge=0, le=10)
    actions: list[Command] = Field(min_length=1, max_length=24)


class ForestMove(Observation):
    command: Command
    available: bool
    end: ForestPosition
    target: ForestPosition
    after: ForestBoard
    note: str = Field(max_length=200)
    # Score delta for the whole turn, including gifts stolen by an opponent.
    points: int = Field(ge=-100, le=100)


class ForestTurnCheck(CheckResult[ForestMove]):
    start: ForestPosition
    before: ForestBoard
    state: ForestState
