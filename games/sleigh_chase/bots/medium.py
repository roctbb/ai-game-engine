trail = []


def find(field, state, symbol):
    for a, col in enumerate(field):
        if symbol in col:
            return a, col.index(symbol)
    return state["covered"].get(symbol)


def make_move(x, y, field, state):
    actions = state["actions"]
    if "ammo" in state:
        # Целимся в выпавший подарок, курьера или вражеского стрелка.
        if not state["ammo"] and "load" in actions:
            return "load"
        gift = find(field, state, "p")
        symbol = "e" if state["enemy_has_gift"] else "g"
        target = (gift or find(field, state, symbol))[0]
        if abs(x - target) > 1:
            return "jump " + str(target)
        shot = ("shoot_left", "shoot", "shoot_right")[target - x + 1]
        return shot if shot in actions else "stay"
    if "snow" in state:
        # Выдвигаем укрытие к берегу и поддерживаем его в рабочем состоянии.
        for command in ("repair 1", "build", "push", "collect"):
            if command in actions:
                return command
        return "stay"

    bank = state["bank"]
    gift = find(field, state, "P")
    if y < bank[x]:
        return "down"
    if state["has_gift"]:
        tx = min((a for a, col in enumerate(field) if col[15] not in "BS"), key=lambda a: abs(a - x))
        ty = 15
    else:
        tx = gift[0] if gift else state["next_x"]
        ty = max(bank[tx], gift[1]) if gift else bank[tx]
        if gift and (x, y) == (tx, ty) and "up" in actions:
            return "up"
    snowman = find(field, state, "S")
    moves = {cmd: pos for cmd, pos in state["moves"].items() if pos != snowman}
    moves["stay"] = (x, y)
    trail.append((x, y))
    if len(trail) > 6:
        trail.pop(0)

    def cost(command):
        u, v = moves[command]
        return abs(u - tx) + abs(v - ty) + 2 * trail.count((u, v))

    return min(moves, key=cost)
