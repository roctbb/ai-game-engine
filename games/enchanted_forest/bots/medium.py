from collections import deque


STEPS = [(1, 0, "right"), (0, 1, "down"), (-1, 0, "left"), (0, -1, "up")]


def make_move(x, y, field, state):
    me = state["players"][x, y]
    team = me["team_id"]
    bases = state["bases"]
    if me["role"] == "grinch":
        if not me["snow"]:
            return "collect"
        goals = {pos for pos, p in state["players"].items() if p["team_id"] != team}
        for dx, dy, step in STEPS:
            for i in range(1, me["reach"] + 1):
                u, v = x + dx * i, y + dy * i
                if not (0 <= u < len(field) and 0 <= v < len(field)):
                    break
                if (u, v) in goals:
                    return "shoot_" + step
                if (u, v) in state["drift_turns"] or field[u][v] not in ".*b":
                    break
    elif me["gifts"]:
        # Домик всегда в (2, 2). Клетки сдачи вокруг него меняются на ярмарке.
        goals = {pos for pos, owner in bases.items() if owner == team}
    else:
        goals = {
            (a, b) for a, column in enumerate(field) for b, cell in enumerate(column)
            if cell == "*" and (a, b) not in bases
        }

    # Кратчайший путь по четырём направлениям. У Гринча цель занята соперником.
    queue = deque([(x, y, None)])
    seen = {(x, y)}
    while queue:
        a, b, first = queue.popleft()
        for dx, dy, step in STEPS:
            u, v = a + dx, b + dy
            if (u, v) in seen or not (0 <= u < len(field) and 0 <= v < len(field)):
                continue
            seen.add((u, v))
            if (u, v) in goals and (me["role"] == "grinch" or (u, v) not in state["players"]):
                return first or step
            if field[u][v] in ".*b":
                queue.append((u, v, first or step))
    return "stay"
