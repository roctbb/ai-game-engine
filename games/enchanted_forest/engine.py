"""Snow couriers. All positions are (x, y), origin at the top left."""

import builtins
import dataclasses
import json
import os
import random
import sys
import typing
from bisect import bisect_right
from itertools import accumulate
from types import ModuleType

try:
    from arena_bot_runtime import TeamBot, bot_imports
except ModuleNotFoundError:
    # Standalone simulations run from the source checkout, outside the worker archive.
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services/worker/src/worker_service"))
    from arena_bot_runtime import TeamBot, bot_imports


N = 33
SHARED_TEAM_VIEW = True  # Only the hero coordinates differ within one team and tick.
PERIOD_TURNS = 20
FIRST_FAIR_TURNS = 30
FINAL_FAIR_TURNS = 100
GIFTS_PER_LIGHT = 4
WINNING_LIGHTS = 4
FRAME_MS = 457
FIREWORK_HOLD_MS = 900
STAR_HOLD_MS = 1800
MAX_HOLD_MS = 2000
DRIFT_LIFETIME = 45
FREEZE_TURNS = 3
SHIELD_TURNS = 2
CENTER = (N // 2, N // 2)
FOREST_EDGE = 5
# Inclusive rectangles for the top left team. Rotate around the tree for the others.
# A final sector includes the midpoint of the clockwise arm only, so no cells overlap.
BASE_SHAPES = {
    "home": ((1, 1, 3, 3),),
    "fair": ((0, 0, 8, FOREST_EDGE - 1),),
    "final": ((0, 0, N // 2, FOREST_EDGE - 1), (0, FOREST_EDGE, FOREST_EDGE - 1, N // 2 - 1)),
}
PLAYER_SYMBOLS = {"deer": "D", "elf": "E", "grinch": "G"}
CARDINAL = dict(up=(0, -1), right=(1, 0), down=(0, 1), left=(-1, 0))
DIRECTIONS = dict(CARDINAL, up_right=(1, -1), up_left=(-1, -1), down_left=(-1, 1), down_right=(1, 1))
ROLES = {"deer": (2, 0, 0), "elf": (3, 3, 5), "grinch": (0, 10, 8)}
SCHEDULE = (
    ("quiet", PERIOD_TURNS),
    ("snowfall", PERIOD_TURNS),
    ("tailwind", PERIOD_TURNS),
    ("gifts", PERIOD_TURNS),
    ("blizzard", PERIOD_TURNS),
    ("snowfall", PERIOD_TURNS),
    ("big_bases", FIRST_FAIR_TURNS),
    ("tailwind", PERIOD_TURNS),
    ("blizzard", PERIOD_TURNS),
    ("gifts", PERIOD_TURNS),
    ("blizzard", PERIOD_TURNS),
    ("big_bases", FINAL_FAIR_TURNS),
)
BELLS = tuple(event for event, _ in SCHEDULE)
PERIOD_ENDS = tuple(accumulate(duration for _, duration in SCHEDULE))
LIMIT = PERIOD_ENDS[-1]
ALL = [(x, y) for y in range(N) for x in range(N)]


def throw_reach(player, event):
    _, _, reach = ROLES[player["role"]]
    return reach + 2 if reach and event == "tailwind" else reach


def collect_gain(player, event):
    if player["frozen"]:
        return 0
    space = player["max_snow"] - player["snow"]
    return min(space, 2 if event == "snowfall" else 1)


def player_view(player, event):
    """Use the same rules for bot observations, replays and action resolution."""
    return dict(player, reach=throw_reach(player, event), collect_gain=collect_gain(player, event))


def rotate(p, steps):
    x, y = p
    for _ in range(steps):
        x, y = N - 1 - y, x
    return x, y


def rotate_rect(rect, corner):
    x, y = rotate(rect[:2], corner)
    u, v = rotate(rect[2:], corner)
    return min(x, u), min(y, v), max(x, u), max(y, v)


def offset(a, b):
    return a[0] + b[0], a[1] + b[1]


def inside(p):
    return 0 <= p[0] < N and 0 <= p[1] < N


def distance(p, q):
    return max(abs(p[0] - q[0]), abs(p[1] - q[1]))


def woodland(seed="forest"):
    """Keep the outer gates fixed and rotate a single inner sector for equal routes."""
    mid = N // 2
    border = {
        (x, FOREST_EDGE)
        for x in range(FOREST_EDGE, N - 1 - FOREST_EDGE)
        if x not in (8, mid + 2, mid + 3)
    }
    rng = random.Random("forest:" + str(seed))
    # Two narrow passages per side in the middle ring, one per side at the clearing.
    # Keep both approaches to each gate open for building or digging.
    for _ in range(16):
        gates = (rng.randrange(10, mid), rng.randrange(mid + 1, N - 10))
        wall = {(x, 8) for x in range(8, N - 9) if x not in gates}
        for start, stop, y in ((7, mid, 7), (mid + 1, N - 8, 7), (10, N - 10, 9)):
            wall.add((rng.choice([x for x in range(start, stop) if x not in gates]), y))
        entry = rng.choice((mid - 3, mid - 2, mid + 2, mid + 3))
        wall.update((x, 11) for x in range(11, N - 12) if x != entry)
        trees = {rotate(p, i) for p in border | wall for i in range(4)}
        if connected(trees):
            return trees
    # Keep the same gates without the extra trees if a corridor was cut off.
    return {rotate(p, i) for p in border | wall if p[1] not in (7, 9) for i in range(4)}


def connected(trees):
    # Reject any enclosed pockets, including those away from spawn points.
    seen, pending = {CENTER}, [offset(CENTER, (0, 1))]
    while pending:
        point = pending.pop()
        if point in seen or point in trees or not inside(point):
            continue
        seen.add(point)
        pending.extend(offset(point, delta) for delta in CARDINAL.values())
    return len(seen) + len(trees) == N * N


# dataclasses looks up the defining module for string annotations and generated
# methods. Keep that namespace separate from the engine and all player globals.
BOT_MODULE = "_forest_bot"
sys.modules.setdefault(BOT_MODULE, ModuleType(BOT_MODULE))
PUBLIC_MODULES = {"dataclasses": dataclasses, "typing": typing}


def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level:
        raise ImportError("Недоступный модуль " + name)
    if name in PUBLIC_MODULES:
        # Keep implementation imports private. get_type_hints evaluates arbitrary
        # string annotations outside the worker's player-code checks.
        source = PUBLIC_MODULES[name]
        module = ModuleType(name)
        for key in source.__all__:
            if key != "get_type_hints":
                setattr(module, key, getattr(source, key))
        return module
    if name not in ("math", "collections", "heapq", "itertools", "copy"):
        raise ImportError("Недоступный модуль " + name)
    return __import__(name, globals, locals, fromlist, level)


GRID_OBSERVATION = True
BOT_FLAGS = ()


class Bot(TeamBot):
    def __init__(self, source, player, events, *, load_code=exec, match_seed="check"):
        super().__init__(player, events)
        keys = (
            "abs all any bool dict enumerate float int len list max min range set str sum tuple zip sorted "
            "reversed round isinstance next iter map filter pow ord chr divmod frozenset slice "
            "Exception ValueError TypeError IndexError KeyError"
        ).split()
        functions = {key: getattr(builtins, key) for key in keys}
        functions.update(print=self.log, __import__=bot_imports(safe_import, player, match_seed),
                         __build_class__=builtins.__build_class__)
        env = {"__builtins__": functions, "__name__": BOT_MODULE}
        self.call(lambda: load_code(compile(source, "<bot>", "exec"), env), loading=True)
        self.move = env.get("make_move")

    def choose(self, tick, *args):
        # Diagnostics refer to the input tick. The result appears in the next frame.
        self.tick, self.turn = tick, tick + 1
        # Observe only the caller's own input, before user code can mutate the board.
        if self.record_turn and not self.disabled:
            x, y, field = args[:3]
            nearby = {
                name: field[nx][ny]
                for name, nx, ny in (("up", x, y - 1), ("down", x, y + 1),
                                     ("left", x - 1, y), ("right", x + 1, y))
                if 0 <= nx < len(field) and 0 <= ny < len(field[nx])
            }
            trace = dict(type="debug_snapshot", tick=self.turn, team_id=self.player["team_id"],
                         slot_key=self.player["slot"], x=x, y=y, neighbors=nearby)
            self.events.append(trace)
        else:
            trace = None
        command = self.call(lambda: self.move(*args))
        if not isinstance(command, str) or command not in COMMANDS:
            if not getattr(self, "warned", False):
                value = repr(command[:60]) if type(command) is str else type(command).__name__
                self.failure = dict(kind="command", message=f"Получено {value}. Верните одну строку с допустимым действием.")
                self.event("bot_error", "Верните одну строку с допустимым действием")
                self.warned = True
            return "stay"
        if trace is not None and not self.disabled:
            trace["returned"] = command
        return command


COMMANDS = (
    {"stay", "collect", *DIRECTIONS}
    | {"shoot_" + direction for direction in DIRECTIONS}
    | {prefix + "_" + direction for prefix in ("dig", "build") for direction in CARDINAL}
)


def world_commands(corner):
    """Translate a validated bot command back to the shared board."""
    around = ("up", "up_right", "right", "down_right", "down", "down_left", "left", "up_left")
    commands = {"stay": "stay", "collect": "collect"}
    for i, direction in enumerate(around):
        target = around[(i + 2 * corner) % 8]
        for prefix in ("", "shoot_", "dig_", "build_"):
            if prefix + direction in COMMANDS:
                commands[prefix + direction] = prefix + target
    return commands


WORLD_COMMANDS = tuple(world_commands(i) for i in range(4))


class Match:
    def __init__(self, participants, seed, bot_factory=Bot):
        self.seed = str(seed)
        self.rng = random.Random(self.seed)
        self.wind = random.Random("wind:" + self.seed)
        self.bots, self.players, self.events = [], [], []
        self.hit_counts = {}
        self.initiative = next((p["team_id"] for p in participants if p.get("initiative")), None)
        self.thaw_at = {}
        self.drift_owners = {}
        self.teams, self.drifts = {}, {}
        self.stock_slots = {}
        self.base_rects = {shape: {} for shape in BASE_SHAPES}
        self.base_cells = {shape: {} for shape in BASE_SHAPES}
        self.effects = []  # Visual cues for the replay only, never passed to make_move.
        self.trees = woodland(seed)
        self.walls = self.trees | {CENTER}
        self.tick = 0
        self.finish_reason = None
        self.corners = (0, 2) if len(participants) == 2 else tuple(range(len(participants)))
        self.team_corners = {}
        self._rotated_bases = {}
        # Both gifts on each side are equidistant from the two neighbouring corners.
        self.gifts = {rotate((N // 2, y), side) for side in range(4) for y in (1, 3)}
        # One short route and one longer approach, rotated for the active bases.
        outer = [
            (self.rng.randint(5, 8), self.rng.randint(1, 4)),
            (self.rng.randrange(10, N // 2), self.rng.randint(1, 4)),
        ]
        for corner, part in zip(self.corners, participants):
            tid = part["team_id"]
            self.team_corners[tid] = corner
            home = rotate((2, 2), corner)
            self.walls.add(home)
            self.teams[tid] = dict(name=part.get("display_name", tid), home=home, loose=0, lights=0)
            # Start at the three outer corners so parcels leave the doorway clear.
            self.stock_slots[tid] = tuple(
                rotate(pos, corner)
                for pos in ((1, 1), (3, 1), (1, 3), (3, 3), (1, 2), (2, 1), (3, 2), (2, 3))
            )
            for shape, regions in BASE_SHAPES.items():
                rects = tuple(rotate_rect(rect, corner) for rect in regions)
                self.base_rects[shape][tid] = rects
                for x1, y1, x2, y2 in rects:
                    for x in range(x1, x2 + 1):
                        for y in range(y1, y2 + 1):
                            if (x, y) != home:
                                self.base_cells[shape][x, y] = tid
            self.gifts.update(rotate(p, corner) for p in outer)
            roles = part.get("character_types_by_slot") or dict(zip(("p1", "p2", "p3"), ROLES))
            for i, point in enumerate(((3, 2), (2, 3), (3, 3)), 1):
                slot = f"p{i}"
                role = roles[slot]
                capacity, ammo, _ = ROLES[role]
                player = dict(
                    team_id=tid,
                    slot=slot,
                    role=role,
                    pos=rotate(point, corner),
                    capacity=capacity,
                    max_snow=ammo,
                    snow=0,
                    gifts=0,
                    frozen=0,
                    immune=0,
                )
                self.players.append(player)
                code = part["codes_by_slot"].get(slot, "")
                self.bots.append(bot_factory(code, player, self.events, match_seed=self.seed))
        # A team delivers anywhere in its own zone but can raid only beside another cabin.
        # Use the same cells for the bots' maps and the end-of-turn transactions.
        self.team_bases = {
            shape: {
                team: self.base_cells["home"] | {q: owner for q, owner in cells.items() if owner == team}
                for team in self.teams
            }
            for shape, cells in self.base_cells.items()
        }
        self.plaza = [p for p in ALL if 0 < distance(p, CENTER) <= 3]
        self.spawn(2 * len(self.teams))

    @property
    def period(self):
        # The result frame still shows the board on which the last move was scored.
        played = self.tick - 1 if self.finish_reason else self.tick
        return bisect_right(PERIOD_ENDS, played, hi=len(BELLS) - 1)

    @property
    def base_shape(self):
        if BELLS[self.period] != "big_bases":
            return "home"
        return "final" if self.period == len(BELLS) - 1 else "fair"

    @property
    def bases(self):
        return self.base_cells[self.base_shape]

    def bases_for(self, team_id):
        return self.team_bases[self.base_shape][team_id]

    def stock_cells(self):
        """Mark the shared reserve near each cabin, without creating collectible items."""
        occupied = {p["pos"] for p in self.players}
        # If the base is crowded the usual 'under' rule applies.
        return {
            key: sorted(slots, key=occupied.__contains__)[: self.teams[key]["loose"]]
            for key, slots in self.stock_slots.items()
        }

    def spawn(self, n):
        free = [p for p in self.plaza if p not in self.gifts and p not in self.drifts and not self.at(p)]
        per_team = 4 if BELLS[self.period] == "gifts" else 3
        remaining = per_team * len(self.teams) - len(self.gifts.intersection(self.plaza))
        placed = self.rng.sample(free, max(0, min(n, len(free), remaining)))
        self.gifts.update(placed)
        if self.tick:
            self.effects.extend(dict(kind="spawn", pos=q) for q in placed)

    def scatter(self):
        # Each wave sends one gift towards every participating corner.
        occupied = self.gifts | self.walls | self.drifts.keys() | self.bases.keys()
        occupied.update(p["pos"] for p in self.players)
        available = self.gifts.intersection(self.plaza) - {p["pos"] for p in self.players}
        # Both waves stay inside the outer ring. Keep the first near the gates.
        for band in (range(6, 8), range(9, 13)):
            if len(available) < len(self.corners):
                break
            options = []
            for x in band:
                for y in range(7, N // 2):
                    group = [rotate((x, y), i) for i in self.corners]
                    if occupied.isdisjoint(group):
                        options.append(group)
            if not options:
                continue
            for dest in self.wind.choice(options):
                src = min(available, key=lambda a: (distance(a, dest), a))
                available.remove(src)
                self.gifts.remove(src)
                self.gifts.add(dest)
                self.effects.append(dict(kind="scatter", start=src, pos=dest))

    def at(self, point):
        return next((p for p in self.players if p["pos"] == point), None)

    def clear(self, point):
        return inside(point) and point not in self.walls and point not in self.drifts

    def walkable(self, point, team_id):
        return self.clear(point) or (point in self.drifts and self.drift_owners.get(point) == team_id)

    def place_drift(self, point, team_id, layers=3, turns=DRIFT_LIFETIME):
        self.drifts[point] = layers
        self.drift_owners[point] = team_id
        self.thaw_at[point] = self.tick + turns

    def map_view(self, team_id):
        """Apply team visibility in world coordinates, before rotating for make_move."""
        field = [["."] * N for _ in range(N)]
        for x, y in self.trees:
            field[x][y] = "#"
        for x, y in self.bases_for(team_id):
            field[x][y] = "b"
        stock = self.stock_cells()
        for key, team in self.teams.items():
            x, y = team["home"]
            field[x][y] = "H"
            for x, y in stock[key]:
                field[x][y] = "*"
        field[CENTER[0]][CENTER[1]] = "T"
        for x, y in self.gifts:
            field[x][y] = "*"
        for (x, y), hp in self.drifts.items():
            field[x][y] = "." if self.drift_owners.get((x, y)) == team_id else str(hp)

        players = {}
        event = BELLS[self.period]
        for player in self.players:
            info = player_view(player, event)
            x, y = info.pop("pos")
            info["under"] = field[x][y]
            players[x, y] = info
            field[x][y] = PLAYER_SYMBOLS[player["role"]]
        return field, players

    def bot_view(self, team_id):
        """Rotate every coordinate into the team's frame, with its cabin at (2, 2)."""
        corner = self.team_corners[team_id]
        turns = (-corner) % 4
        field, players = self.map_view(team_id)
        # field is column-major. Each transpose below undoes one clockwise turn.
        for _ in range(corner):
            field = list(zip(*field[::-1]))
        state = self.turn_info()
        for team in state["teams"].values():
            team["home"] = rotate(team["home"], turns)
        state["players"] = {rotate(pos, turns): p for pos, p in players.items()}
        key = (team_id, self.base_shape)
        if key not in self._rotated_bases:
            self._rotated_bases[key] = {
                rotate(pos, turns): owner for pos, owner in self.bases_for(team_id).items()
            }
        state["bases"] = self._rotated_bases[key].copy()
        state["drift_turns"] = {rotate(pos, turns): end - self.tick for pos, end in self.thaw_at.items()}
        return field, state

    def turn_info(self):
        bell = self.period
        return dict(
            size=N,
            tick=self.tick,
            turns_left=0 if self.finish_reason else LIMIT - self.tick,
            bell=bell + 1,
            event=BELLS[bell],
            next_event=BELLS[bell + 1] if not self.finish_reason and bell + 1 < len(BELLS) else None,
            event_left=0 if self.finish_reason else PERIOD_ENDS[bell] - self.tick,
            teams={key: t.copy() for key, t in self.teams.items()},
        )

    def replay_state(self):
        info = self.turn_info()
        stock = self.stock_cells()
        for key, team in info["teams"].items():
            team["bot_turns"] = (-self.team_corners[key]) % 4
            team["base_zones"] = self.base_rects[self.base_shape][key]
            team["stock_cells"] = stock[key]
            if key == self.initiative:
                team["initiative"] = True
        players = [bot.replay_player(player_view(p, info["event"]), self.tick)
                   for bot, p in zip(self.bots, self.players)]
        for p in players:
            if p["max_snow"]:
                p["hits"] = self.hit_counts.get((p["team_id"], p["slot"]), 0)
        return dict(
            **info,
            turn_limit=LIMIT,
            winning_lights=WINNING_LIGHTS,
            finish_reason=self.finish_reason,
            walls=sorted(self.walls),
            gifts=sorted(self.gifts),
            drifts=[(*p, hp, self.thaw_at[p] - self.tick, self.drift_owners.get(p)) for p, hp in self.drifts.items()],
            players=players,
        )

    def actions(self):
        result = []
        views = {}
        for bot, player in zip(self.bots, self.players):
            if player["frozen"] or bot.disabled:
                result.append("stay")
                continue
            team_id = player["team_id"]
            if team_id not in views:
                views[team_id] = self.bot_view(team_id)
            field, shared = views[team_id]
            # Each strategy can edit its own input without affecting teammates.
            state = shared.copy()
            for key in ("teams", "players"):
                state[key] = {k: record.copy() for k, record in shared[key].items()}
            for key in ("bases", "drift_turns"):
                state[key] = shared[key].copy()
            corner = self.team_corners[team_id]
            x, y = rotate(player["pos"], (-corner) % 4)
            view = [list(column) for column in field]
            command = bot.choose(self.tick, x, y, view, state)
            result.append(WORLD_COMMANDS[corner][command])
        return result

    def step(self, commands):
        if self.finish_reason:
            return
        self.effects = []
        event = BELLS[self.period]
        order = list(range(len(self.players)))
        pivot = self.tick % len(order)
        order = order[pivot:] + order[:pivot]
        commands = list(commands)
        for i in order:
            p = self.players[i]
            p["immune"] = max(0, p["immune"] - 1)
            if p["frozen"]:
                p["frozen"] -= 1
                commands[i] = "stay"
        self.move(commands, self.movement_order(order))

        # All throws see the same board. Delay returns so that crossfire is symmetric
        # and a second throw cannot hit a different hero behind the first one.
        hits = {}
        for i in order:
            p = self.players[i]
            verb, _, direction = commands[i].partition("_")
            allowed = DIRECTIONS if p["role"] == "grinch" else CARDINAL
            if verb == "shoot" and p["snow"] and direction in allowed:
                p["snow"] -= 1
                target = self.throw(p, allowed[direction], event)
                if target is not None:
                    # Credit every accurate throw, but send a shared target home only once.
                    key = (p["team_id"], p["slot"])
                    self.hit_counts[key] = self.hit_counts.get(key, 0) + 1
                    hits[target["pos"]] = target
        for target in hits.values():
            self.hit(target)

        for i in order:
            p, command = self.players[i], commands[i]
            if p["frozen"]:
                continue
            if command == "collect":
                gain = collect_gain(p, event)
                if gain:
                    p["snow"] += gain
                    self.effects.append(dict(kind="collect", pos=p["pos"], count=gain))
            verb, _, direction = command.partition("_")
            if direction not in CARDINAL:
                continue
            target = offset(p["pos"], CARDINAL[direction])
            if verb == "build" and p["role"] == "grinch" and p["snow"] >= 3:
                if not self.clear(target) or self.at(target):
                    continue
                if target not in self.gifts and target not in self.bases and distance(target, CENTER) > 3:
                    self.place_drift(target, p["team_id"])
                    self.effects.append(dict(kind="build", pos=target))
                    p["snow"] -= 3
            if verb == "dig" and p["role"] == "elf" and target in self.drifts:
                self.drifts[target] -= 1
                if self.drifts[target]:
                    self.effects.append(dict(kind="dig", pos=target))
                else:
                    self.remove_drift(target, "break")
        self.settle_gifts(order)
        self.tick += 1
        # Resolve the entire turn, including simultaneous deposits and raids,
        # before comparing scores. Never start the next weather event after a win.
        if any(t["lights"] >= WINNING_LIGHTS for t in self.teams.values()):
            self.finish_reason = "star"
        elif self.tick >= LIMIT:
            self.finish_reason = "turn_limit"
        for point, deadline in list(self.thaw_at.items()):
            if self.tick >= deadline:
                self.remove_drift(point, "melt")
        if self.tick % 5 == 0 and not self.finish_reason:
            upcoming = BELLS[self.period]
            if upcoming == "blizzard" and event != upcoming:
                self.scatter()
            batch = (len(self.teams) + 1) // 2
            self.spawn(batch * 2 if upcoming == "gifts" else batch)

    def remove_drift(self, point, kind):
        del self.drifts[point]
        self.drift_owners.pop(point, None)
        self.thaw_at.pop(point, None)
        self.effects.append(dict(kind=kind, pos=point))

    def movement_order(self, order):
        # An independent draw per pair of turns leaves the gift and wind streams intact.
        teams = list(self.teams)
        random.Random(f"{self.seed}/teams/{self.tick // 2}").shuffle(teams)
        if self.tick % 2:
            teams.reverse()
        priority = {team: rank for rank, team in enumerate(teams)}
        # Stable sorting preserves the rotating order among teammates.
        return sorted(order, key=lambda i: priority[self.players[i]["team_id"]])

    def move(self, commands, order):
        # Resolve competing destinations and intersecting diagonals before following chains.
        old = [p["pos"] for p in self.players]
        new = old[:]
        claimed, midpoints = set(), set()
        for i in order:
            name = commands[i]
            if name not in DIRECTIONS:
                continue
            dx, dy = DIRECTIONS[name]
            target = offset(old[i], (dx, dy))
            team_id = self.players[i]["team_id"]
            if dx and dy:
                if self.players[i]["role"] != "deer" or not all(
                    self.walkable(q, team_id) and q not in old
                    for q in (offset(old[i], (dx, 0)), offset(old[i], (0, dy)))
                ):
                    continue
            mid = offset(old[i], target)
            if self.walkable(target, team_id) and target not in claimed and mid not in midpoints:
                new[i] = target
                claimed.add(target)
                midpoints.add(mid)
        while True:
            blocked = {a for a, b in zip(old, new) if a == b}
            changed = False
            for i, point in enumerate(new):
                if point != old[i] and point in blocked:
                    new[i], changed = old[i], True
            if not changed:
                break
        for p, point in zip(self.players, new):
            p["pos"] = point

    def throw(self, shooter, delta, event):
        point = shooter["pos"]
        trace = dict(kind="flight", start=point, team_id=shooter["team_id"], slot=shooter["slot"], impact="miss")
        self.effects.append(trace)
        dx, dy = delta
        for _ in range(throw_reach(shooter, event)):
            x, y = point
            if dx and dy and (not self.clear((x + dx, y)) or not self.clear((x, y + dy))):
                trace.update(pos=(x + dx / 2, y + dy / 2), impact="wall")
                break
            point = offset(point, delta)
            trace["pos"] = point
            # A hero on a friendly drift is exposed. The drift still stops shots from either side.
            target = self.at(point)
            if target and target["team_id"] != shooter["team_id"]:
                trace["impact"] = "shield" if target["immune"] else "hit"
                trace["target"] = dict(team_id=target["team_id"], slot=target["slot"])
                return None if target["immune"] else target
            if not self.clear(point):
                trace["impact"] = "wall"
                break
        return None

    def hit(self, p):
        q = p["pos"]
        # The shield counter is decremented before the first volley of each turn.
        frozen = FREEZE_TURNS
        if self.initiative == p["team_id"]:
            self.initiative = None
            frozen -= 1
            self.effects.append(dict(kind="initiative", team_id=p["team_id"], slot=p["slot"], pos=q))
        p.update(frozen=frozen, immune=frozen + SHIELD_TURNS + 1)
        bases = self.bases
        if p["gifts"]:
            free = (
                a
                for a in ALL
                if self.clear(a) and a not in bases and a not in self.gifts and not self.at(a)
            )
            dropped = sorted(free, key=lambda a: distance(q, a))[: p["gifts"]]
            self.gifts.update(dropped)
            self.effects.extend(dict(kind="drop", start=q, pos=dest) for dest in dropped)
            p["gifts"] = 0
        # A return always goes to the cabin, even when the scoring area grows.
        home = self.teams[p["team_id"]]["home"]
        if distance(q, home) == 1:
            return
        free = (
            a
            for a in ALL
            if self.clear(a) and not self.at(a) and bases.get(a, p["team_id"]) == p["team_id"]
        )
        target = min(free, key=lambda a: (distance(a, home), distance(a, q)), default=q)
        if target != q:
            self.effects.append(
                dict(kind="return", start=q, pos=target, team_id=p["team_id"], slot=p["slot"])
            )
            p["pos"] = target

    def settle_gifts(self, order):
        # Resolve all deposits before raids. A fourth gift is safe regardless of seat order.
        raiders = []
        for i in order:
            p = self.players[i]
            if not p["capacity"] or p["frozen"]:
                continue
            q = p["pos"]
            if q in self.gifts and p["gifts"] < p["capacity"]:
                self.gifts.remove(q)
                self.effects.append(dict(kind="pickup", pos=q))
                p["gifts"] += 1
            owner = self.bases_for(p["team_id"]).get(q)
            if owner is None:
                continue
            if owner != p["team_id"]:
                raiders.append((p, owner))
            elif p["gifts"]:
                base = self.teams[owner]
                lights, base["loose"] = divmod(base["loose"] + p["gifts"], GIFTS_PER_LIGHT)
                base["lights"] += lights
                self.effects.append(dict(kind="deliver", start=q, pos=base["home"], count=p["gifts"]))
                if lights:
                    self.effects.append(dict(kind="light", pos=base["home"]))
                p["gifts"] = 0

        for p, owner in raiders:
            base = self.teams[owner]
            n = min(p["capacity"] - p["gifts"], base["loose"])
            if n:
                base["loose"] -= n
                p["gifts"] += n
                self.effects.append(dict(kind="steal", start=base["home"], pos=p["pos"], count=n))

    def scores(self):
        return {
            key: team["lights"] * 100
            + team["loose"] * 20
            + sum(p["gifts"] for p in self.players if p["team_id"] == key)
            for key, team in self.teams.items()
        }


def volley_hold_ms(shots):
    """Reserve time for the whole volley on the shared playback clock."""
    if not shots:
        return 0
    # The host already includes one ordinary turn. The pause includes
    # time to read the result, even if the snowball travels just one cell.
    duration = sum(1400 if cue["impact"] == "hit" else 800 for cue in shots)
    return min(MAX_HOLD_MS, duration - FRAME_MS)


def replay_hold_ms(effects, finish_reason):
    """All cabins celebrate together on the wide shot, including on the host's clock."""
    volley = volley_hold_ms([cue for cue in effects if cue["kind"] == "flight"])
    if finish_reason == "star":
        return max(volley, STAR_HOLD_MS)
    if any(cue["kind"] == "light" for cue in effects):
        return min(MAX_HOLD_MS, volley + FIREWORK_HOLD_MS)
    return volley


def run(context=None, *, bot_factory=Bot):
    ctx = context if context is not None else json.loads(os.getenv("AGP_RUN_CONTEXT", "{}"))
    participants = ctx.get("participants") or [
        dict(ctx, team_id=ctx.get("team_id", "A")),
        dict(ctx, team_id="demo-B"),
    ]
    if not 2 <= len(participants) <= 4:
        raise ValueError("Нужно от двух до четырёх команд")
    game = Match(participants, ctx.get("seed") or ctx.get("run_id") or "forest", bot_factory)
    if ctx.get("run_kind") == "training_match" and ctx.get("debug_trace") is True:
        for bot in game.bots:
            bot.record_turn = True
    frames = []
    while True:
        state = game.replay_state()
        state["scores"] = game.scores()
        state["effects"] = game.effects
        hold = replay_hold_ms(game.effects, game.finish_reason)
        if hold:
            state["replay_hold_ms"] = hold
        phase = "finished" if game.finish_reason else "running"
        frames.append(dict(tick=game.tick, phase=phase, frame=state))
        if game.finish_reason:
            break
        game.step(game.actions())
    scores = game.scores()
    places = {key: 1 + sum(other > value for other in scores.values()) for key, value in scores.items()}
    winners = [key for key, rank in places.items() if rank == 1]
    result = dict(
        status="finished",
        scores=scores,
        placements=places,
        events=game.events,
        frames=frames,
        metrics=dict(
            turns=game.tick, finish_reason=game.finish_reason, winner_team_ids=winners, is_tie=len(winners) > 1
        ),
    )
    if len(set(places.values())) < len(scores):
        result["tie_resolution"] = "explicit_tie"
    return result


if __name__ == "__main__":
    if "AGP_OUTPUT_LIMIT_BYTES" in os.environ:
        raise RuntimeError("Winter games require a worker with isolated player processes")
    print(json.dumps(run(), ensure_ascii=False, separators=(",", ":")))
