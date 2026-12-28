# К цели по прямой, без планирования обхода. Сдаём каждый подарок сразу.
STEPS = [(1, 0, "right"), (-1, 0, "left"), (0, 1, "down"), (0, -1, "up")]
previous = None


def make_move(x, y, field, state):
    global previous
    me = state["players"][x, y]
    team = me["team_id"]
    bases = state["bases"]
    if me["role"] == "grinch":
        if not me["snow"]:
            return "collect"
        goals = {pos for pos, p in state["players"].items() if p["team_id"] != team}
        for dx, dy, step in STEPS:
            if (x + dx, y + dy) in goals:
                return "shoot_" + step
    elif me["gifts"]:
        # Домик всегда в (2, 2). Клетки сдачи вокруг него меняются на ярмарке.
        goals = {pos for pos, owner in bases.items() if owner == team}
    else:
        goals = {
            (a, b) for a, column in enumerate(field) for b, cell in enumerate(column)
            if cell == "*" and (a, b) not in bases
        }
    if not goals:
        return "stay"
    a, b = min(goals, key=lambda p: abs(x - p[0]) + abs(y - p[1]))
    choices = []
    for dx, dy, step in STEPS:
        u, v = x + dx, y + dy
        if 0 <= u < len(field) and 0 <= v < len(field) and field[u][v] in ".*b":
            choices.append((abs(u - a) + abs(v - b) + 3 * ((u, v) == previous), step))
    previous = x, y
    return min(choices)[1] if choices else "stay"
