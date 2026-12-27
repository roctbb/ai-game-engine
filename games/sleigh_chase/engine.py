import ast
import builtins
import gc
import json
import os
import random
import signal
import threading
import time
from types import FunctionType


def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level or name not in ("math", "collections", "heapq", "itertools", "copy"):
        raise ImportError("Недоступный модуль " + name)
    return __import__(name, globals, locals, fromlist, level)


class BudgetExceeded(BaseException):
    pass


def interrupt(*args):
    raise BudgetExceeded("Превышено время на ход")


class Bot:
    def __init__(self, source, player, events):
        self.events = events
        self.player = player
        self.remaining = 0.28
        self.tick = self.logs = 0
        self.record_turn = False
        self.disabled = False
        self.failure = None
        self.timed = (
            hasattr(signal, "setitimer")
            and threading.current_thread() is threading.main_thread()
        )
        keys = (
            "abs all any bool dict enumerate float int len list max min range set str sum tuple zip sorted "
            "reversed round isinstance next iter map filter pow ord chr divmod frozenset slice "
            "Exception ValueError TypeError IndexError KeyError"
        ).split()
        functions = {key: getattr(builtins, key) for key in keys}
        functions.update(print=self.log, __import__=safe_import)
        env = {"__builtins__": functions}
        self.board_only = self.legacy = False
        self.old_ammo = False

        def load():
            tree = ast.parse(source, "<bot>")
            exec(compile(tree, "<bot>", "exec"), env)
            move = env.get("make_move")
            if isinstance(move, FunctionType):
                args = move.__code__
                self.board_only = args.co_argcount == 3
                if args.co_argcount >= 4:
                    self.legacy, self.old_ammo = legacy_reads(tree, args.co_varnames[3])

        self.call(load)
        self.move = env.get("make_move")

    def log(self, *args, sep=" ", **kwargs):
        if self.logs < 60:
            self.event("bot_print", sep.join(map(str, args)))
            self.logs += 1

    def event(self, kind, message):
        self.events.append(
            dict(
                type=kind,
                tick=self.tick,
                team_id=self.player["team_id"],
                slot_key=self.player["slot"],
                message=message[:480],
            )
        )

    def call(self, fn):
        if self.disabled:
            return "stay"
        # A collection scans the whole host process and can consume an entire
        # turn by itself. Defer it until the timed call returns to the engine.
        defer_gc = self.timed and gc.isenabled()
        start = time.process_time()
        if self.timed:
            old = signal.signal(signal.SIGPROF, interrupt)
            signal.setitimer(signal.ITIMER_PROF, max(0.001, min(0.04, self.remaining)))
        try:
            if defer_gc:
                gc.disable()
            return fn()
        except (Exception, BudgetExceeded) as error:
            self.disabled = True
            syntax = isinstance(error, SyntaxError) and error.filename == "<bot>"
            line = error.lineno if syntax else None
            tb = error.__traceback__
            while tb:
                if tb.tb_frame.f_code.co_filename == "<bot>":
                    line = tb.tb_lineno
                tb = tb.tb_next
            message = f"{type(error).__name__}: {error.msg if syntax else error}"[:420]
            self.failure = dict(kind="compile" if syntax else "runtime", line=line, message=message)
            self.event("bot_error", (f"Строка {line} · " if line else "") + message)
            return "stay"
        finally:
            if self.timed:
                signal.setitimer(signal.ITIMER_PROF, 0)
                signal.signal(signal.SIGPROF, old)
            self.remaining -= time.process_time() - start
            if defer_gc:
                gc.enable()
            if self.remaining <= 0 and not self.disabled:
                self.event("bot_timeout", "Исчерпан бюджет процессора персонажа")
                self.disabled = True

    def choose(self, tick, *args):
        self.tick = tick
        # Observe only the caller's own input, before user code can mutate the board.
        if self.record_turn and not self.disabled:
            x, y, field = args[:3]
            nearby = {
                name: field[nx][ny]
                for name, nx, ny in (("up", x, y - 1), ("down", x, y + 1),
                                     ("left", x - 1, y), ("right", x + 1, y))
                if 0 <= nx < len(field) and 0 <= ny < len(field[nx])
            }
            trace = dict(type="debug_snapshot", tick=tick, team_id=self.player["team_id"],
                         slot_key=self.player["slot"], x=x, y=y, neighbors=nearby)
            if len(args) == 4:
                trace.update({k: args[3][k] for k in ("actions", "wind", "has_gift", "gift_turns_left", "ammo", "snow")
                              if k in args[3]})
                if "actions" in trace:
                    trace["actions"] = trace["actions"].copy()
            self.events.append(trace)
        else:
            trace = None
        command = self.call(lambda: self.move(*args))
        if type(command) is not str or command not in COMMANDS[self.player["role"]]:
            if not getattr(self, "warned", False):
                value = repr(command[:60]) if type(command) is str else type(command).__name__
                message = f"Получено {value}. Верните одну строку с допустимым действием."
                self.failure = dict(kind="command", message=message)
                self.event("bot_error", message)
                self.warned = True
            return "stay"
        if trace is not None and not self.disabled:
            trace["returned"] = command
        return command


WIDTH, HEIGHT, LIMIT = 21, 17, 300
GIFT_TARGET = 7
GIFT_TURN_LIMIT = 15
MID_X, MID_Y = WIDTH // 2, HEIGHT // 2
BASE = HEIGHT - 2
HOMES = {
    "elf": (MID_X, BASE),
    "gunner": (MID_X, BASE + 1),
    "snowman": (MID_X - 3, BASE),
}
ROLES = ("elf", "gunner", "snowman")
FREEZE_TURNS = {"elf": 2, "gunner": 5, "snowman": 2}
AMMO_LIMIT = 2
PACK_STEPS = 4
COVER_RADIUS = 1
SYMBOLS = dict(elf="E", gunner="G", snowman="S")
MOVES = dict(
    up=(0, -1),
    down=(0, 1),
    left=(-1, 0),
    right=(1, 0),
)
JUMPS = {f"jump {x}" for x in range(WIDTH)}
SHOTS = {"shoot": 0, "shoot_left": -1, "shoot_right": 1}
BUILD = {"build": 0, "build_left": -1, "build_right": 1}
COMMANDS = {
    "elf": {"stay", *MOVES},
    "gunner": {"stay", "load", *SHOTS, *JUMPS},
    "snowman": {
        "stay",
        "collect",
        "push",
        "remove",
        *MOVES,
        *BUILD,
        *(f"{action} {i}" for i in (1, 2) for action in ("wall_up", "repair")),
    },
}


def action_locked(p):
    # A hit freezes only the cannon. An ongoing load always finishes.
    return p["remaining"] or p.get("packing") or (p["stun"] and p["role"] != "gunner")


def legacy_reads(tree, parameter):
    """Recognize reads by the original published bots with the same four arguments.

    A test for a missing key, a string on the map or a comment must not switch
    protocols. Choose once at load time, never retry a student's move.
    """
    retired = {
        "us",
        "enemy",
        "ice",
        "drop",
        "free_base",
        "base_y",
        "sleigh",
        "sleigh_x",
    }
    old_ammo = False
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and node.args
        ):
            target, key, nested = node.func.value, node.args[0], False
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
            target, key = node.value, node.slice
            nested = isinstance(target, ast.Subscript)
            if nested:
                target, key = target.value, target.slice
        else:
            continue
        if (
            not isinstance(target, ast.Name)
            or target.id != parameter
            or not isinstance(key, ast.Constant)
        ):
            continue
        if key.value in retired or (nested and key.value == "weather"):
            return True, False
        if key.value in ("loaded", "reload"):
            old_ammo = True
    return False, old_ammo


def ready_to_fire(player, weather):
    return (
        player["ammo"] > 0
        and not player["stun"]
        and not action_locked(player)
        and weather != "blizzard"
    )


def replay_hold_ms(effects):
    """Include the close-ups in the shared Arena clock (220 ms per normal step)."""
    volley = sum(
        1500 if "protected" in e else 1200 if e["impact"] == "hit" else 680
        for e in effects
        if e["kind"] == "shot"
    )
    if any(e["kind"] == "deliver" for e in effects):
        return min(2000, max(220, volley) + 1150 - 220)
    if any(e["kind"] == "expire" for e in effects):
        return min(2000, max(1100, volley) - 220)
    if any(e["kind"] == "pickup" for e in effects):
        return min(2000, max(680, volley) - 220)
    return min(2000, volley - 220) if volley else (210 if effects else 0)


def point(pos, side):
    x, y = pos
    return (x, HEIGHT - 1 - y if side else y)


def cover_wall(walls, pos):
    """Choose one adjacent block, even after #1 was rebuilt after #2."""
    x, y = pos
    return min(
        (w for w in walls if max(abs(x - w["x"]), abs(y - w["y"])) <= COVER_RADIUS),
        key=lambda w: w["id"],
        default=None,
    )


def can_intercept(snowman, pos):
    """Only an active neighbour on land can take the courier's hit."""
    x, y = snowman["pos"]
    return (
        not snowman["stun"]
        and point((x, y), snowman["side"])[1] < BASE
        and abs(pos[0] - x) + abs(pos[1] - y) == 1
    )


# The centre column contains three river cells, one at each end of the bend.
CHANNEL = (
    [(x, MID_Y + 1) for x in range(MID_X)]
    + [(MID_X, MID_Y + dy) for dy in (1, 0, -1)]
    + [(x, MID_Y - 1) for x in range(MID_X + 1, WIDTH)]
)
BANKS = (
    [MID_Y + 2] * (MID_X + 1) + [MID_Y] * MID_X,
    [MID_Y] * MID_X + [MID_Y - 2] * (MID_X + 1),
)


def starting_map(rng):
    # Isolated trees only on the long runs. The approaches to the bank are open.
    count = (MID_X + 2) // 3
    xs = [
        x + i
        for i, x in enumerate(
            sorted(rng.sample(range(MID_X + 1, WIDTH - count + 1), count))
        )
    ]
    trees = [(x, rng.randint(MID_Y + 3, BASE - 2)) for x in xs]
    river = [MID_Y + 1] * MID_X + [MID_Y] + [MID_Y - 1] * MID_X
    return river, trees + [(WIDTH - 1 - x, HEIGHT - 1 - y) for x, y in trees]


def make_weather(seed):
    """Three balanced cycles followed by one non-wind event and a calm finish."""
    rng = random.Random("forecast:" + str(seed))
    direction = rng.choice(("up", "down"))
    periods = []
    for _ in range(3):
        kinds = ["wind", "wind", "blizzard", "snowfall", "thaw"]
        rng.shuffle(kinds)
        # Reuse the same three strong gusts when the wind reverses.
        gusts = set(rng.sample(range(6), 3))
        for kind in kinds:
            periods.append(("calm", 12, None, ()))
            if kind == "wind":
                periods.append((kind, 6, direction, gusts))
                direction = "down" if direction == "up" else "up"
            else:
                periods.append((kind, 6, None, ()))
    # Keep winds paired. The last 30 turns allow one event with calm on both sides.
    periods.extend(
        [
            ("calm", 12, None, ()),
            (rng.choice(("blizzard", "snowfall", "thaw")), 6, None, ()),
            ("calm", 12, None, ()),
        ]
    )
    forecast = []
    for i, (kind, length, wind, gusts) in enumerate(periods):
        following = periods[i + 1] if i + 1 < len(periods) else None
        for offset in range(length):
            forecast.append(
                dict(
                    kind=kind,
                    wind=wind,
                    gust=offset in gusts,
                    left=length - offset,
                    next=following[0] if following else None,
                    next_wind=following[2] if following else None,
                )
            )
    assert len(forecast) == LIMIT
    return forecast


class Match:
    packing_cost = PACK_STEPS
    snowman_cover = True

    def __init__(self, participants, seed):
        rng = random.Random(str(seed))
        self.river, self.trees = starting_map(rng)
        self.phase = rng.randrange(4 * (WIDTH - 1))
        self.priority = rng.randrange(2)
        self.tick = 0
        self.forecast = make_weather(seed)
        self._gift_rng = random.Random("gifts:" + str(seed))
        self._gift_pair = None
        self.ice = self.next_landing()
        self.effects = []
        self.events = []
        self.teams = []
        self.players = []
        self.bots = []
        self.carrier = None
        self.carry_age = 0
        self.drop = None
        for side, team in enumerate(participants):
            tid = team["team_id"]
            self.teams.append(
                dict(
                    id=tid,
                    name=team.get("display_name") or tid,
                    pickups=0,
                    gifts=0,
                    delivered=[],
                    hits=0,
                    broken=0,
                    snow=16,
                    walls=[],
                )
            )
            roles = team.get("character_types_by_slot") or dict(
                zip(("p1", "p2", "p3"), ROLES)
            )
            if sorted(roles.values()) != sorted(ROLES):
                raise ValueError("В тройке нужны эльф, Гринч и снеговик")
            for role in ROLES:
                slot = next(s for s in roles if roles[s] == role)
                p = dict(
                    team_id=tid,
                    side=side,
                    slot=slot,
                    role=role,
                    pos=point(HOMES[role], side),
                    stun=0,
                    jump=None,
                    remaining=0,
                )
                if role == "gunner":
                    p.update(ammo=0, packing=0)
                self.players.append(p)
                code = team.get("codes_by_slot", {}).get(
                    slot, "def make_move(*args): return 'stay'"
                )
                self.bots.append(Bot(code, p, self.events))

    def index(self, offset=0):
        distance = WIDTH - 1
        return WIDTH - abs(
            (self.phase + self.tick + offset) // 2 % (2 * distance) - distance
        )

    def center(self, offset=0):
        return CHANNEL[self.index(offset)][0]

    def sleigh(self):
        j = self.index()
        return CHANNEL[j - 1 : j + 2]

    def next_landing(self):
        """One short approach per team in each pair of off-centre parcels."""
        direction = 1 if self.index(2) > self.index() else -1
        j = max(0, min(len(CHANNEL) - 1, self.index() - 2 * direction))
        x, y = CHANNEL[j]
        if x == MID_X:
            # Both elves need five steps to the bend and one onto the ice.
            return x, y

        # Preserve the opening behind the sleigh. Later pairs have their own
        # seeded order, independent of the weather, scores and pickup priority.
        near = 0 if x < MID_X else 1
        if self._gift_pair is None:
            self._gift_pair = [1 - near, near]
        elif not self._gift_pair:
            self._gift_pair = [1, 0]
            self._gift_rng.shuffle(self._gift_pair)
        if self._gift_pair.pop() == near:
            return x, y
        # The opposite reach is the half-turn image of this part of the ice.
        return WIDTH - 1 - x, HEIGHT - 1 - y

    def scores(self):
        return {
            t["id"]: t["pickups"] + 10 * t["gifts"] + t["hits"] + 2 * t["broken"]
            for t in self.teams
        }

    @property
    def delivery_winner(self):
        # There is only one parcel, so both teams cannot reach the target together.
        return next((t["id"] for t in self.teams if t["gifts"] >= GIFT_TARGET), None)

    @property
    def finished(self):
        return self.tick >= LIMIT or self.delivery_winner is not None

    def placements(self):
        winner = self.delivery_winner
        if winner is not None:
            return {t["id"]: 1 if t["id"] == winner else 2 for t in self.teams}
        scores = self.scores()
        return {k: 1 + sum(v > n for v in scores.values()) for k, n in scores.items()}

    def weather(self, side=0):
        # Bot coordinates always put home at the bottom, including the wind arrow.
        info = self.forecast[min(self.tick, LIMIT - 1)].copy()
        if side:
            for k in ("wind", "next_wind"):
                if info[k]:
                    info[k] = "down" if info[k] == "up" else "up"
        return info

    @property
    def gift_turns_left(self):
        return GIFT_TURN_LIMIT - self.carry_age if self.carrier is not None else 0

    def snapshot(self):
        return dict(
            turn_limit=LIMIT,
            gift_target=GIFT_TARGET,
            gift_turn_limit=GIFT_TURN_LIMIT,
            gift_turns_left=self.gift_turns_left,
            weather=self.forecast[max(0, self.tick - 1)].copy(),
            width=WIDTH,
            height=HEIGHT,
            river=self.river,
            channel=CHANNEL,
            banks=BANKS,
            safe_bases=True,
            cover_radius=COVER_RADIUS,
            snowman_cover=self.snowman_cover,
            direction=1 if self.index(2) > self.index() else -1,
            trees=self.trees,
            sleigh=self.sleigh(),
            teams=[
                dict(
                    t,
                    delivered=t["delivered"].copy(),
                    walls=[w.copy() for w in t["walls"]],
                )
                for t in self.teams
            ],
            players=[p.copy() for p in self.players],
            carrier=self.carrier,
            ice=self.ice if self.carrier is None and not self.drop else None,
            drop=self.drop,
            priority=self.priority,
            scores=self.scores(),
            effects=self.effects,
            replay_hold_ms=replay_hold_ms(self.effects),
        )

    def board(self, player):
        """Return the same detached, column-first map used by make_move."""
        return self.turn_data(player)[0]

    def turn_data(self, player):
        """Build a fresh map and a small, ordinary Python dictionary for this role."""
        side = player["side"]
        field = [["."] * HEIGHT for _ in range(WIDTH)]
        weather = self.weather(side)
        bank = [point((x, y), side)[1] for x, y in enumerate(BANKS[side])]
        pieces = {}
        frozen = []
        for q in CHANNEL:
            x, y = point(q, side)
            field[x][y] = "~"
        for q in self.trees:
            x, y = point(q, side)
            field[x][y] = "T"
        x, y = point(self.sleigh()[1], side)
        pieces["@"] = (x, y)
        field[x][y] = "@"
        for p in self.players:
            x, y = point(p["pos"], side)
            symbol = SYMBOLS[p["role"]]
            if p["side"] != side:
                symbol = symbol.lower()
            pieces[symbol] = (x, y)
            field[x][y] = symbol
            if p["stun"]:
                frozen.append(symbol)
        for i, t in enumerate(self.teams):
            for wall in t["walls"]:
                x, y = point((wall["x"], wall["y"]), side)
                field[x][y] = "W" if i == side else "w"
            for x in t["delivered"]:
                field[x][BASE if i == side else 1] = "B" if i == side else "b"
        if self.carrier is None and (self.drop or self.ice):
            x, y = point(self.drop or self.ice, side)
            field[x][y] = "p" if self.drop and y < bank[x] else "P"

        # Only the rare overlap needs a second symbol. P, p, B and b always
        # stay on the map, even with a hero or the sleigh in the same cell.
        covered = {ch: (x, y) for ch, (x, y) in pieces.items() if field[x][y] != ch}
        actions = ["stay"]
        state = dict(
            turn=self.tick + 1,
            actions=actions,
            has_gift=self.carrier == side,
            enemy_has_gift=self.carrier == 1 - side,
            gift_turns_left=self.gift_turns_left,
            weather=weather["kind"],
            wind=weather["wind"] if weather["gust"] else None,
            frozen=frozen,
            covered=covered,
        )
        if player["role"] == "gunner":
            state["ammo"] = player["ammo"]
            if not action_locked(player):
                if player["ammo"] < AMMO_LIMIT:
                    actions.append("load")
                if ready_to_fire(player, weather["kind"]):
                    x = player["pos"][0]
                    actions.extend(
                        cmd for cmd, dx in SHOTS.items() if 0 <= x + dx < WIDTH
                    )
                actions.extend(f"jump {x}" for x in range(WIDTH))
        else:
            moves = {cmd: point(q, side) for cmd, q in self.steps(player).items()}
            state.update(moves=moves, bank=bank, next_x=self.center(1))
            actions.extend(moves)
            if player["role"] == "elf":
                state["priority"] = self.priority == side
                state["enemy_ready"] = ready_to_fire(
                    self.players[3 * (1 - side) + 1], weather["kind"]
                )
            else:
                state["snow"] = self.teams[side]["snow"]
                if not action_locked(player):
                    actions.extend(
                        cmd
                        for cmd in self.build_options(side)
                        if not cmd.startswith("wall_up ")
                    )
        return field, state

    def view(self, side):
        """Original map and nested state for already published strategies."""

        def pos(q):
            return point(q, side)

        field = [["."] * HEIGHT for _ in range(WIDTH)]
        for q in CHANNEL:
            x, y = pos(q)
            field[x][y] = "~"
        for x, y in self.trees:
            field[x][pos((x, y))[1]] = "T"
        state = dict(
            turn=self.tick + 1,
            weather=self.weather(side),
            gift_turns_left=self.gift_turns_left,
            base_y=BASE,
            free_base=[
                x for x in range(WIDTH) if x not in self.teams[side]["delivered"]
            ],
            bank=[pos((x, y))[1] for x, y in enumerate(BANKS[side])],
            sleigh=[pos(q) for q in self.sleigh()],
            sleigh_x=self.center(),
            next_x=self.center(1),
            drop=pos(self.drop) if self.drop else None,
            ice=pos(self.ice)
            if self.ice and self.carrier is None and not self.drop
            else None,
            priority=self.priority == side,
        )
        for i, t in enumerate(self.teams):
            group = {k: t[k] for k in ("snow", "pickups", "gifts", "hits", "broken")}
            group["delivered"] = t["delivered"].copy()
            group["walls"] = []
            for w in t["walls"]:
                x = w["x"]
                _, y = pos((x, w["y"]))
                field[x][y] = "W"
                group["walls"].append(dict(w, y=y))
            for p in self.players[i * 3 : i * 3 + 3]:
                x, y = pos(p["pos"])
                symbol = SYMBOLS[p["role"]]
                field[x][y] = symbol if i == side else symbol.lower()
                group[p["role"]] = dict(
                    p,
                    x=x,
                    y=y,
                    pos=(x, y),
                    has_gift=self.carrier == i and p["role"] == "elf",
                )
            gun = group["gunner"]
            gun.update(loaded=bool(gun["ammo"]), reload=0)
            state["us" if side == i else "enemy"] = group
        return field, state

    def actions(self):
        commands = []
        for p, bot in zip(self.players, self.bots):
            if action_locked(p) or bot.disabled:
                commands.append("stay")
                continue
            x, y = point(p["pos"], p["side"])
            if bot.legacy:
                field, state = self.view(p["side"])
                state["role"] = p["role"]
                state["moves"] = {
                    cmd: point(q, p["side"]) for cmd, q in self.steps(p).items()
                }
            else:
                field, state = self.turn_data(p)
                if p["role"] == "gunner" and bot.old_ammo:
                    # Previously published flat-state programs can still read these.
                    state.update(loaded=bool(p["ammo"]), reload=0)
            if bot.board_only:
                commands.append(bot.choose(self.tick + 1, x, y, field))
            else:
                commands.append(bot.choose(self.tick + 1, x, y, field, state))
        return commands

    def claim_ice(self, commands):
        # Decide the single winner before moving either team. The other elf
        # keeps its square and can still be hit on the bank.
        x = self.ice[0]
        claims = [
            i
            for i in (0, 1)
            if commands[3 * i] == "up"
            and self.players[3 * i]["pos"] == (x, BANKS[i][x])
            and self.steps(self.players[3 * i]).get("up") == self.ice
        ]
        if not claims:
            return
        if len(claims) == 2:
            self.carrier = self.priority
            self.priority = 1 - self.priority
        else:
            self.carrier = claims[0]
        # A parcel leaves the ice only once. Recovering it from snow is free.
        self.teams[self.carrier]["pickups"] += 1
        self.effects.append(
            dict(
                kind="pickup",
                side=self.carrier,
                slot=self.players[3 * self.carrier]["slot"],
                end=self.ice,
                points=1,
            )
        )

    def open_cell(self, side, x, y):
        """Passable land on this side, in absolute board coordinates."""
        return (
            0 <= x < WIDTH
            and (1 <= y <= BANKS[1][x] if side else BANKS[0][x] <= y <= BASE)
            and (x, y) not in self.trees
            and all((w["x"], w["y"]) != (x, y) for w in self.teams[side]["walls"])
        )

    def land_step(self, side, pos, dx, dy, filled=()):
        x, y = pos
        u, v = x + dx, y + dy
        if abs(dx) + abs(dy) != 1 or not self.open_cell(side, u, v):
            return None
        # Entering the safe strip with a parcel must always complete a delivery.
        if v == (1 if side else BASE) and u in filled:
            return None
        return u, v

    def routes(self, player):
        """Trace each step separately, so a gust cannot skip a tree or a wall."""
        if player["role"] == "gunner" or player["stun"]:
            return {}
        i = player["side"]
        x, y = player["pos"]
        if (x, y) in CHANNEL:
            return {"down": [(x, BANKS[i][x])]}
        is_elf = player["role"] == "elf"
        weather = self.forecast[min(self.tick, LIMIT - 1)]
        wind = 0
        if is_elf and weather["gust"]:
            wind = 1 if weather["wind"] == "down" else -1
        can_claim = (
            is_elf
            and self.carrier is None
            and self.drop is None
            and self.ice is not None
            and x == self.ice[0]
            and y == BANKS[i][x]
        )
        choices = {}
        filled = self.teams[i]["delivered"] if is_elf and self.carrier == i else ()
        for command, (dx, dy) in MOVES.items():
            dy = -dy if i else dy
            if wind and dy == -wind:
                continue
            if can_claim and command == "up":
                choices[command] = [self.ice]
                continue
            first = self.land_step(i, (x, y), dx, dy, filled)
            if first is None:
                continue
            choices[command] = [first]
            if wind and dy == wind and first != self.drop:
                second = self.land_step(i, first, dx, dy, filled)
                if second:
                    choices[command].append(second)
        return choices

    def steps(self, player):
        return {k: path[-1] for k, path in self.routes(player).items()}

    def walk(self, i, commands, entering):
        # The winner of the contest for the ice has already been selected.
        # Reserve the launch cell until the automatic return completes.
        elf, builder = self.players[3 * i], self.players[3 * i + 2]
        a, b = elf["pos"], builder["pos"]
        path = []
        if entering:
            first = self.ice
        elif a in CHANNEL:
            first = (a[0], BANKS[i][a[0]])
        else:
            path = self.routes(elf).get(commands[3 * i], [a])
            first = path[0]
        second = self.steps(builder).get(commands[3 * i + 2], b)
        if entering and second == a:
            second = b
        if first == second:
            if first == b or (first != a and a not in CHANNEL and self.tick % 2):
                first = a
            else:
                second = b
        # A bonus step happens only after the first one succeeds.
        if len(path) == 2 and first == path[0] and second != path[1]:
            first = path[1]
        elf["pos"], builder["pos"] = first, second

    def can_place(self, i, x, y):
        # Neither the courier nor the dropped parcel may be buried. Even when
        # on the ice the courier needs the exact bank cell to get back.
        elf = self.players[3 * i]["pos"]
        reserved = (elf[0], BANKS[i][elf[0]]) if elf in CHANNEL else elf
        return (
            self.open_cell(i, x, y)
            and point((x, y), i)[1] < BASE
            and (x, y) not in (reserved, self.drop)
        )

    def build_options(self, i):
        """Use the same costs and collision checks for the action list and execution."""
        team = self.teams[i]
        walls, snow = team["walls"], team["snow"]
        x, y = self.players[3 * i + 2]["pos"]
        forward = 1 if i else -1
        options = {}
        if snow < 16:
            options["collect"] = None
        cost = 0 if point((x, y), i)[1] == BASE else 8
        if snow >= cost and len(walls) < 2:
            for cmd, dx in BUILD.items():
                target = x + dx, y + forward
                if self.can_place(i, *target):
                    options[cmd] = (target, cost)
        for wall in walls:
            number = wall["id"]
            if wall["hp"] == 1 and snow >= 5:
                options[f"repair {number}"] = wall
            if (wall["x"], wall["y"]) == (x, y + forward):
                options["remove"] = wall
                if snow and self.can_place(i, x, y + 2 * forward):
                    options["push"] = wall
                    options[f"wall_up {number}"] = wall
        return options

    def build(self, i, command):
        if command in MOVES or command == "stay":
            return
        options = self.build_options(i)
        if command not in options:
            return
        team = self.teams[i]
        walls = team["walls"]
        if command == "collect":
            team["snow"] += 1
        elif command in BUILD:
            (x, y), cost = options[command]
            number = next(j for j in (1, 2) if all(w["id"] != j for w in walls))
            walls.append(dict(id=number, x=x, y=y, hp=2))
            team["snow"] -= cost
        elif command.startswith("repair "):
            options[command]["hp"] = 2
            team["snow"] -= 5
        elif command == "remove":
            walls.remove(options[command])
        else:
            wall = options[command]
            self.players[3 * i + 2]["pos"] = (wall["x"], wall["y"])
            wall["y"] += 1 if i else -1
            team["snow"] -= 1

    def fire(self, i, command):
        p = self.players[3 * i + 1]
        weather = self.forecast[self.tick]["kind"]
        if p["packing"] or command == "load":
            # Starting counts as the first turn. Further steps are automatic,
            # including on a turn when the cannon is frozen or snow starts.
            if p["ammo"] < AMMO_LIMIT:
                p["packing"] += 2 if weather == "snowfall" else 1
                if p["packing"] >= self.packing_cost:
                    p["ammo"] += 1
                    p["packing"] = 0
        elif command.startswith("jump "):
            p["jump"] = int(command.split()[1])
            p["remaining"] = 2
        elif command in SHOTS and ready_to_fire(p, weather):
            x = p["pos"][0] + SHOTS[command]
            if 0 <= x < WIDTH:
                p["ammo"] -= 1
                return dict(kind="shot", side=i, slot=p["slot"], start=p["pos"], x=x)

    def damage_wall(self, shot, walls, wall):
        shot.update(
            impact="wall",
            end=(wall["x"], wall["y"]),
            wall_id=wall["id"],
            hp_before=wall["hp"],
        )
        if self.forecast[self.tick]["kind"] == "thaw":
            wall["hp"] = 0
        else:
            wall["hp"] -= 1
        if not wall["hp"]:
            walls.remove(wall)

    def impact(self, shot):
        i, x = 1 - shot["side"], shot["x"]
        team = self.teams[i]
        walls = team["walls"]
        self.effects.append(shot)
        for y in range(BANKS[i][x], -1, -1) if i else range(BANKS[i][x], HEIGHT):
            q = x, y
            shot["end"] = q
            wall = next((w for w in walls if (w["x"], w["y"]) == q), None)
            if wall:
                self.damage_wall(shot, walls, wall)
                return
            if q in self.trees:
                shot["impact"] = "tree"
                return
            if point(q, i)[1] == BASE:
                continue  # Safe base. The cannon behind it is still a target.
            for p in self.players[3 * i : 3 * i + 3]:
                if p["pos"] != q or p["stun"]:
                    continue
                # Resolve cover only at the would-be hit, after all obstacles.
                carrying = p["role"] == "elf" and self.carrier == i
                if carrying:
                    wall = cover_wall(walls, q)
                    if wall:
                        shot["protected"] = q
                        self.damage_wall(shot, walls, wall)
                        return
                    snowman = self.players[3 * i + 2]
                    if self.snowman_cover and can_intercept(snowman, q):
                        # The snowman takes a normal hit. Only this shot is
                        # intercepted, so the next one can still drop the gift.
                        shot.update(protected=q, end=snowman["pos"])
                        p = snowman
                        carrying = False
                shot.update(
                    impact="hit", points=1, role=p["role"], target_slot=p["slot"]
                )
                self.teams[1 - i]["hits"] += 1
                if carrying:
                    self.carrier = None
                    self.drop = q
                home = HOMES[p["role"]]
                dest = point(home, i)
                if any(a["pos"] == dest and a != p for a in self.players):
                    dest = point((home[0] + 1, home[1]), i)
                p.update(pos=dest, stun=FREEZE_TURNS[p["role"]], jump=None, remaining=0)
                return
            if q == self.drop:
                self.drop = None
                shot.update(impact="gift", points=2)
                self.teams[shot["side"]]["broken"] += 1
                return
        shot["impact"] = "miss"

    def step(self, commands):
        if self.finished:
            raise ValueError("Матч уже завершён")
        self.effects = []
        previous_carrier = self.carrier
        available = previous_carrier is None and self.drop is None
        frozen = [p for p in self.players if p["stun"]]
        commands = [
            "stay" if action_locked(p) else c for p, c in zip(self.players, commands)
        ]
        if available:
            self.claim_ice(commands)
        shots = []
        for i in (0, 1):
            self.walk(i, commands, available and self.carrier == i)
            self.build(i, commands[3 * i + 2])
            shot = self.fire(i, commands[3 * i + 1])
            if shot:
                shots.append(shot)
        # Each team can bank one parcel per column, before resolving the volley.
        if self.carrier is not None:
            i = self.carrier
            q = self.players[3 * i]["pos"]
            team = self.teams[i]
            if point(q, i)[1] == BASE and q[0] not in team["delivered"]:
                self.carrier = None
                team["delivered"].append(q[0])
                team["gifts"] = len(team["delivered"])
                self.effects.append(
                    dict(
                        kind="deliver",
                        side=i,
                        end=q,
                        slot=self.players[3 * i]["slot"],
                        points=10,
                    )
                )
        for shot in shots:
            self.impact(shot)
        for i in (0, 1):
            p = self.players[3 * i]
            if p["stun"]:
                continue
            q = p["pos"]
            if q == self.drop:
                self.carrier = i
                self.drop = None
                self.effects.append(dict(kind="recover", side=i, end=q))
        # Pickup and recovery leave all 15 subsequent turns available. On
        # the last one a delivery or a direct hit still resolves before expiry.
        if self.carrier is not None and self.carrier == previous_carrier:
            self.carry_age += 1
            if self.gift_turns_left == 0:
                elf = self.players[3 * self.carrier]
                self.effects.append(
                    dict(kind="expire", side=self.carrier, slot=elf["slot"], end=elf["pos"])
                )
                self.carrier = None
        if self.carrier is None:
            self.carry_age = 0
        for p in frozen:
            p["stun"] -= 1
        for p in self.players[1::3]:
            if p["remaining"]:
                p["remaining"] -= 1
                if not p["remaining"]:
                    p["pos"] = (p["jump"], p["pos"][1])
                    p["jump"] = None
        self.tick += 1
        if not available and self.carrier is None and self.drop is None:
            # Resolve the entire simultaneous turn but never drop a fresh
            # parcel after a winning delivery or on the last turn.
            if self.finished:
                self.ice = None
                return
            self.ice = self.next_landing()
            self.effects.append(
                dict(kind="landing", start=self.sleigh()[1], end=self.ice)
            )


def run(context=None):
    ctx = (
        context
        if context is not None
        else json.loads(os.getenv("AGP_RUN_CONTEXT", "{}"))
    )
    participants = ctx.get("participants") or [
        dict(ctx, team_id=ctx.get("team_id", "A")),
        dict(team_id="demo-B"),
    ]
    if (
        len(participants) != 2
        or participants[0]["team_id"] == participants[1]["team_id"]
    ):
        raise ValueError("Нужны две разные команды")
    game = Match(participants, ctx.get("seed", ctx.get("run_id", "sleigh")))
    if ctx.get("run_kind") == "training_match" and ctx.get("debug_trace") is True:
        for bot in game.bots:
            bot.record_turn = True
    frames = []
    while True:
        finished = game.finished
        frames.append(
            dict(
                tick=game.tick,
                phase="finished" if finished else "running",
                frame=game.snapshot(),
            )
        )
        if finished:
            break
        game.step(game.actions())
    scores = game.scores()
    places = game.placements()
    winners = [k for k in scores if places[k] == 1]
    result = dict(
        status="finished",
        scores=scores,
        placements=places,
        events=game.events,
        frames=frames,
        metrics=dict(
            turns=game.tick,
            winner_team_ids=winners,
            is_tie=len(winners) == 2,
            gift_target=GIFT_TARGET,
            finish_reason="gift_target"
            if game.delivery_winner is not None
            else "turn_limit",
        ),
    )
    if len(winners) == 2:
        result["tie_resolution"] = "explicit_tie"
    return result


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, separators=(",", ":")))
