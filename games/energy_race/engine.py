from __future__ import annotations

import json
import os
import random
from typing import Any, Callable


_WIDTH = 12
_HEIGHT = 12
_MAX_TURNS = 100
_BATTERY_MAX = 24
_SLOTS = ("solar", "lunar")
_STARTS = {"solar": (1, 1), "lunar": (10, 10)}
_RANDOM_WALLS = 18
_ENERGY_TOTAL = 14
_CHARGERS_TOTAL = 4
_DELTAS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0), "stay": (0, 0)}
_BORDER_WALLS = {
    *{(x, 0) for x in range(_WIDTH)}, *{(x, _HEIGHT - 1) for x in range(_WIDTH)},
    *{(0, y) for y in range(_HEIGHT)}, *{(_WIDTH - 1, y) for y in range(_HEIGHT)},
}


def run(context: dict[str, Any] | None = None) -> dict[str, object]:
    ctx = context or _load_context()
    events: list[dict[str, object]] = []
    print_context = {"tick": 0}
    role_code, role_team, role_name = _resolve_participants(ctx)
    bots = {role: _build_fn(role_code.get(role, ''), role, events, print_context) for role in _SLOTS}
    game_map = _build_map(ctx)
    walls = game_map["walls"]
    energy = game_map["energy"]
    chargers = game_map["chargers"]
    assert isinstance(walls, set) and isinstance(energy, set) and isinstance(chargers, set)
    collision_rng = random.Random(_map_seed(ctx, "energy_race_offline") + ":collisions")

    positions = dict(_STARTS)
    batteries = {slot: _BATTERY_MAX for slot in _SLOTS}
    collected = {slot: 0 for slot in _SLOTS}
    invalid = {slot: 0 for slot in _SLOTS}
    turns = 0

    def current_scores() -> dict[str, int]:
        return {slot: collected[slot] * 100 + batteries[slot] - invalid[slot] * 10 for slot in _SLOTS}

    frames = [_frame(0, "running", positions, walls, energy, chargers, batteries, collected, invalid, labels=role_name, slot_scores=current_scores())]

    for turn in range(_MAX_TURNS):
        if not energy:
            break
        print_context["tick"] = turn
        intents: dict[str, tuple[int, int]] = {}
        for slot in _SLOTS:
            fn, _compile_error = bots[slot]
            x, y = positions[slot]
            action = _safe_call(fn, x, y, _board(walls, energy, chargers, positions, slot), batteries[slot], slot)
            if action not in _DELTAS or batteries[slot] <= 0:
                invalid[slot] += 1
                action = "stay"
            target = _move((x, y), str(action))
            if target in walls:
                invalid[slot] += 1
                target = (x, y)
            intents[slot] = target

        intents = _resolve_random_cell_collisions(_SLOTS, positions, intents, events, turn, collision_rng)

        positions = intents
        for slot in _SLOTS:
            if positions[slot] in chargers:
                batteries[slot] = _BATTERY_MAX
                events.append({"type": "charge", "tick": turn + 1, "slot": slot})
            elif batteries[slot] > 0:
                batteries[slot] -= 1
            if positions[slot] in energy:
                energy.remove(positions[slot])
                collected[slot] += 1
                events.append({"type": "energy", "tick": turn + 1, "slot": slot})

        turns = turn + 1
        frames.append(_frame(turns, "running", positions, walls, energy, chargers, batteries, collected, invalid, labels=role_name, slot_scores=current_scores()))

    compile_errors = {slot: err for slot, (_fn, err) in bots.items() if err}
    slot_scores = current_scores()
    scores = {role_team[slot]: max(0, slot_scores[slot]) for slot in _SLOTS}
    placements = _placements(role_team, slot_scores)
    metrics: dict[str, object] = {
        "turns": turns,
        "winner_slot": max(_SLOTS, key=lambda slot: (slot_scores[slot], collected[slot])),
        "winner_slots": _winner_slots(slot_scores),
        "is_tie": _is_tie(slot_scores),
        "collected": collected,
        "energy_total": _ENERGY_TOTAL,
        "energy_left": len(energy),
        "chargers_total": _CHARGERS_TOTAL,
        "batteries": batteries,
        "walls_total": len(walls) - len(_BORDER_WALLS),
        "invalid_moves": invalid,
        "slot_scores": slot_scores,
    }
    if compile_errors:
        metrics["compile_errors"] = compile_errors
        for slot, message in compile_errors.items():
            events.append({"type": "compile_error", "slot": slot, "message": message})
    frames.append(_frame(len(frames), "finished", positions, walls, energy, chargers, batteries, collected, invalid, slot_scores, labels=role_name))
    payload: dict[str, object] = {"status": "finished", "metrics": metrics, "frames": frames, "events": events, "scores": scores}
    payload["placements"] = placements
    return payload


def _load_context() -> dict[str, Any]:
    raw = os.getenv("AGP_RUN_CONTEXT")
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}



def _resolve_participants(ctx):
    participants = ctx.get('participants')
    if isinstance(participants, list) and len(participants) >= 2:
        role_code = {}
        role_team = {}
        role_name = {}
        for i, role in enumerate(_SLOTS):
            p = participants[i]
            codes = p.get('codes_by_slot') if isinstance(p, dict) else {}
            code = codes.get('player', '') if isinstance(codes, dict) else ''
            role_code[role] = str(code) if code else ''
            tid = str(p.get('team_id', role)) if isinstance(p, dict) else role
            role_team[role] = tid
            name = p.get('display_name') or p.get('captain_user_id') if isinstance(p, dict) else None
            role_name[role] = str(name) if name else tid
        return role_code, role_team, role_name
    codes = ctx.get('codes_by_slot')
    if isinstance(codes, dict):
        role_code = {r: str(codes.get(r) or codes.get('player') or '') for r in _SLOTS}
        role_team = {r: f'team-{r}' for r in _SLOTS}
        return role_code, role_team, dict(role_team)
    role_team = {r: f'team-{r}' for r in _SLOTS}
    return {r: '' for r in _SLOTS}, role_team, dict(role_team)



def _map_seed(context, fallback):
    participants = context.get('participants')
    if isinstance(participants, list) and len(participants) >= 2:
        run_ids = [str(p.get('run_id', '')) for p in participants if isinstance(p, dict) and p.get('run_id')]
        seed = min(run_ids) if run_ids else context.get('run_id', fallback)
    else:
        seed = context.get('run_id')
    if not isinstance(seed, str) or not seed:
        seed = fallback
    return seed

def _build_fn(code, role, events, print_context):
    namespace = {'__builtins__': _builtins(role, events, print_context)}
    compile_error = None
    if code.strip():
        try:
            exec(code, namespace, namespace)
        except Exception as exc:
            compile_error = str(exc)
    fn = namespace.get("make_move") or namespace.get("choose_move")
    return (fn if callable(fn) else _fallback_move), compile_error

def _build_map(context: dict[str, Any]) -> dict[str, object]:
    seed = _map_seed(context, "energy_race_offline")
    rng = random.Random(seed)
    starts = set(_STARTS.values())
    candidates = [(x, y) for y in range(1, _HEIGHT - 1) for x in range(1, _WIDTH - 1) if (x, y) not in starts]
    for _attempt in range(500):
        rng.shuffle(candidates)
        walls = set(_BORDER_WALLS) | set(candidates[:_RANDOM_WALLS])
        shared = sorted((_reachable_cells(_STARTS["solar"], walls) & _reachable_cells(_STARTS["lunar"], walls)) - starts)
        if len(shared) < _ENERGY_TOTAL + _CHARGERS_TOTAL + 8:
            continue
        rng.shuffle(shared)
        return {"walls": walls, "energy": set(shared[:_ENERGY_TOTAL]), "chargers": set(shared[_ENERGY_TOTAL:_ENERGY_TOTAL + _CHARGERS_TOTAL])}
    walls = set(_BORDER_WALLS)
    shared = sorted((_reachable_cells(_STARTS["solar"], walls) & _reachable_cells(_STARTS["lunar"], walls)) - starts)
    rng.shuffle(shared)
    return {"walls": walls, "energy": set(shared[:_ENERGY_TOTAL]), "chargers": set(shared[_ENERGY_TOTAL:_ENERGY_TOTAL + _CHARGERS_TOTAL])}


def _build_player_fn(context: dict[str, Any], slot: str, events: list[dict[str, object]], print_context: dict[str, int]) -> tuple[Callable[..., object], str | None]:
    code = ""
    codes = context.get("codes_by_slot")
    if isinstance(codes, dict) and isinstance(codes.get(slot), str):
        code = str(codes[slot])
    namespace = {"__builtins__": _builtins(slot, events, print_context)}
    compile_error: str | None = None
    if code.strip():
        try:
            exec(code, namespace, namespace)
        except Exception as exc:
            compile_error = str(exc)
    fn = namespace.get("make_move") or namespace.get("choose_move")
    return (fn if callable(fn) else _fallback_move), compile_error


def _builtins(slot: str, events: list[dict[str, object]], print_context: dict[str, int]) -> dict[str, object]:
    def bot_print(*values: object, sep: str = " ", end: str = "\n", file: object | None = None, flush: bool = False) -> None:
        if file is not None:
            return
        message = sep.join(str(value) for value in values)
        if end and end != "\n":
            message += end
        for line in message.splitlines() or [""]:
            events.append({"type": "bot_print", "tick": int(print_context.get("tick", 0)), "role": slot, "message": line})

    def safe_import(name: str, globals_value: object = None, locals_value: object = None, fromlist: tuple[str, ...] = (), level: int = 0) -> object:
        if level != 0 or name.split(".", 1)[0] != "copy":
            raise ImportError(f"Importing module {name!r} is forbidden")
        return __import__(name, globals_value, locals_value, fromlist, level)
    return {
        "__import__": safe_import, "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict, "enumerate": enumerate, "float": float, "int": int, "len": len, "list": list, "max": max, "min": min, "print": bot_print, "range": range, "set": set, "str": str, "sum": sum, "tuple": tuple, "zip": zip}


def _safe_call(fn: Callable[..., object], x: int, y: int, board: list[list[int]], battery: int, slot: str) -> object:
    try:
        return fn(x, y, board, battery, slot)
    except TypeError:
        try:
            return fn(x, y, board, battery)
        except TypeError:
            try:
                return fn(x, y, board)
            except Exception:
                return None
        except Exception:
            return None
    except Exception:
        return None


def _fallback_move(_x: int, _y: int, _board_value: list[list[int]], _battery: int = 0, _slot: str = "") -> str:
    return "stay"


def _board(walls: set[tuple[int, int]], energy: set[tuple[int, int]], chargers: set[tuple[int, int]], positions: dict[str, tuple[int, int]], viewer: str) -> list[list[int]]:
    board = [[0 for _ in range(_HEIGHT)] for _ in range(_WIDTH)]
    for x, y in walls:
        board[x][y] = -1
    for x, y in energy:
        board[x][y] = 1
    for x, y in chargers:
        board[x][y] = 2
    opponent = "lunar" if viewer == "solar" else "solar"
    ox, oy = positions[opponent]
    board[ox][oy] = -2
    return board


def _move(position: tuple[int, int], action: str) -> tuple[int, int]:
    dx, dy = _DELTAS[action]
    return position[0] + dx, position[1] + dy


def _resolve_random_cell_collisions(slots: tuple[str, ...], positions: dict[str, tuple[int, int]], intents: dict[str, tuple[int, int]], events: list[dict[str, object]], turn: int, rng: random.Random) -> dict[str, tuple[int, int]]:
    result = dict(intents)
    by_target: dict[tuple[int, int], list[str]] = {}
    for slot, target in intents.items():
        by_target.setdefault(target, []).append(slot)
    for target, contenders in by_target.items():
        if len(contenders) <= 1:
            continue
        incumbents = [slot for slot in contenders if positions[slot] == target]
        winner = rng.choice(incumbents or contenders)
        blocked = [slot for slot in contenders if slot != winner]
        for slot in blocked:
            result[slot] = positions[slot]
        events.append({"type": "collision_bounce", "tick": turn + 1, "slots": contenders, "winner": winner, "blocked": blocked, "x": target[0], "y": target[1]})
    for index, first in enumerate(slots):
        for second in slots[index + 1:]:
            if intents[first] == positions[second] and intents[second] == positions[first]:
                result[first] = positions[first]
                result[second] = positions[second]
                events.append({"type": "swap_blocked", "tick": turn + 1, "slots": [first, second]})
    return result


def _reachable_cells(start: tuple[int, int], walls: set[tuple[int, int]]) -> set[tuple[int, int]]:
    queue = [start]
    seen = {start}
    head = 0
    while head < len(queue):
        current = queue[head]
        head += 1
        for action in ("up", "down", "left", "right"):
            nxt = _move(current, action)
            if nxt in walls or nxt in seen:
                continue
            seen.add(nxt)
            queue.append(nxt)
    return seen




def _winner_slots(slot_scores: dict[str, int]) -> list[str]:
    best = max(slot_scores.values()) if slot_scores else 0
    return [slot for slot in _SLOTS if slot_scores.get(slot, 0) == best]

def _is_tie(slot_scores: dict[str, int]) -> bool:
    return len(_winner_slots(slot_scores)) > 1

def _placements(role_team: dict[str, str], slot_scores: dict[str, int]) -> dict[str, int]:
    ordered = sorted(_SLOTS, key=lambda slot: slot_scores[slot], reverse=True)
    result: dict[str, int] = {}
    last_score: int | None = None
    last_place = 0
    for index, slot in enumerate(ordered, start=1):
        score = slot_scores[slot]
        if score != last_score:
            last_place = index
            last_score = score
        result[role_team[slot]] = last_place
    return result


def _frame(tick: int, phase: str, positions: dict[str, tuple[int, int]], walls: set[tuple[int, int]], energy: set[tuple[int, int]], chargers: set[tuple[int, int]], batteries: dict[str, int], collected: dict[str, int], invalid: dict[str, int], slot_scores: dict[str, int] | None = None, labels: dict[str, str] | None = None) -> dict[str, object]:
    frame: dict[str, object] = {
        "board": _board(walls, energy, chargers, positions, "solar"),
        "boards": {slot: _board(walls, energy, chargers, positions, slot) for slot in _SLOTS},
        "width": _WIDTH,
        "height": _HEIGHT,
        "labels": {slot: (labels or {}).get(slot, slot) for slot in _SLOTS},
        "positions": {slot: {"x": pos[0], "y": pos[1]} for slot, pos in positions.items()},
        "batteries": batteries,
        "battery_max": _BATTERY_MAX,
        "collected": collected,
        "energy_left": len(energy),
        "invalid_moves": invalid,
    }
    if slot_scores is not None:
        frame["slot_scores"] = slot_scores
    return {"tick": tick, "phase": phase, "frame": frame}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
