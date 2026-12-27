"""Short exercises on fixed maps. Movement, impacts and scoring belong to Match."""

from collections import deque

from engine import CENTER, DIRECTIONS, ROLES, Match, offset
from turn_checks import describe_turn, outcome

SCENARIOS = {
    "deer": (
        ("Обход стены", "Подберите подарок в (11, 4). Между вами и подарком стена из деревьев.", 12),
        ("Тупик", "Доберитесь до подарка в (7, 9). Олень начинает внутри тупика.", 15),
        ("Туда и обратно", "Подберите подарок в (9, 2) и доставьте его на свою базу.", 20),
        ("Прямая дорога", "Подберите подарок в (9, 3). До него четыре шага.", 6),
        ("Гонка за подарком", "Опередите оленя соперника. Он идёт к подарку в (9, 3) из (14, 3).", 9),
    ),
    "elf": (
        ("Расчистить проход", "Снимите все три слоя сугроба в (8, 5) и пройдите через ворота к подарку в (8, 6).", 8),
        ("Копать или обходить", "Подберите подарок в (8, 7). Можно раскопать сугроб или обойти стену.", 15),
        ("Полный рюкзак", "Соберите все три подарка и сдайте их на базе за один раз.", 25),
        ("Первый маршрут", "Подберите оба подарка на строке 3.", 8),
        ("Изменение карты", "Доберитесь до подарка в (8, 3). На втором ходу соперник попробует загородить ворота.", 15),
    ),
    "grinch": (
        ("Закрыть ворота", "Соберите снег и поставьте сугроб в воротах (8, 5).", 10),
        ("Перехват курьера", "Попадите в оленя с подарком. Он ходит по строке 5 между столбцами 6 и 12.", 12),
        ("Защищённая цель", "Попадите в оленя в (10, 3). Первые три хода его защищает щит.", 10),
        ("Дойти до ворот", "Встаньте в проход в (8, 4) между деревьями.", 6),
        ("Оборона базы", "Не дайте оленю забрать подарок с вашей базы. Он идёт влево по строке 1.", 10),
    ),
}


class Exercise(Match):
    def spawn(self, n):
        # A new random parcel could make a pathfinding exercise trivial.
        pass


def shortest(game, start, goal):
    """Only for static one-parcel maps. The deer cannot cut a blocked corner."""
    occupied = {p["pos"] for p in game.players} - {start}

    def free(q):
        return game.clear(q) and q not in occupied

    queue = deque([(start, 0)])
    seen = {start}
    while queue:
        pos, steps = queue.popleft()
        if pos == goal:
            return steps
        for dx, dy in DIRECTIONS.values():
            q = offset(pos, (dx, dy))
            if q in seen or not free(q):
                continue
            if dx and dy and not (free(offset(pos, (dx, 0))) and free(offset(pos, (0, dy)))):
                continue
            queue.append((q, steps + 1))
            seen.add(q)
    raise ValueError("Нет пути до подарка")


def setup(role, case):
    idle = dict.fromkeys(("p1", "p2", "p3"), "def make_move(*args): return 'stay'")
    game = Exercise([dict(team_id=t, codes_by_slot=idle) for t in ("A", "B")], "lesson")
    index = list(ROLES).index(role)
    hero = game.players[index]
    for player, pos in zip(game.players[:3], [(1, 1), (1, 3), (3, 3)]):
        player["pos"] = pos
    game.gifts.clear()
    game.trees = set()
    title, prompt, limit = SCENARIOS[role][case]
    meta = dict(title=title, prompt=prompt, limit=limit)
    if case == 3:
        hero["pos"] = (5, 3)
        if role == "grinch":
            hero["pos"] = (5, 4)
            game.trees = {(8, y) for y in range(1, 8) if y != 4}
        else:
            game.gifts = {(9, 3)} if role == "deer" else {(7, 3), (10, 3)}
    elif case == 4:
        if role == "deer":
            hero["pos"] = (5, 4)
            game.gifts.add((9, 3))
            game.players[3]["pos"] = (14, 3)
        elif role == "elf":
            hero["pos"] = (8, 9)
            game.gifts.add((8, 3))
            game.trees = {(x, 5) for x in range(5, 12) if x not in (7, 8)}
            game.players[5].update(pos=(7, 5), snow=3)
        else:
            hero.update(pos=(5, 3), snow=1)
            game.teams["A"]["loose"] = 1
            game.players[3]["pos"] = (9, 1)
    elif role == "deer":
        if case == 0:
            hero["pos"] = (5, 4)
            game.trees = {(8, y) for y in range(2, 8)}
            game.gifts.add((11, 4))
        elif case == 1:
            hero["pos"] = (7, 6)
            game.trees = {(x, y) for x in range(5, 10) for y in (4, 8)}
            game.trees.update((5, y) for y in range(5, 8))
            game.gifts.add((7, 9))
        else:
            hero["pos"] = (3, 2)
            game.gifts.add((9, 2))
    elif role == "elf" and case == 2:
        hero["pos"] = (4, 2)
        game.gifts = {(6, 2), (7, 2), (8, 2)}
    elif role == "elf" or case == 0:
        hero["pos"] = (8, 4 if role == "elf" else 2)
        game.trees = {(x, 5) for x in range(5, 12) if x != 8}
        if role == "elf":
            game.drifts[8, 5] = 3
            game.thaw_at[8, 5] = 30
            game.gifts.add((8, 6 + case))
    elif case == 1:
        hero.update(pos=(9, 2), snow=2)
        game.players[3].update(pos=(6, 5), gifts=1)
    else:
        hero.update(pos=(6, 3), snow=1)
        game.players[3].update(pos=(10, 3), immune=4)
    game.walls = game.trees | {CENTER} | {t["home"] for t in game.teams.values()}
    if role == "deer" and case < 2:
        meta["shortest"] = shortest(game, hero["pos"], next(iter(game.gifts)))
    return game, index, meta


def setup_custom(role, layout):
    game, index, _ = setup(role, 3)
    for player, pos in zip(game.players, layout["players"], strict=True):
        player["pos"] = tuple(pos)
    hero = game.players[index]
    hero.update(gifts=layout["gifts"], snow=layout["ammo"])
    game.gifts = set(map(tuple, layout["giftsAt"]))
    game.trees = set(map(tuple, layout["trees"]))
    game.drifts = {tuple(p): 3 for p in layout["blocks"]}
    game.thaw_at = {p: 30 for p in game.drifts}
    game.walls = game.trees | {CENTER} | {t["home"] for t in game.teams.values()}
    return game, index, dict(title="Своя карта", prompt="Свободная проверка. Остальные герои ждут.", limit=layout["limit"])


def observe(game, index, meta):
    player = game.players[index]
    frame = describe_turn(game, player, meta["title"], meta["prompt"])
    return frame


def advance(game, index, case, commands, frame):
    hero = game.players[index]
    role = hero["role"]
    if role == "grinch" and case == 1:
        commands[3] = "right" if game.tick < 6 else "left"
    if case == 4:
        if role == "elf" and game.tick == 1:
            commands[5] = "build_right"
        elif role != "elf":
            commands[3] = "left"
    game.step(commands)
    target, note, available = outcome(game, hero, commands[index], frame["start"], frame["state"]["actions"])
    if case == -1:
        won = False
    elif case == 3:
        won = hero["pos"] == (8, 4) if role == "grinch" else not game.gifts
    elif case == 4 and role == "grinch":
        won = bool(game.teams["A"]["loose"]) and (bool(game.hit_counts) or game.tick == SCENARIOS[role][case][2])
        if not game.teams["A"]["loose"]:
            frame["stop"] = "Олень забрал подарок с базы."
    elif case == 4:
        won = bool(hero["gifts"])
        if game.players[3]["gifts"]:
            frame["stop"] = "Соперник забрал подарок первым."
        if role == "elf" and game.tick == 2 and (8, 5) in game.drifts:
            note += " Гринч перекрыл проход в (8, 5)."
    elif role == "grinch":
        won = (8, 5) in game.drifts if case == 0 else bool(game.hit_counts)
        if case == 2 and not won and game.tick <= 3:
            remaining = 3 - game.tick
            note += f" Щит действует ещё ходов — {remaining}." if remaining else " На следующем ходу щит исчезнет."
    elif case == 2:
        count = 3 if role == "elf" else 1
        won = any(e["kind"] == "deliver" and e["count"] == count for e in game.effects)
        if not won and game.teams["A"]["loose"]:
            frame["stop"] = "Часть подарков уже сдана. Для цели нужны три за одну доставку."
    else:
        won = bool(hero["gifts"])
    frame.update(target=target, note=note, available=available, after=game.map_view("A")[0], won=won)
