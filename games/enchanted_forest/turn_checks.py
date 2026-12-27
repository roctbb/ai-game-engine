"""One real forest turn with a fresh draft and five stationary heroes."""

from engine import CARDINAL, DIRECTIONS, PERIOD_TURNS, ROLES, Bot, Match, inside, offset

CASE_COUNT = 5


def setup(game, player, case):
    role = player["role"]
    if case not in range(CASE_COUNT):
        raise ValueError("Неизвестная ситуация")
    game.gifts.clear()
    player["pos"] = (6, 2)
    if role != "grinch" and case == 0:
        game.gifts.add((7, 2))
        return "Первый подарок", "Подарок в (7, 2). Проверьте, как герой его подберёт."
    if (role, case) in {("deer", 1), ("elf", 4)}:
        player.update(pos=(4, 1), gifts=1)
        game.teams["A"]["loose"] = 3
        return "Четвёртый подарок", "У героя один подарок, на базе три. Клетка вашей базы в (3, 1)."
    if role == "deer":
        if case == 2:
            player["pos"] = (7, 3)
            game.gifts.add((8, 4))
            return "Диагональ", "Подарок в (8, 4). Обе клетки по сторонам диагонали свободны."
        if case == 3:
            player["pos"] = (8, 5)
            game.gifts.add((9, 6))
            return "Угол леса", "Подарок в (9, 6). В (9, 5) дерево. Можно ли срезать угол?"
        player["pos"] = (28, 31)
        game.teams["B"]["loose"] = 1
        return "Чужая база", "В запасе соперника один подарок. Ближайшая клетка чужой базы в (29, 31)."
    if role == "elf" and case == 1:
        player["pos"] = (8, 4)
        game.place_drift((8, 5), "B", layers=1, turns=10)
        return "Последний слой", "Сугроб в воротах (8, 5) растает только через 10 ходов. Остался один слой."
    if (role, case) in {("elf", 2), ("grinch", 0)}:
        game.tick = PERIOD_TURNS
        return "Снегопад", "У героя нет снежков. Сколько он сможет слепить за этот ход?"
    if role == "elf":
        player.update(pos=(32, 2), snow=1)
        game.players[3].update(pos=(27, 2), gifts=1)
        return "У края карты", "Эльф у правого края. У него один снежок. Олень соперника с подарком в (27, 2), ровно в пяти клетках."
    if case == 1:
        player.update(pos=(8, 4), snow=3)
        return "Ворота", "У Гринча три снежка. Проверьте, сможет ли он поставить сугроб в воротах (8, 5)."
    if case == 4:
        player.update(pos=(4, 1), snow=3)
        return "Граница базы", "У Гринча три снежка. Слева в (3, 1) ваша база, справа свободный снег."
    player["snow"] = 1
    if case == 2:
        game.players[3].update(pos=(8, 4), gifts=1)
        return "Бросок по диагонали", "У Гринча один снежок. Олень соперника с подарком в (8, 4)."
    game.players[3].update(pos=(7, 2), immune=2)
    return "Щит", "В (7, 2) стоит олень соперника. На этом ходу его ещё защищает щит."


def role_commands(role):
    moves = ["stay", *CARDINAL]
    if role == "deer":
        return ["stay", *DIRECTIONS]
    directions = DIRECTIONS if role == "grinch" else CARDINAL
    verb = "build" if role == "grinch" else "dig"
    return moves + ["collect"] + ["shoot_" + d for d in directions] + [verb + "_" + d for d in CARDINAL]


def prepare_turn(role, case):
    index = list(ROLES).index(role)
    idle = dict.fromkeys(("p1", "p2", "p3"), "def make_move(*args): return 'stay'")
    game = Match([dict(team_id=t, codes_by_slot=idle) for t in ("A", "B")], "check")
    player = game.players[index]
    title, prompt = setup(game, player, case)
    return game, index, describe_turn(game, player, title, prompt)


def describe_turn(game, player, title, prompt):
    role = player["role"]
    field, players = game.map_view("A")
    # Tuple keys in the full bot state cannot be serialized. Send only a brief
    # description for the review. Match.actions supplies the unmodified bot input.
    me = players[player["pos"]]
    state = dict(role=role, tick=game.tick, event=game.turn_info()["event"],
                 snow=me["snow"], gifts=me["gifts"], reach=me["reach"],
                 actions=role_commands(role))
    frame = dict(title=title, prompt=prompt, start=player["pos"], before=field, state=state)
    frame["input"] = {
        **game.turn_info(),
        "players": {str(q): value for q, value in players.items()},
        "bases": {str(q): value for q, value in game.bases_for("A").items()},
        "drift_turns": {str(q): end - game.tick for q, end in game.thaw_at.items()},
    }
    return frame


def outcome(game, player, command, start, actions):
    end = player["pos"]
    if command not in actions:
        return start, "У этого героя нет такой команды. Посмотрите список команд роли.", False
    if command == "stay":
        return start, "Герой ждёт.", True
    for effect in game.effects:
        kind = effect["kind"]
        if kind in {"pickup", "steal", "collect", "deliver"} and effect.get("start" if kind == "deliver" else "pos") != end:
            continue
        if kind == "build" and not command.startswith("build_"):
            continue
        if kind == "pickup":
            return end, f"Подарок подобран. У героя теперь {player['gifts']} из {player['capacity']}.", True
        if kind == "deliver":
            if any(e["kind"] == "light" for e in game.effects):
                return end, "Зажглась гирлянда. Четыре подарка на базе превратились в 100 очков.", True
            return end, f"Доставка на базу. Передано подарков — {effect['count']}.", True
        if kind == "steal":
            return end, "Герой забрал подарок с чужой базы. Теперь его можно отнести домой.", True
        if kind == "collect":
            return end, f"Запас снежков пополнен. Теперь в запасе {player['snow']}.", True
        if kind == "build":
            return effect["pos"], "Гринч построил сугроб. На вашей карте здесь точка, на карте соперника — цифра 3.", True
        if kind == "break":
            return effect["pos"], "Эльф снял последний слой. Проход открыт.", True
        if kind == "dig":
            return effect["pos"], f"Снят один слой. Осталось слоёв — {game.drifts[effect['pos']]}.", True
        if kind == "flight":
            note = {
                "miss": "Снежок пролетел мимо цели.",
                "hit": "Попадание. Соперник заморожен и возвращается к домику.",
                "wall": "Путь снежку преградило препятствие.",
                "shield": "Щит защитил соперника. Снежок потрачен.",
            }[effect["impact"]]
            target = effect["pos"]
            # A diagonal collision is drawn halfway between cells in a replay.
            # On the grid, mark the last cell reached before the corner or edge.
            if not inside(target) or any(v % 1 for v in target):
                dx, dy = DIRECTIONS[command.removeprefix("shoot_")]
                step = 0.5 if target[0] % 1 else 1
                target = int(target[0] - step * dx), int(target[1] - step * dy)
            return target, note, True
    if start != end:
        return end, "Герой сделал шаг.", True
    if command in DIRECTIONS:
        target = offset(start, DIRECTIONS[command])
        if command not in CARDINAL and game.walkable(target, player["team_id"]):
            return target, "Для диагонали нужны свободные клетки с обеих сторон угла.", False
        return start, "Путь закрыт. Герой остался на месте.", False
    if command.startswith("shoot_"):
        return start, "В запасе нет снежков.", False
    if command.startswith("dig_"):
        return start, "В этой стороне нет соседнего сугроба.", False
    if command.startswith("build_"):
        if player["snow"] < 3:
            return start, "Для сугроба нужны три снежка.", False
        return start, "Здесь строить нельзя. Выберите свободную клетку вне баз и центральной поляны.", False
    return start, "Запас снежков полон.", False


def check_turn(source, role, case, prepared=None):
    game, index, result = prepared or prepare_turn(role, case)
    player = game.players[index]
    bot = game.bots[index] = Bot(source, player, game.events)
    if not bot.disabled and not callable(bot.move):
        result["error"] = dict(kind="runtime", message="Не найдена функция make_move(x, y, field, state).")
        return result
    commands = game.actions()
    result["logs"] = [e["message"] for e in game.events if e["type"] == "bot_print"]
    if bot.failure or bot.disabled:
        result["error"] = bot.failure or dict(kind="runtime", message="Превышено время на ход.")
        return result
    score = game.scores()["A"]
    game.step(commands)
    command = commands[index]
    target, note, available = outcome(game, player, command, result["start"], result["state"]["actions"])
    result["post"] = describe_turn(game, player, "", "")["input"]
    result.update(command=command, end=player["pos"], target=target, note=note,
                  points=game.scores()["A"] - score, after=game.map_view("A")[0], available=available)
    return result
