def find(field, state, letter):
    for u in range(len(field)):
        if letter in field[u]:
            return u, field[u].index(letter)
    return state["covered"].get(letter)


def make_move(x, y, field, state):
    actions = state["actions"]
    urgent = state["enemy_has_gift"] or find(field, state, "p")
    if "load" in actions and (state["ammo"] == 0 or not urgent):
        return "load"
    target, row = find(field, state, "e")
    if target != x:
        return "jump " + str(target)
    if "shoot" in actions:
        return "shoot"
    if "load" in actions:
        return "load"
    return "stay"
