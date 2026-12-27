"""One independent call of the draft per situation, using the match engine."""

from engine import BANKS, GIFT_TURN_LIMIT, ROLES, Bot, Match, can_intercept

CASE_COUNT = 5


def setup(game, role, case):
    if case not in range(CASE_COUNT):
        raise ValueError("Неизвестная ситуация")
    elf, gun, builder, opponent = game.players[:4]
    team = game.teams[0]
    if role == "elf":
        if case == 0:
            elf["pos"] = (2, BANKS[0][2])
            return (
                "Подарок на льду",
                "Эльф на берегу. Подарок прямо перед ним в (2, 9).",
            )
        if case == 3:
            elf["pos"] = (12, 14)
            game.drop = (12, 13)
            team["pickups"] = 1
            return "Снова за подарком", "Подарок выпал на снег в (12, 13). Проверьте, как эльф его подберёт."
        elf["pos"] = (13, 14)
        game.carrier = 0
        team["pickups"] = 1
        if case == 4:
            elf["pos"] = (12, 13)
            game.forecast[0] = next(w for w in game.forecast if w["gust"] and w["wind"] == "down")
            return "Порыв ветра", "Ветер дует к базе. Проверьте в state[\"moves\"], куда эльф с подарком попадёт за один ход."
        if case == 1:
            game.carry_age = GIFT_TURN_LIMIT - 1
            return "Доставка", "До таяния остался один ход. Ячейка базы в (13, 15) свободна."
        game.carry_age = GIFT_TURN_LIMIT - 2
        team.update(delivered=[13], gifts=1, pickups=2)
        return "Занятая база", "До таяния два хода. В (13, 15) уже есть коробка B."
    if role == "gunner":
        if case == 0:
            return "Нет снежков", "Запас пуст. Соперник пока не взял подарок."
        gun["ammo"] = 1
        opponent["pos"] = (10, 5)
        if case != 2:
            game.carrier = 1
            game.teams[1]["pickups"] = 1
            if case == 3:
                opponent["pos"] = (14, 5)
                return "Смена позиции", "Эльф с подарком в (14, 5). Из столбца 10 до него не добросить."
            if case == 4:
                game.teams[1]["walls"] = [dict(id=1, x=11, y=5, hp=2)]
                return "Под защитой", "Эльф с подарком в (10, 5). В соседней клетке (11, 5) стоит блок. Куда попадёт снежок?"
            return "На прицеле", "У Гринча один снежок. Эльф с подарком в (10, 5)."
        game.drop = (11, 5)
        return (
            "Подарок на снегу",
            "Один снежок. Эльф в (10, 5), выпавший подарок в (11, 5).",
        )
    builder["pos"] = (9, 15)
    if case == 0:
        return "Стройка", "Снеговик на базе. Перед ним есть место для блока."
    if case == 4:
        builder["pos"] = (12, 13)
        elf["pos"] = (10, 13)
        game.carrier = 0
        team["pickups"] = 1
        return "Прикрытие", "Эльф несёт подарок в (10, 13). Встаньте рядом по горизонтали или вертикали, чтобы принять удар."
    team["walls"] = [dict(id=1, x=9, y=14, hp=1 if case == 2 else 2)]
    if case == 3:
        team["snow"] = 0
        return "Нет снега", "Перед вами блок. В запасе нет снега. Проверьте, что сделает бот, когда толчок недоступен."
    if case == 1:
        return "Толчок", "Перед снеговиком целый блок. Клетка (9, 13) свободна."
    return "Ремонт", "У блока № 1 осталась одна единица прочности. В запасе 16 снега."


def outcome(game, player, command, start, walls, available):
    end = player["pos"]
    if any(e["kind"] == "expire" for e in game.effects):
        return end, "Подарок растаял. Сани выпустили новый. Попробуйте доставить его раньше."
    if command == "stay":
        return start, "Герой ждёт."
    if not available:
        return start, "Команда сейчас недоступна. Герой остался на месте."
    for effect in game.effects:
        kind = effect["kind"]
        if kind == "shot":
            if effect.get("side") != player["side"]:
                continue
            if "protected" in effect and effect["impact"] == "wall":
                return effect["end"], "Блок защитил эльфа. Он сохранил подарок, а блок потерял единицу прочности."
            text = {
                "miss": "Промах.",
                "gift": "Подарок уничтожен.",
                "hit": "Попадание в соперника.",
                "wall": "Попадание в блок.",
                "tree": "Снежок попал в дерево.",
            }
            return effect["end"], text[effect["impact"]]
        if kind == "pickup":
            return end, "Эльф забрал подарок со льда. На доставку есть 15 ходов."
        if kind == "recover":
            return end, "Эльф подобрал подарок со снега. Очки за повторный подбор не начисляются. На доставку снова есть 15 ходов."
        if kind == "deliver":
            return end, "Эльф доставил подарок на базу."
    if command == "load":
        return (
            start,
            f"Началась лепка снежка. Готово {player['packing']} из {game.packing_cost}.",
        )
    if command.startswith("jump "):
        return (
            player["jump"],
            start[1],
        ), "Начался прыжок. Приземление на следующем ходу."
    if command == "collect":
        return start, f"Собран снег. В запасе {game.teams[0]['snow']}."
    if player["role"] == "snowman" and game.carrier == 0:
        if can_intercept(player, game.players[0]["pos"]):
            return end, "Снеговик прикрывает эльфа и может принять удар."
    if command == "remove":
        removed = next(w for w in walls if w not in game.teams[0]["walls"])
        return (removed["x"], removed["y"]), "Блок убран."
    for w in game.teams[0]["walls"]:
        if w not in walls:
            action = (
                "построен"
                if command.startswith("build")
                else "починен"
                if command.startswith("repair")
                else "сдвинут"
            )
            return (w["x"], w["y"]), f"Блок {action}. Прочность {w['hp']} из 2."
    return (
        end,
        "Герой сделал шаг."
        if start != end
        else "Клетка занята. Герой остался на месте.",
    )


def prepare_turn(role, case):
    """Expose the input before running even the module-level code of the draft."""
    index = ROLES.index(role)
    game = Match([dict(team_id="A"), dict(team_id="B")], 2000)
    title, prompt = setup(game, role, case)
    player = game.players[index]
    field, state = game.turn_data(player)
    result = dict(
        title=title, prompt=prompt, start=player["pos"], before=field, state=state
    )
    return game, index, result


def check_turn(source, role, case, prepared=None):
    game, index, result = prepared or prepare_turn(role, case)
    player = game.players[index]
    start, state = result["start"], result["state"]
    bot = game.bots[index] = Bot(source, player, game.events)
    if not bot.disabled and not callable(bot.move):
        result["error"] = dict(
            kind="runtime", message="Не найдена функция make_move(x, y, field, state)."
        )
        return result
    commands = game.actions()
    result["logs"] = [e["message"] for e in game.events if e["type"] == "bot_print"]
    if bot.failure or bot.disabled:
        result["error"] = bot.failure or dict(
            kind="runtime", message="Превышено время на ход."
        )
        return result
    command = commands[index]
    available = command in state["actions"] or (
        command.startswith("wall_up ") and command in game.build_options(0)
    )
    walls = [w.copy() for w in game.teams[0]["walls"]]
    score = game.scores()["A"]
    game.step(commands)
    target, note = outcome(game, player, command, start, walls, available)
    result.update(
        command=command,
        end=player["pos"],
        target=target,
        note=note,
        points=game.scores()["A"] - score,
        after=game.board(player),
        post=game.turn_data(player)[1],
        available=available,
    )
    return result
