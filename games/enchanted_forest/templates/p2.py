def make_move(x, y, field, state):
    # Наш домик всегда в (2, 2). Вправо на карте бота — это x + 1.
    if x + 1 < len(field) and field[x + 1][y] in ".*b":
        return "right"
    return "stay"
