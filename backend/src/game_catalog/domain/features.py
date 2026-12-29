"""Optional capabilities of a game package. Absent capabilities are disabled."""
from __future__ import annotations

from typing import Annotated, Literal

from typing_extensions import NotRequired, TypedDict

from pydantic import BaseModel, ConfigDict, Field


class DiagnosticSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    aliases: tuple[str, ...] = ()
    error: Literal["compile_error", "opponent_compile_error"] | None = None


class IsolatedBots(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    slots: int = Field(ge=1)
    min_players: int = Field(ge=1)
    max_players: int = Field(ge=1)


class Route(TypedDict):
    label: str
    hint: str
    order: NotRequired[int]


class Replay(TypedDict, total=False):
    events: dict[str, str]
    effects: dict[str, str]
    metrics: dict[str, str]
    problems: list[str]
    trackLeader: bool


class Reference(TypedDict, total=False):
    view: str
    position: str
    offsets: list[tuple[int, int]]
    blocked: list[int]
    fields: dict[str, str]
    perPlayer: dict[str, str]
    equalsView: dict[str, str]


class Scoreboard(TypedDict, total=False):
    entities: str
    life: str
    length: str
    stun: str
    lifeMax: Annotated[int, Field(gt=0)]
    shieldMax: Annotated[int, Field(gt=0)]
    labels: dict[str, str]
    legacyWeights: dict[str, float]


class Presentation(TypedDict, total=False):
    """Only these public fields can reach the renderer and browser."""
    route: Route
    botDescriptions: dict[Literal["easy", "medium", "hard"], str]
    renderer: dict[Literal["hud", "legend"], dict[str, str]]
    palette: dict[str, str]
    gridName: str
    reference: Reference
    sound: dict[Literal["ambient"], str]
    turns: Annotated[int, Field(gt=0)]
    scoreboard: Scoreboard
    replay: Replay


class GameFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    replay_draws: bool = False
    draw_score: float | None = None
    training_debug: bool = False
    diagnostics: tuple[DiagnosticSource, ...] = ()
    isolated_bots: IsolatedBots | None = None
    ui: Presentation = Field(default_factory=dict)
    bot_levels: tuple[str, ...] = Field(default=("hard",), exclude=True)
    renderer_entry: str | None = Field(default=None, exclude=True)
    renderer_preview: str | None = Field(default=None, exclude=True)

    def presentation(self) -> dict[str, object]:
        public = dict(self.ui)
        public.update(
            replayDraws=self.replay_draws, botLevels=list(self.bot_levels),
            rendererEntry=self.renderer_entry, preview=self.renderer_preview,
        )
        if self.draw_score is not None:
            public["drawScore"] = self.draw_score
        return public
