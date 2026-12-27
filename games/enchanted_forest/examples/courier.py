from collections import deque


last_steps = []
yield_until = 0


def make_move(x, y, field, state):
    me = state["players"][(x, y)]
    # При встрече в воротах герои по очереди уступают друг другу дорогу.
    global yield_until
    if state["tick"] < yield_until:
        return "stay"
    last_steps.append((x, y))
    if len(last_steps) > 5:
        last_steps.pop(0)
    if len(last_steps) == 5 and last_steps[0] != last_steps[1] and last_steps[2:] == last_steps[:-2]:
        last_steps.clear()
        teams = list(state["teams"])
        pause = (teams.index(me["team_id"]) + state["tick"] // 10) % len(teams)
        yield_until = state["tick"] + 1 + pause
        return "stay"

    walls = set()
    drifts = set()
    gifts = set()
    for a, column in enumerate(field):
        for b, cell in enumerate(column):
            if cell in "#HTDEG" and (a, b) != (x, y):
                walls.add((a, b))
            elif cell in "123":
                drifts.add((a, b))
            elif cell == "*":
                # У домика звёздочки обозначают запас. Ищем подарки на снегу.
                owner = state["bases"].get((a, b))
                if owner is not None:
                    hx, hy = state["teams"][owner]["home"]
                    if abs(a - hx) <= 1 and abs(b - hy) <= 1:
                        continue
                gifts.add((a, b))
    directions = [(1, 0, "right"), (0, 1, "down"), (-1, 0, "left"), (0, -1, "up")]
    directions += [(1, 1, "down_right"), (-1, 1, "down_left"), (1, -1, "up_right"), (-1, -1, "up_left")]
    goals = gifts
    if me["gifts"] >= me["capacity"] or (me["gifts"] and not goals):
        goals = {pos for pos, owner in state["bases"].items() if owner == me["team_id"]}

    # Только эльф может расчистить проход. Остальные ищут обход.
    if me["role"] != "elf":
        walls.update(drifts)
    queue = deque([(x, y, "stay")])
    seen = {(x, y)}
    while queue:
        a, b, first = queue.popleft()
        if (a, b) in goals:
            return first
        for dx, dy, step in directions:
            q = a + dx, b + dy
            if q in seen or q in walls or not (0 <= q[0] < state["size"] and 0 <= q[1] < state["size"]):
                continue
            if (
                dx
                and dy
                and (
                    q in drifts
                    or (a + dx, b) in walls
                    or (a, b + dy) in walls
                    or (a + dx, b) in drifts
                    or (a, b + dy) in drifts
                )
            ):
                continue
            seen.add(q)
            if first == "stay" and q in drifts:
                step = "dig_" + step
            queue.append((*q, step if first == "stay" else first))
    return "stay"
