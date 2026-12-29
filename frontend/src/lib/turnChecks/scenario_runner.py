"""Run one frame at a time so the browser can interrupt a hung draft on any turn."""

import scenarios


def play_scenario(source, role, case, layout=None):
    # A game with a different bot API can supply the frame protocol directly.
    # Neither the engine server nor the tutor ever imports these browser modules.
    if hasattr(scenarios, "play_scenario"):
        yield from scenarios.play_scenario(source, role, case, layout)
        return
    from engine import Bot

    game, index, meta = (
        scenarios.setup_custom(role, layout) if layout else scenarios.setup(role, case)
    )
    hero = game.players[index]
    for step in range(1, meta["limit"] + 1):
        frame = scenarios.observe(game, index, meta)
        frame["scenario"] = dict(index=case, step=step, **meta)
        # Expose an independent input snapshot before executing user code, including imports.
        yield "running", frame
        first_event = len(game.events)
        if step == 1:
            bot = game.bots[index] = Bot(source, hero, game.events)
            if not bot.disabled and not callable(bot.move):
                frame["error"] = dict(kind="runtime", message="Не найдена функция хода из инструкции.")
                yield "result", frame
                return
        commands = game.actions()
        frame["logs"] = [e["message"] for e in game.events[first_event:] if e["type"] == "bot_print"]
        if bot.failure or bot.disabled:
            frame["error"] = bot.failure or dict(kind="runtime", message="Превышено время на ход.")
            yield "result", frame
            return
        team = hero["team_id"]
        score = game.scores()[team]
        scenarios.advance(game, index, case, commands, frame)
        updated = scenarios.observe(game, index, meta)
        frame["post"] = updated.get("input", updated["state"])
        frame.update(command=commands[index], end=hero["pos"], points=game.scores()[team] - score)
        yield "result", frame
        if frame["won"] or frame.get("stop"):
            return
