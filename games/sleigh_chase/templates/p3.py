def find(field, state, letter):
    for u in range(len(field)):
        if letter in field[u]:
            return u, field[u].index(letter)
    return state["covered"].get(letter)


def make_move(x, y, field, state):
    actions = state["actions"]
    goal = 9 if state["bank"][9] == 10 else 11
    if "repair 1" in actions:
        return "repair 1"
    if state["has_gift"]:
        ex, ey = find(field, state, "E")
        side = ex + 1 if ex < 20 else ex - 1
        moves = state["moves"]
        if x < side and "right" in moves and moves["right"] != (ex, ey):
            return "right"
        if x > side and "left" in moves and moves["left"] != (ex, ey):
            return "left"
        if y > ey + 1 and "up" in moves:
            return "up"
        if y < ey + 1 and "down" in moves and moves["down"] != (ex, ey):
            return "down"
        return "stay"
    if field[x][y - 1] == "W" and y - 2 > state["bank"][x]:
        if "push" in actions:
            return "push"
        if "collect" in actions:
            return "collect"
    if y < 15:
        return "down"
    if "W" not in field[goal]:
        if x != goal:
            return "right" if x < goal else "left"
        if "build" in actions:
            return "build"
    return "collect" if "collect" in actions else "stay"
