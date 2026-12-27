"""Short sleigh exercises with fixed weather and real match turns."""

from engine import BANKS, CHANNEL, ROLES, Match, action_locked, can_intercept
from turn_checks import outcome

SCENARIOS = {
    "elf": (
        ("Первая доставка", "Заберите подарок со льда в (2, 9) и донесите его до своей базы.", 20),
        ("Обход деревьев", "У эльфа уже есть подарок. Пройдите через рощу и доставьте его на базу.", 15),
        ("Занятые ячейки", "Доставьте подарок в свободную ячейку. На базе уже стоят четыре коробки.", 12),
        ("Под обстрелом", "Доставьте подарок. На первом и втором ходу соперник стреляет по столбцу 10.", 10),
        ("Переменчивый ветер", "Доставьте подарок за пять ходов. Первые два хода ветер дует вверх, затем вниз. Столбцы 9–11 заняты.", 5),
    ),
    "gunner": (
        ("Первый выстрел", "Слепите снежок и попадите в эльфа в (10, 5).", 8),
        ("Смена позиции", "Попадите в эльфа в (14, 5). У вас есть один снежок.", 10),
        ("Разрушить укрытие", "Разбейте блок в (10, 6). У него две единицы прочности, у вас один снежок.", 15),
        ("На опережение", "Попадите в эльфа. Он движется вправо по строке 5 перед каждым броском.", 8),
        ("Двойной удар", "Сбейте подарок у эльфа в (11, 5), затем уничтожьте выпавшую коробку.", 10),
    ),
    "snowman": (
        ("Строительство", "Постройте блок на базе и продвиньте его до строки 11 или дальше к реке.", 8),
        ("Нехватка снега", "Запас пуст. Соберите снег и продвиньте блок из (9, 14) до строки 12.", 12),
        ("Сопровождение", "Три хода подряд идите рядом с эльфом по горизонтали или вертикали. Он идёт вниз, затем вправо по строке 14.", 15),
        ("Спасти эльфа", "Примите удар за эльфа в (10, 12). Соперник выстрелит на третьем ходу.", 3),
        ("Сохранить укрытие", "Сохраните исходный блок в (10, 12). На втором и четвёртом ходу соперник выстрелит по нему.", 4),
    ),
}


def setup(role, case):
    game = Match([dict(team_id=t) for t in ("A", "B")], 2000)
    # Keep weather and obstacles constant, including after the first 12 turns.
    game.forecast = [game.forecast[0].copy() for _ in game.forecast]
    game.trees = []
    title, prompt, limit = SCENARIOS[role][case]
    elf, gunner, builder, enemy = game.players[:4]
    team = game.teams[0]
    if role == "elf":
        if case == 0:
            elf["pos"] = (5, 13)
        else:
            game.carrier = 0
            team["pickups"] = 1
            if case == 3:
                elf["pos"] = (10, 10)
                game.players[4]["ammo"] = 2
            elif case == 4:
                elf["pos"] = (10, 11)
                game.carry_age = 10
                team.update(delivered=[9, 10, 11], pickups=4, gifts=3)
                for i in range(limit):
                    game.forecast[i].update(kind="wind", gust=True, wind="up" if i < 2 else "down")
            elif case == 1:
                elf["pos"] = (10, 10)
                game.trees = [(x, 12) for x in range(8, 13)] + [(7, 13), (13, 13)]
            else:
                elf["pos"] = (10, 13)
                team.update(delivered=[9, 10, 11, 12], pickups=5, gifts=4)
    elif role == "gunner":
        enemy["pos"] = (14 if case == 1 else 10, 5)
        game.carrier = 1
        game.teams[1]["pickups"] = 1
        gunner["ammo"] = int(case != 0)
        if case == 4:
            gunner["ammo"] = 2
            enemy["pos"] = (11, 5)
        if case == 2:
            game.teams[1]["walls"] = [dict(id=1, x=10, y=6, hp=2)]
    else:
        builder["pos"] = (9, 15)
        game.base_blocks = []
        if case == 1:
            team.update(snow=0, walls=[dict(id=1, x=9, y=14, hp=2)])
            game.original_block = team["walls"][0]
        if case == 2:
            game.carrier = 0
            team["pickups"] = 1
            elf["pos"] = (10, 10)
            builder["pos"] = (9, 10)
            game.escort_steps = 0
        if case == 3:
            game.carrier = 0
            team["pickups"] = 1
            elf["pos"] = (10, 12)
            builder["pos"] = (13, 12)
            game.players[4]["ammo"] = 1
        if case == 4:
            game.players[4]["ammo"] = 2
            game.original_block = dict(id=1, x=10, y=12, hp=2)
            team["walls"] = [game.original_block]
    return game, ROLES.index(role), dict(title=title, prompt=prompt, limit=limit)


def setup_custom(role, layout):
    game = Match([dict(team_id=t) for t in ("A", "B")], 2000)
    game.forecast = [game.forecast[0].copy() for _ in game.forecast]
    for player, pos in zip(game.players, layout["players"], strict=True):
        player["pos"] = tuple(pos)
    game.players[1]["ammo"] = layout["ammo"]
    game.trees = list(map(tuple, layout["trees"]))
    game.teams[0]["snow"] = layout["snow"]
    for x, y in layout["blocks"]:
        walls = game.teams[int(y <= BANKS[1][x])]["walls"]
        walls.append(dict(id=len(walls)+1, x=x, y=y, hp=2))
    if layout["gifts"]:
        game.carrier = layout["gifts"] - 1
        game.teams[game.carrier]["pickups"] = 1
    else:
        pos = tuple(layout["giftsAt"][0])
        if pos in CHANNEL:
            game.ice = pos
        else:
            game.drop = pos
    return game, ROLES.index(role), dict(title="Своя карта", prompt="Свободная проверка в штиль. Остальные герои ждут.", limit=layout["limit"])


def observe(game, index, meta):
    player = game.players[index]
    field, state = game.turn_data(player)
    return dict(title=meta["title"], prompt=meta["prompt"], before=field, state=state,
                start=player["pos"], automatic=bool(action_locked(player)))


def advance(game, index, case, commands, frame):
    player = game.players[index]
    role = player["role"]
    command = commands[index]
    team = game.teams[0]
    walls = [w.copy() for w in team["walls"]]
    available = command in frame["state"]["actions"] or command in game.build_options(0) and role == "snowman"
    escort = role == "snowman" and case == 2
    previous = game.players[0]["pos"]
    if escort:
        commands[0] = "down" if previous[1] < 14 else "right"
    if role == "gunner" and case == 3:
        commands[3] = "right"
    if (role == "elf" and case == 3 and game.tick < 2) or (
        role == "snowman" and ((case == 3 and game.tick == 2) or (case == 4 and game.tick in (1, 3)))
    ):
        commands[4] = "shoot"
    jumping = player["remaining"]
    game.step(commands)
    target, note = outcome(game, player, command, frame["start"], walls, available)
    if frame["automatic"]:
        target = player["pos"]
        if jumping:
            note = "Прыжок завершён. Гринч приземлился."
        elif player["packing"]:
            note = f"Лепка продолжается. Готово {player['packing']} из {game.packing_cost}."
        else:
            note = f"Снежок готов. В запасе {player['ammo']}."
    if case == -1:
        won = False
    elif role == "elf":
        won = any(e["kind"] == "deliver" for e in game.effects)
        if case == 3 and game.players[0]["stun"]:
            frame["stop"] = "Эльф попал под обстрел и потерял подарок."
            note = frame["stop"]
        elif case == 3 and game.tick <= 2:
            note = "Выстрел прошёл мимо."
        if any(e["kind"] == "expire" for e in game.effects):
            frame["stop"] = "Время доставки вышло. Подарок растаял."
    elif role == "gunner":
        won = any(e.get("impact") == "hit" and e["role"] == "elf" for e in game.effects)
        if case == 2:
            won = not game.teams[1]["walls"]
        if case == 4:
            won = bool(team["broken"])
            if game.drop:
                note += " Подарок лежит в (11, 5)."
        if any(e.get("impact") == "wall" for e in game.effects):
            note = "Блок разрушен." if won else "Попадание в блок. Осталась одна единица прочности."
    elif case == 3:
        won = any(e.get("protected") and e.get("role") == "snowman" for e in game.effects)
        if game.tick == 3:
            note = "Снеговик перехватил снежок. Подарок у эльфа." if won else "Снеговик не перехватил удар."
    elif case == 4:
        standing = any(w is game.original_block and (w["x"], w["y"]) == (10, 12) for w in team["walls"])
        won = standing and game.tick == 4 and game.original_block["hp"] > 0
        if not standing:
            frame["stop"] = "Исходный блок исчез из (10, 12)."
        note = f"Прочность блока после хода — {game.original_block['hp']} из 2." if standing else frame["stop"]
    elif escort:
        pos = game.players[0]["pos"]
        covered = pos != previous and can_intercept(player, pos)
        game.escort_steps = game.escort_steps + 1 if covered else 0
        frame["progress"] = covered
        note = f"Эльф в {pos}. Шагов под прикрытием подряд — {game.escort_steps} из 3."
        won = game.escort_steps >= 3
    else:
        if case == 0 and command.startswith("build") and len(team["walls"]) > len(walls):
            if frame["start"][1] == 15:
                game.base_blocks.append(next(w for w in team["walls"] if w not in walls))
        blocks = game.base_blocks if case == 0 else [game.original_block]
        active = [w for w in team["walls"] if any(w is block for block in blocks)]
        won = any(w["y"] <= (11 if case == 0 else 12) for w in active)
        if case == 1 and not active:
            frame["stop"] = "Вы убрали исходный блок. По условию нужно продвинуть его к реке."
    frame.update(target=target, note=note, available=available, after=game.board(player), won=won)
