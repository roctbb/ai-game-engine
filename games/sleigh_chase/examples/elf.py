CAUTION = 2
LEAD = 1
trail = []


def find(field, state, letter):
    for u in range(len(field)):
        if letter in field[u]:
            return u, field[u].index(letter)
    return state["covered"].get(letter)


def protected(field, x, y, snowman):
    for column in field[max(0, x - 1) : x + 2]:
        if "W" in column[y - 1 : y + 2]:
            return True
    sx, sy = snowman
    return sy < 15 and abs(sx - x) + abs(sy - y) == 1


def make_move(x, y, field, state):
    bank = state["bank"]
    short_on_right = bank[6] < bank[14]
    if y < bank[x]:
        return "down"
    gift = find(field, state, "P")
    dropped = gift and gift[1] >= bank[gift[0]]
    if state["has_gift"]:
        ty = 15
        best = 100
        tx = x
        columns = range(len(field))
        for column in reversed(columns) if short_on_right else columns:
            if field[column][ty] == "B":
                continue
            distance = abs(x - column)
            if field[column][ty] == "S":
                distance += 30
            if field[column][ty - 1] == "W":
                distance += 8
            if distance < best:
                best, tx = distance, column
    elif dropped:
        tx, ty = gift
    elif gift:
        tx = gift[0]
        ty = bank[tx]
        if (x, y) == (tx, ty):
            return "up"
    else:
        tx = state["next_x"] if LEAD else find(field, state, "@")[0]
        ty = bank[tx]

    trail.append((x, y))
    if len(trail) > 10:
        trail.pop(0)
    best = -10000
    answer = "stay"
    moves = state["moves"].copy()
    moves["stay"] = (x, y)
    gun_x, gun_y = find(field, state, "g")
    snowman = find(field, state, "S")
    for command, (u, v) in moves.items():
        if (u, v) == snowman:
            continue
        distance = abs(tx - u) + abs(ty - v)
        score = -3 * distance - 6 * trail.count((u, v))
        if state["has_gift"]:
            score += 5 * v
        if not distance and (state["has_gift"] or dropped):
            score += 40
        aimed = gift[0] if dropped else x
        if state["enemy_ready"] and v != 15:
            path = field[u][bank[u] : v]
            if state["has_gift"] and protected(field, u, v, snowman):
                score += 4
            elif "W" not in path and "T" not in path:
                if abs(gun_x - u) <= 1 and u == aimed:
                    score -= (
                        65 if dropped or find(field, state, "p") else 12 + 4 * CAUTION
                    )
        # При равных путях с двух берегов выбираем зеркальные ходы.
        prefer_right = short_on_right and command == "right" and answer == "left"
        if score > best or (score == best and prefer_right):
            best, answer = score, command
    return answer
