"""Closed, simultaneous choice of one frozen program per player and match."""

from __future__ import annotations

from dataclasses import dataclass, field

from shared.kernel import InvariantViolationError

SELECTION_MS = 20_000


@dataclass(frozen=True, slots=True)
class LineupRules:
    slots: list[str]
    titles: dict[str, str]
    limits: dict[str, int]
    initiative: str
    duration_ms: int = SELECTION_MS

    @classmethod
    def from_version(cls, version, *, hosted_series: bool) -> LineupRules:
        config = version.team_play or {}
        feature = config.get("closed_lineups")
        if not feature or not hosted_series:
            raise InvariantViolationError(
                "Закрытый выбор доступен только в серии с ведущим для игр со сменой состава"
            )
        roles = config["character_types"]
        return cls(
            slots=list(version.required_slot_keys),
            titles={role["key"]: role["title"] for role in roles},
            limits={role["key"]: role["maximum"] for role in roles if role.get("maximum")},
            initiative=feature["initiative"],
        )

    def validate(self, roles: dict[str, str]) -> None:
        if set(roles) != set(self.slots) or not set(roles.values()) <= self.titles.keys():
            raise InvariantViolationError("Проверьте состав команды и выбранные роли")
        for key, limit in self.limits.items():
            if list(roles.values()).count(key) > limit:
                raise InvariantViolationError(f"Достигнут лимит для роли «{self.titles[key]}» — {limit}")


@dataclass(slots=True)
class LineupSelection:
    """Stored privately with a match. Only public() can be sent to a shared screen."""

    choices: dict[str, dict[str, str]] = field(default_factory=dict)
    confirmed: dict[str, list[str]] = field(default_factory=dict)
    initiative_team_id: str | None = None
    sealed: bool = False

    def add(self, team_id: str, defaults: dict[str, str], *, automatic: bool) -> None:
        self.choices[team_id] = defaults.copy()
        self.confirmed[team_id] = list(defaults) if automatic else []

    def choose(
        self, rules: LineupRules, team_id: str, slot: str, character: str, *, confirm: bool
    ) -> None:
        ready = self.confirmed[team_id]
        if self.sealed or slot in ready:
            raise InvariantViolationError("Выбор уже зафиксирован")
        roles = {**self.choices[team_id], slot: character}
        rules.validate(roles)
        self.choices[team_id] = roles
        if confirm:
            ready.append(slot)
            if len(ready) == len(roles) and not self.initiative_team_id:
                self.initiative_team_id = team_id

    @property
    def everyone_ready(self) -> bool:
        return all(len(self.confirmed[key]) == len(slots) for key, slots in self.choices.items())

    def public(self) -> dict:
        # Never publish provisional roles, individual decisions or program revisions.
        return {
            "ready_counts": {tid: len(slots) for tid, slots in self.confirmed.items()},
            "initiative_team_id": self.initiative_team_id,
            "characters": self.choices if self.sealed else {},
        }
