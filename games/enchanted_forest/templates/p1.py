def make_move(x, y, field, state):
    # Если справа свободно, шагнём туда.
    if x + 1 < len(field) and field[x + 1][y] in ".*b":
        return "right"
    return "stay"
