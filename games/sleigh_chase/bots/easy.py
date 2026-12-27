def make_move(x, y, field, state):
    actions = state["actions"]
    if "ammo" in state:
        # Держим центр реки под обстрелом.
        if "e" in field[x] and "shoot" in actions:
            return "shoot"
        return "load" if "load" in actions else "stay"
    if "snow" in state:
        for command in ("build", "repair 1", "collect"):
            if command in actions:
                return command
        return "stay"

    # Реагируем только на уже упавший подарок.
    if state["has_gift"]:
        tx = min((a for a, col in enumerate(field) if col[15] != "B"), key=lambda a: abs(a - x))
        ty = 15
    else:
        tx, ty = next(((a, col.index("P")) for a, col in enumerate(field) if "P" in col), (10, 15))
    moves = dict(state["moves"], stay=(x, y))
    return min(moves, key=lambda cmd: abs(moves[cmd][0] - tx) + abs(moves[cmd][1] - ty), default="stay")
