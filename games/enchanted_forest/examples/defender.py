from collections import deque


last_steps = []
yield_until = 0
built = False
last_pos = {}


def rival_gate(state, team):
    # Внешние ворота постоянны. Выбираем узкий проход у следующего соперника.
    teams = list(state["teams"])
    rival = teams[(teams.index(team) + 1) % len(teams)]
    home = state["teams"][rival]["home"]
    edge = state["size"] - 1
    gates = [(8, 5), (edge - 5, 8), (edge - 8, edge - 5), (5, edge - 8)]
    return min(gates, key=lambda g: abs(g[0] - home[0]) + abs(g[1] - home[1]))


def predict_targets(field, state, team):
    # Сначала соперники шагают. Целимся на один шаг вперёд.
    targets = set()
    for (a, b), player in state["players"].items():
        if player["team_id"] == team:
            continue
        key = player["team_id"], player["slot"]
        t, old_x, old_y = last_pos.get(key, (0, a, b))
        last_pos[key] = state["tick"], a, b
        # Перехватываем и тех, кто ещё только идёт за подарками.
        if player["immune"] > 1:
            continue
        u, v = a + (a - old_x), b + (b - old_y)
        if t + 1 == state["tick"] and 0 <= u < len(field) and 0 <= v < len(field[u]) and field[u][v] in ".*b":
            targets.add((u, v))
        else:
            targets.add((a, b))
    return targets


def make_move(x, y, field, state):
    me = state["players"][(x, y)]
    targets = predict_targets(field, state, me["team_id"])
    # При встрече в воротах герои по очереди уступают друг другу дорогу.
    global yield_until, built
    if state["tick"] < yield_until:
        return "stay"
    last_steps.append((x, y))
    if len(last_steps) > 3:
        last_steps.pop(0)
    if len(last_steps) == 3 and last_steps[0] != last_steps[1] and last_steps[2:] == last_steps[:-2]:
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
                gifts.add((a, b))
    directions = [(1, 0, "right"), (0, 1, "down"), (-1, 0, "left"), (0, -1, "up")]
    gate = rival_gate(state, me["team_id"])
    if gate in state["drift_turns"] or state["tick"] >= 80:
        built = True
    if not me["snow"] or (not built and me["snow"] < 3):
        return "collect"
    shots = directions + [
        (1, 1, "down_right"),
        (-1, 1, "down_left"),
        (1, -1, "up_right"),
        (-1, -1, "up_left"),
    ]
    # В таймере есть и свои сугробы. Они тоже останавливают снежок.
    barriers = state["drift_turns"]
    for dx, dy, step in shots:
        for i in range(1, me["reach"] + 1):
            q = x + dx * i, y + dy * i
            if (
                dx
                and dy
                and (
                    (q[0] - dx, q[1]) in walls
                    or (q[0], q[1] - dy) in walls
                    or (q[0] - dx, q[1]) in barriers
                    or (q[0], q[1] - dy) in barriers
                )
            ):
                break
            if q in targets:
                return "shoot_" + step
            if q in walls or q in barriers:
                break
    center = state["size"] // 2
    goals = {(center + dx * 3, center + dy * 3) for dx, dy, step in directions}
    if not built:
        # У узких ворот два подхода. Если первый занят, зайдём с другой стороны.
        gx, gy = gate
        goals = set()
        for dx, dy, step in directions:
            approach = (gx - dx, gy - dy)
            if (x, y) == approach:
                if gate not in walls and gate not in gifts:
                    return "build_" + step
                return "stay"
            if approach not in walls:
                goals.add(approach)
    if (x, y) in goals and me["collect_gain"]:
        return "collect"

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
            seen.add(q)
            if first == "stay" and q in drifts:
                step = "dig_" + step
            queue.append((*q, step if first == "stay" else first))
    return "stay"
