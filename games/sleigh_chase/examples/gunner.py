CANNON_FIRST = True
BREAK_WALLS = False


def find(field, state, letter):
    for u in range(len(field)):
        if letter in field[u]:
            return u, field[u].index(letter)
    return state["covered"].get(letter)


def protected(field, x, y):
    for column in field[max(0, x - 1) : x + 2]:
        if "w" in column[max(0, y - 1) : y + 2]:
            return True
    return False


def make_move(x, y, field, state):
    actions = state["actions"]
    gift = find(field, state, "p")
    urgent = state["enemy_has_gift"] or gift
    if "load" in actions and (state["ammo"] == 0 or not urgent):
        return "load"
    ex, ey = find(field, state, "e")
    if not urgent:
        # Заранее прицелиться в столбец подарка на льду и сохранить оба снежка.
        ice = find(field, state, "P")
        if ice and ice[1] <= 9 and abs(ex - ice[0]) + abs(ey - ice[1]) <= 6:
            return "jump " + str(ice[0]) if abs(x - ice[0]) > 1 else "stay"

    sx, sy = find(field, state, "s")
    escort = (
        state["enemy_has_gift"]
        and "s" not in state["frozen"]
        and sy > 1
        and abs(ex - sx) + abs(ey - sy) == 1
    )
    shield = state["enemy_has_gift"] and protected(field, ex, ey)
    # Пока эльфа прикрывают оба, можно долепить второй снежок. За пределами
    # зоны блока первый бросок собьёт защитника, следующий уже угрожает эльфу.
    if escort and shield and ey > 5 and state["ammo"] == 1 and "load" in actions:
        return "load"
    targets = []
    if gift:
        targets.append(gift)
    if CANNON_FIRST and not state["enemy_has_gift"] and "g" not in state["frozen"]:
        targets.append(find(field, state, "g"))
    spare_shot = state["ammo"] >= 2 or state["weather"] == "thaw"
    order = "sge" if shield and not (BREAK_WALLS or spare_shot) else "esg"
    for symbol in order:
        u, v = find(field, state, symbol)
        if symbol not in state["frozen"] and v != 1:
            targets.append((u, v))
    clear = [(u, v) for u, v in targets if "T" not in field[u][v:9]]
    if not BREAK_WALLS:
        clear = [(u, v) for u, v in clear if "w" not in field[u][v:9]] or clear
    if not clear:
        return "load" if "load" in actions else "stay"
    column = clear[0][0]
    if abs(column - x) > 1:
        return "jump " + str(column)
    if "shoot" not in actions:
        return "load" if "load" in actions else "stay"
    return ["shoot_left", "shoot", "shoot_right"][column - x + 1]
