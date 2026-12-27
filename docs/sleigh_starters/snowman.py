def find(field, state, letter):
    for u in range(len(field)):
        if letter in field[u]:
            return u, field[u].index(letter)
    return state["covered"].get(letter)


def escort(x, y, field, state):
    ex, ey = find(field, state, "E")
    target = ex + 1 if ex < 10 else ex - 1
    moves = state["moves"]
    if x < target and "right" in moves and moves["right"] != (ex, ey):
        return "right"
    if x > target and "left" in moves and moves["left"] != (ex, ey):
        return "left"
    if y > ey + 1 and "up" in moves and moves["up"] != (ex, ey):
        return "up"
    if y < ey + 1 and "down" in moves and moves["down"] != (ex, ey):
        return "down"
    return "stay"


def make_move(x, y, field, state):
    if state["has_gift"]:
        return escort(x, y, field, state)
    if field[x][y - 1] == "W" and y - 2 > state["bank"][x]:
        if "push" in state["actions"]:
            return "push"
        if state["snow"] == 0 or field[x][y - 2] == "E":
            return "collect" if "collect" in state["actions"] else "stay"
    if y < 15:
        return "down"

    for repair in ["repair 1", "repair 2"]:
        if repair in state["actions"]:
            return repair
    walls = [u for u in range(len(field)) if "W" in field[u]]
    if len(walls) < 2:
        first, second = 9, 5
        if state["bank"][6] < state["bank"][14]:
            first, second = 11, 15
        goal = second if first in walls else first
        if x != goal:
            return "right" if x < goal else "left"
        if "build" in state["actions"]:
            return "build"
    return "collect" if "collect" in state["actions"] else "stay"
