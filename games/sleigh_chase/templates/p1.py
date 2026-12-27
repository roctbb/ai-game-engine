recent = []


def find(field, state, letter):
    for u in range(len(field)):
        if letter in field[u]:
            return u, field[u].index(letter)
    return state["covered"].get(letter)


def make_move(x, y, field, state):
    gift = find(field, state, "P")
    bank = state["bank"]
    if state["has_gift"]:
        tx, ty = x, 15
        nearest = 100
        for column in range(21):
            if field[column][15] == "." and abs(column - x) < nearest:
                tx = column
                nearest = abs(column - x)
    elif gift:
        tx, ty = gift
        if ty < bank[tx]:
            ty = bank[tx]
            if (x, y) == (tx, ty):
                return "up"
    else:
        tx, ty = find(field, state, "@")
        ty = bank[tx]

    recent.append((x, y))
    best = 100
    answer = "stay"
    snowman = find(field, state, "S")
    for move in state["moves"]:
        u, v = state["moves"][move]
        distance = abs(tx - u) + abs(ty - v)
        if (u, v) in recent[-5:] or (u, v) == snowman:
            distance += 4
        if distance < best:
            best = distance
            answer = move
    return answer
