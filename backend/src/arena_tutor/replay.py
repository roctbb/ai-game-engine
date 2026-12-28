"""Project one participant's observable state. Never forward a raw match payload."""

import json

from arena_tutor.rules import guide_for
from execution.domain.model import RunKind
from shared.kernel import InvariantViolationError


def pick(data, *keys):
    return {key: data[key] for key in keys if key in data}


def _scalar(value):
    return (
        value is None
        or isinstance(value, (bool, float, int))
        or (isinstance(value, str) and len(value) <= 128 and value.isprintable())
    )


def _public_values(data, names):
    return {name: data[name] for name in names if name in data and _scalar(data[name])}


def _snapshot(data, names):
    # The event belongs to this slot. Only flat, small arrays/maps of public values fit.
    values = _public_values(data, names)
    for name in names:
        value = data.get(name)
        if isinstance(value, list) and len(value) <= 64 and all(map(_scalar, value)):
            values[name] = value
        if (
            name == "neighbors"
            and isinstance(value, dict)
            and len(value) <= 16
            and all(
                isinstance(k, str) and len(k) <= 32 and isinstance(v, str) and len(v) == 1
                for k, v in value.items()
            )
        ):
            values[name] = value
    return values


def observation(profile, frame, team, slot, alias, single):
    spec = profile.replay if profile else None
    if spec and spec.view == "slot":
        player = next(
            (
                p
                for p in frame.get("players", [])
                if p.get("team_id") == team and p.get("slot") == slot
            ),
            None,
        )
        if not player:
            return {}
        result = _public_values(player, spec.player_fields)
        position = player.get("pos")
        if (
            isinstance(position, (list, tuple))
            and len(position) == 2
            and all(type(n) is int for n in position)
        ):
            result["pos"] = list(position)
        result.update(_public_values(frame, spec.frame_fields))
        side = player.get("side")
        if spec.coordinates == "mirror_y" and profile.grid and side and result.get("pos"):
            x, y = result["pos"]
            result["pos"] = [x, profile.grid.shape[1] - 1 - y]
        if spec.coordinates == "quarter_turns":
            # Older replays recorded bot inputs in world coordinates.
            turns = frame.get("teams", {}).get(team, {}).get("bot_turns", 0)
            if turns in (1, 2, 3) and result.get("pos"):
                x, y = result["pos"]
                for _ in range(turns):
                    x, y = frame["size"] - 1 - y, x
                result["pos"] = [x, y]
        if side is not None:
            for name, owner_field in spec.side_flags.items():
                if owner_field in frame:
                    result[name] = frame[owner_field] == side
        for name in spec.kind_fields:
            obj = frame.get(name)
            if isinstance(obj, dict) and "kind" in obj and _scalar(obj["kind"]):
                result[name] = obj["kind"]
        teams = frame.get("teams")
        if isinstance(teams, list) and isinstance(side, int) and 0 <= side < len(teams):
            result.update(_public_values(teams[side], spec.team_fields))
        return result
    if spec and spec.view == "alias":
        if alias not in spec.aliases:
            return {}
        result = {}
        for name, field in spec.alias_fields.items():
            by_alias = frame.get(field)
            if not isinstance(by_alias, dict) or alias not in by_alias:
                continue
            value = by_alias[alias]
            if isinstance(value, dict) and all(type(value.get(k)) is int for k in ("x", "y")):
                result[name] = pick(value, "x", "y")
                continue
            if _scalar(value) or (
                isinstance(value, (list, tuple))
                and len(value) == 2
                and all(type(n) is int for n in value)
            ):
                result[name] = value
        return result
    if spec and spec.view == "team_properties":
        for p in frame.get("players", []):
            props = p.get("properties", {})
            if props.get("team") == team:
                return _public_values(p, spec.player_fields) | _public_values(
                    props, spec.property_fields
                )
    if single:
        return pick(frame, "position", "action", "error")
    return {}


def project_turn(replay, slug, run, slot, tick, alias=None, *, profile=None):
    if profile is None:
        guide = guide_for(slug)
        profile = guide.profile if guide else None
    spec = profile.replay if profile else None
    frames = {
        f.get("tick"): f.get("frame") for f in replay.frames if isinstance(f.get("frame"), dict)
    }
    if tick not in frames:
        raise InvariantViolationError("Выберите кадр из повтора этого запуска")
    turn = {"tick": tick, "events": []}
    single = getattr(run, "run_kind", None) == RunKind.SINGLE_TASK
    for key, index in (("previous_frame", tick - 1), ("selected_frame", tick)):
        if index in frames:
            view = observation(profile, frames[index], run.team_id, slot, alias, single)
            if view:
                turn[key] = view
    # Prints may use the input tick while snapshots use the resulting frame.
    # Do not leak diagnostics from the following move when discussing this frame.
    for event in replay.events:
        if event.get("tick") not in {tick, max(0, tick - 1)}:
            continue
        if spec and spec.view == "slot":
            if event.get("team_id") != run.team_id or event.get("slot_key") != slot:
                continue
        elif spec and spec.view == "alias":
            if alias not in spec.aliases or (event.get("role") or event.get("slot")) != alias:
                continue
        elif spec and spec.view == "team_properties":
            if event.get("team_id") != run.team_id:
                continue
        else:
            # Unknown multiplayer formats cannot attribute a log by a shared slot name alone.
            if not single and (
                event.get("team_id") != run.team_id or event.get("slot_key") != slot
            ):
                continue
            if single and event.get("role", slot) != slot:
                continue
        if (
            spec
            and spec.view == "slot"
            and spec.snapshot_fields
            and event.get("type") == "debug_snapshot"
            and event.get("tick") == tick
        ):
            turn["before_move"] = _snapshot(event, spec.snapshot_fields)
        if event.get("type") == "debug_snapshot" and single and event.get("tick") == tick:
            trace = pick(event, "line", "arguments", "returned", "exception")
            if len(json.dumps(trace, ensure_ascii=False)) <= 5000:
                turn["debug_snapshot"] = trace
        if spec and spec.previous_logs and event.get("tick") != max(0, tick - 1):
            continue
        if event.get("type") in {
            "bot_error",
            "bot_print",
            "bot_timeout",
            "runtime_error",
            "compile_error",
            "bot_crash",
        }:
            turn["events"].append(
                pick(event, "tick", "type") | {"message": str(event.get("message", ""))[:480]}
            )
    turn["events"] = turn["events"][-8:]
    return turn
