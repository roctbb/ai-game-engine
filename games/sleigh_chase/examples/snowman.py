RESCUE = True
REPAIR = True


def find(field, state, letter):
    for u in range(len(field)):
        if letter in field[u]:
            return u, field[u].index(letter)
    return state["covered"].get(letter)


def escort(x, y, field, state, elf):
    ex, ey = elf
    gift = find(field, state, "P")
    column = gift[0] if gift else ex
    # В соседнем столбце можно принять удар и оставить эльфу дорогу.
    target = column - 1 if column > 10 else column + 1
    bank = state["bank"][column]
    row = 15
    if state["has_gift"]:
        row = min(14, ey + 1)
    elif gift and abs(ex - column) + abs(ey - bank) <= 3:
        row = bank + 1

    moves = state["moves"]
    if y < row and "down" in moves and moves["down"] != elf:
        return "down"
    if x < target and "right" in moves and moves["right"] != elf:
        return "right"
    if x > target and "left" in moves and moves["left"] != elf:
        return "left"
    if y > row and x != column and "up" in moves and moves["up"] != elf:
        return "up"
    return "collect" if "collect" in state["actions"] else "stay"


def make_move(x, y, field, state):
    actions = state["actions"]
    bank = state["bank"]
    if REPAIR:
        for repair in ["repair 1", "repair 2"]:
            if repair in actions:
                return repair

    # Остановиться в клетке от берега. Эльф сможет вернуться со льда.
    if field[x][y - 1] == "W" and y - 2 > bank[x]:
        if "push" in actions:
            return "push"
        if not state["snow"] or field[x][y - 2] == "E":
            return "collect" if "collect" in actions else "stay"
    walls = [u for u in range(len(field)) if "W" in field[u]]
    elf = find(field, state, "E")
    if state["has_gift"] or len(walls) == 2:
        return escort(x, y, field, state, elf)
    if y < 15:
        return "down"

    # Две разные дорожки на короткой половине реки, без ёлок.
    direction = -1 if bank[6] > bank[14] else 1
    first = 10 + direction
    second = 10 + 5 * direction
    goal = second if first in walls else first
    if RESCUE and first in walls:
        gift = find(field, state, "P")
        if gift and (gift[0] - 10) * direction >= 3:
            column = gift[0]
            goal = column + direction if 1 < column < 19 else column - direction
    if x != goal:
        return "right" if x < goal else "left"
    if "build" in actions:
        return "build"
    return "collect" if "collect" in actions else "stay"
