"""Optional, data-only additions to a game's public tutor contract."""

import keyword
import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

Name = Annotated[str, Field(pattern=r"^[a-zA-Z_][a-zA-Z_0-9]{0,63}$")]
Label = Annotated[str, Field(min_length=1, max_length=120)]
Axis = Annotated[int, Field(ge=1, le=128)]
CommandName = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f\x7f]+$")]


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Topic(Spec):
    # Literal words and trailing * prefixes, never package-supplied regex or prompts.
    words: tuple[Label, ...] = Field(min_length=1, max_length=32)
    also: tuple[Label, ...] = ()
    chapters: tuple[Label, ...] = Field(min_length=1, max_length=3)
    checks: tuple[Label, ...] = Field(default=(), max_length=3)


class Grid(Spec):
    name: Name
    shape: tuple[Axis, Axis]
    empty: str = Field(default=".", min_length=1, max_length=1)


class StateField(Spec):
    kind: Literal[
        "int", "bool", "text", "commands", "enum", "symbols", "positions", "steps", "rows"
    ]
    bounds: tuple[int, int] | None = None
    values: tuple[Label, ...] = ()
    optional: bool = False
    nullable: bool = False


class LocalCheck(Spec):
    symbols: str = Field(min_length=1, max_length=128)
    points: tuple[int, int]
    commands: tuple[CommandName, ...] = Field(default=(), max_length=256)
    state: dict[Name, StateField] = Field(max_length=64)
    role_field: Name | None = None
    steps_field: Name | None = None


def _public_field(name: str) -> str:
    # Field selection is data-only, on records already filtered by the replay service.
    # Structural fields are handled by trusted scope selectors, never by package paths.
    if name.startswith("_") or re.search(
        r"(?:^|_)(?:source|code|private|secret|token|key|auth|user|account|nickname|email|"
        r"history|logs?|events|debug|players|teams|team_id|slot|properties|session|password)(?:_|$)",
        name,
        re.IGNORECASE,
    ):
        raise ValueError("Reserved replay field")
    return name


PublicField = Annotated[Name, AfterValidator(_public_field)]
PublicFields = Annotated[tuple[PublicField, ...], Field(max_length=24)]


class Replay(Spec):
    view: Literal["slot", "alias", "team_properties"]
    aliases: tuple[Name, ...] = ()
    coordinates: Literal["native", "mirror_y", "quarter_turns"] = "native"
    player_fields: PublicFields = ()
    frame_fields: PublicFields = ()
    team_fields: PublicFields = ()
    snapshot_fields: PublicFields = ()
    property_fields: PublicFields = ()
    kind_fields: PublicFields = ()
    side_flags: dict[PublicField, PublicField] = Field(default_factory=dict, max_length=8)
    alias_fields: dict[PublicField, PublicField] = Field(default_factory=dict, max_length=8)
    previous_logs: bool = False


class Profile(Spec):
    topics: tuple[Topic, ...] = Field(default=(), max_length=64)
    faq: tuple[Label, ...] = Field(default=(), max_length=32)
    grid: Grid | None = None
    imports: tuple[Name, ...] | None = None
    # Functions and constants provided directly in the player's Python namespace.
    globals: tuple[Name, ...] = Field(default=(), max_length=64)
    entrypoints: tuple[Name, ...] = Field(default=(), max_length=32)
    state_name: Name = "state"
    state_keys: tuple[Name, ...] = ()
    role_keys: dict[Name, tuple[Name, ...]] = Field(default_factory=dict)
    map_keys: dict[Name, tuple[Label, ...]] = Field(default_factory=dict)
    local_check: LocalCheck | None = None
    replay: Replay | None = None


@lru_cache(maxsize=64)
def _parse(text: str) -> Profile:
    profile = Profile.model_validate_json(text)
    replay = profile.replay
    if (
        replay
        and replay.view == "alias"
        and (not replay.aliases or len(set(replay.aliases)) != len(replay.aliases))
    ):
        raise ValueError("Expected distinct replay aliases")
    check = profile.local_check
    if check:
        if not profile.grid or check.points[0] > check.points[1]:
            raise ValueError("Invalid local check dimensions or score bounds")
        for key, kinds in ((check.role_field, {"text", "enum"}), (check.steps_field, {"steps"})):
            if key and (key not in check.state or check.state[key].kind not in kinds):
                raise ValueError("Invalid local check field")
        for key, field in check.state.items():
            if key.startswith(("_", "model_")) or keyword.iskeyword(key) or hasattr(BaseModel, key):
                raise ValueError("Reserved state field name")
            if field.kind in {"enum", "symbols", "positions"} and not field.values:
                raise ValueError("Missing allowed values")
            if field.bounds:
                lo, hi = field.bounds
                if lo > hi or (
                    field.kind != "int"
                    and (field.kind not in {"commands", "steps", "symbols"} or lo < 0 or hi > 128)
                ):
                    raise ValueError("Invalid field bounds")
    return profile


def load_profile(folder: Path) -> Profile:
    path = folder / "tutor.json"
    if not path.is_file():
        return Profile()
    if path.stat().st_size > 32768:
        raise ValueError("Tutor profile exceeds 32 KiB")
    return _parse(path.read_text(encoding="utf-8"))
