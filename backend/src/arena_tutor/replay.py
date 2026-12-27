"""Project one participant's observable state. Never forward a raw match payload."""

import json

from execution.domain.model import RunKind
from shared.kernel import InvariantViolationError


def pick(data, *keys):
    return {key: data[key] for key in keys if key in data}


def observation(slug, frame, team, slot, alias, single):
    if slug in {"sleigh_chase_v1", "enchanted_forest_v1"}:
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
        result = pick(
            player,
            "pos",
            "role",
            "stun",
            "ammo",
            "packing",
            "remaining",
            "frozen",
            "snow",
            "gifts",
            "immune",
        )
        if slug == "sleigh_chase_v1":
            side = player.get("side")
            if side and result.get("pos"):
                x, y = result["pos"]
                result["pos"] = [x, 16 - y]
            result["has_gift"] = frame.get("carrier") == side
            result.update(pick(frame, "gift_turns_left"))
            result["weather"] = frame.get("weather", {}).get("kind")
            if side in (0, 1) and len(frame.get("teams", [])) > side:
                result.update(pick(frame["teams"][side], "delivered", "snow"))
        else:
            result.update(pick(frame, "event"))
        return result
    if slug == "gem_race_v1":
        return {
            "position": frame.get("positions", {}).get(alias),
            "invalid_moves": frame.get("invalid_moves", {}).get(alias),
        }
    if slug == "tanks_ctf_v1":
        for p in frame.get("players", []):
            props = p.get("properties", {})
            if props.get("team") == team:
                return pick(p, "x", "y", "point") | pick(props, "life", "speed", "power")
    if single:
        return pick(frame, "position", "action", "error")
    return {}


def project_turn(replay, slug, run, slot, tick, alias=None):
    frames = {
        f.get("tick"): f.get("frame") for f in replay.frames if isinstance(f.get("frame"), dict)
    }
    if tick not in frames:
        raise InvariantViolationError("Выберите кадр из повтора этого запуска")
    turn = {"tick": tick, "events": []}
    single = getattr(run, "run_kind", None) == RunKind.SINGLE_TASK
    for key, index in (("previous_frame", tick - 1), ("selected_frame", tick)):
        if index in frames:
            view = observation(slug, frames[index], run.team_id, slot, alias, single)
            if view:
                turn[key] = view
    # Prints in the forest use the input tick. Debug snapshots use the resulting frame.
    # Do not leak diagnostics from the following move when discussing this frame.
    for event in replay.events:
        if event.get("tick") not in {tick, max(0, tick - 1)}:
            continue
        if slug in {"sleigh_chase_v1", "enchanted_forest_v1"}:
            if event.get("team_id") != run.team_id or event.get("slot_key") != slot:
                continue
        elif slug == "gem_race_v1":
            if not alias or (event.get("role") or event.get("slot")) != alias:
                continue
        elif slug == "tanks_ctf_v1":
            if event.get("team_id") != run.team_id:
                continue
        else:
            # Unknown multiplayer formats cannot attribute a log by a shared slot name alone.
            if not single and (event.get("team_id") != run.team_id or event.get("slot_key") != slot):
                continue
            if single and event.get("role", slot) != slot:
                continue
        if (
            slug in {"sleigh_chase_v1", "enchanted_forest_v1"}
            and event.get("type") == "debug_snapshot"
            and event.get("tick") == tick
        ):
            turn["before_move"] = pick(
                event,
                "x",
                "y",
                "neighbors",
                "actions",
                "wind",
                "has_gift",
                "gift_turns_left",
                "ammo",
                "snow",
                "returned",
            )
        if (
            event.get("type") == "debug_snapshot"
            and single
            and event.get("tick") == tick
        ):
            trace = pick(event, "line", "arguments", "returned", "exception")
            if len(json.dumps(trace, ensure_ascii=False)) <= 5000:
                turn["debug_snapshot"] = trace
        if slug == "enchanted_forest_v1" and event.get("tick") != max(0, tick - 1):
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
