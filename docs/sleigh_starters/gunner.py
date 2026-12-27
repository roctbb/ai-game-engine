TARGET_GIFT = False


def find(field, state, letter):
    for u in range(len(field)):
        if letter in field[u]:
            return u, field[u].index(letter)
    return state["covered"].get(letter)


def make_move(x, y, field, state):
    actions = state["actions"]
    gift = find(field, state, "p")
    urgent = state["enemy_has_gift"] or gift
    if "load" in actions and (state["ammo"] == 0 or not urgent):
        return "load"
    aim, row = find(field, state, "e")
    if state["enemy_has_gift"] and "load" in actions:
        for column in field[max(0, aim - 1) : aim + 2]:
            if "w" in column[row - 1 : row + 2]:
                return "load"
    if TARGET_GIFT and gift:
        aim, row = gift
    if abs(aim - x) > 1:
        return "jump " + str(aim)
    if "shoot" not in actions:
        return "load" if "load" in actions else "stay"
    if aim == x:
        return "shoot"
    return "shoot_left" if aim < x else "shoot_right"
