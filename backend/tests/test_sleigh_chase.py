"""Game contract, simultaneous actions and the actual Python examples."""

import gc
import importlib.util
import json
from pathlib import Path
import random
import re

import pytest

from game_catalog.infrastructure.manifest_loader import load_game_manifest

ROOT = Path(__file__).resolve().parents[2] / "games" / "sleigh_chase"
spec = importlib.util.spec_from_file_location("chase", ROOT / "engine.py")
chase = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chase)


@pytest.fixture
def game():
    match = chase.Match([dict(team_id=t) for t in "AB"], 1)
    # Isolate single-turn interactions from collecting the first snowball.
    for gun in match.players[1::3]:
        gun["ammo"] = 1
    return match


def step(game, e="stay", g="stay", s="stay", other="stay", fire="stay", build="stay"):
    game.step([e, g, s, other, fire, build])


@pytest.mark.parametrize("side", [0, 1])
def test_gift_expires_after_fifteen_moves_on_either_bank(game, side):
    game.ice = (2, 9)
    game.players[3 * side]["pos"] = (2, chase.BANKS[side][2])
    assert game.gift_turns_left == 0
    commands = ["stay"] * 6
    commands[3 * side] = "up"
    game.step(commands)
    assert game.carrier == side
    for remaining in range(15, 0, -1):
        frame = game.snapshot()
        assert frame["gift_turn_limit"] == 15
        assert frame["gift_turns_left"] == remaining
        for p in game.players:
            assert game.turn_data(p)[1]["gift_turns_left"] == remaining
        assert game.view(side)[1]["gift_turns_left"] == remaining
        step(game)
    assert game.tick == 16 and game.gift_turns_left == 0
    assert game.ice in chase.CHANNEL and game.carrier is game.drop is None
    assert [e["kind"] for e in game.effects] == ["expire", "landing"]
    assert game.effects[0]["side"] == side
    assert game.effects[0]["end"] == game.players[3 * side]["pos"]
    assert list(game.scores().values()) == [1 - side, side]
    assert not any(t["broken"] for t in game.teams)


@pytest.mark.parametrize("last_action", ["deliver", "hit", "expire"])
def test_gift_deadline_on_final_turn(game, last_action):
    game.tick = chase.LIMIT - 1
    game.carrier = 0
    game.carry_age = chase.GIFT_TURN_LIMIT - 1
    game.players[0]["pos"] = (10, 14)
    game.teams[0]["pickups"] = 1
    step(game, e="down" if last_action == "deliver" else "stay",
         fire="shoot" if last_action == "hit" else "stay")
    assert game.finished and game.snapshot()["ice"] is None and game.gift_turns_left == 0
    assert [e["kind"] for e in game.effects] == ["shot" if last_action == "hit" else last_action]
    assert game.drop == ((10, 14) if last_action == "hit" else None)
    assert game.scores() == {"A": 11 if last_action == "deliver" else 1, "B": int(last_action == "hit")}


def test_last_turn_drop_pauses_deadline_and_recovery_gets_full_time(game):
    game.carrier = 0
    game.carry_age = 14
    game.players[0]["pos"] = (10, 14)
    game.teams[0]["pickups"] = 1
    step(game, fire="shoot")
    assert game.drop == (10, 14) and game.gift_turns_left == 0
    for _ in range(16):
        step(game)
    assert game.drop == (10, 14)
    game.forecast[game.tick] = game.forecast[0]
    step(game, e="up")
    assert game.carrier == 0 and game.gift_turns_left == 15
    assert game.teams[0]["pickups"] == 1
    for _ in range(14):
        step(game)
    assert game.gift_turns_left == 1
    game.forecast[game.tick] = game.forecast[0]
    step(game, e="down")
    assert [e["kind"] for e in game.effects] == ["deliver", "landing"]
    assert game.scores() == {"A": 11, "B": 1}


def test_rehearsal_counts_expired_gifts(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    from sleigh_rehearsal import check_frames

    game = chase.Match([dict(team_id=t) for t in "AB"], 1)
    game.players[0]["pos"] = (game.ice[0], chase.BANKS[0][game.ice[0]])
    frames = []
    while True:
        frames.append(dict(tick=game.tick, phase="finished" if game.finished else "running",
                           frame=game.snapshot()))
        if game.finished:
            break
        step(game, e="up" if not game.tick else "stay")
    assert frames[16]["frame"]["effects"][0]["kind"] == "expire"
    check_frames(frames)


def test_maps_and_bank_perspective(game):
    for seed in range(80):
        river, trees = chase.starting_map(random.Random(seed))
        assert river == [9] * 10 + [8] + [7] * 10
        assert len(trees) == len(set(trees)) == 8
        for x, y in trees:
            assert (20 - x, 16 - y) in trees
            assert river[x] == (7 if y > 8 else 9)
            assert all((u, y) not in trees for u in (x - 1, x + 1))
    for side in [0, 1]:
        field, state = game.view(side)
        assert len(field) == 21 and all(len(col) == 17 for col in field)
        assert state["us"]["elf"]["pos"] == (10, 15)
        assert field[10][15] == "E" and field[10][1] == "e"
        for x, y in state["sleigh"]:
            assert field[x][y] == "~" and field[x][state["bank"][x]] != "~"
        state["us"]["elf"]["pos"] = (0, 0)
        assert game.view(side)[1]["us"]["elf"]["pos"] == (10, 15)


def test_gift_pairs_balance_every_prefix_and_keep_the_bend_neutral():
    openings, orders = set(), set()
    repeats_side = False
    for seed in range(32):
        teams = [dict(team_id=t) for t in "AB"]
        match = chase.Match(teams, seed)
        mirror = chase.Match(teams[::-1], seed)
        sequence = []
        for tick in range(0, chase.LIMIT, 3):
            match.tick = mirror.tick = tick
            q = match.next_landing() if tick else match.ice
            assert q == (mirror.next_landing() if tick else mirror.ice)
            assert q in chase.CHANNEL
            x = q[0]
            distances = [
                abs(chase.point((x, bank[x]), i)[1] - chase.BASE)
                for i, bank in enumerate(chase.BANKS)
            ]
            if not tick:
                openings.add(x)
            if x == chase.MID_X:
                assert distances == [5, 5]
                continue
            assert sorted(distances) == [5, 7]
            sequence.append(distances.index(5))
            if len(sequence) % 2 == 0:
                assert sorted(sequence[-2:]) == [0, 1]
                orders.add(tuple(sequence[-2:]))
            assert abs(sequence.count(0) - sequence.count(1)) <= 1
        repeats_side |= any(a == b for a, b in zip(sequence, sequence[1:]))
    assert min(openings) < chase.MID_X < max(openings)
    assert chase.MID_X in openings and orders == {(0, 1), (1, 0)} and repeats_side


@pytest.mark.parametrize("destroyed", [True, False])
def test_first_replacement_reaches_other_bank_after_delivery_or_destruction(destroyed):
    match = chase.Match([dict(team_id=t) for t in "AB"], 2000)
    assert match.ice == (2, 9)
    # The sleigh is still on the same reach. Reading the board, waiting and
    # recovering this parcel must not advance the pair.
    for _ in range(3):
        match.snapshot()
        match.board(match.players[0])
        step(match)
    assert match.center() < chase.MID_X and match.ice == (2, 9)
    match.drop = (10, 14)
    if destroyed:
        match.players[4]["ammo"] = 1
        step(match, fire="shoot")
        assert match.effects[0]["impact"] == "gift"
    else:
        step(match, e="up")
        assert match.effects == [dict(kind="recover", side=0, end=(10, 14))]
        step(match, e="down")
        assert match.effects[0]["kind"] == "deliver"
    assert match.center() < chase.MID_X < match.ice[0]
    assert match.effects[-1] == dict(kind="landing", start=match.sleigh()[1], end=match.ice)
    for side in (0, 1):
        x, y = chase.point(match.ice, side)
        assert match.board(match.players[3 * side])[x][y] == "P"


def test_one_gift_and_tie_priority(game):
    for turn in range(2):
        x = game.ice[0]
        game.players[0]["pos"] = (x, chase.BANKS[0][x])
        game.players[3]["pos"] = (x, chase.BANKS[1][x])
        expected = game.priority
        step(game, e="up", other="up")
        assert game.carrier == expected and game.priority != expected
        assert sum(game.scores().values()) == turn * 11 + 1
        assert game.effects == [
            dict(kind="pickup", side=expected, slot="p1", end=game.ice, points=1)
        ]
        assert game.teams[expected]["pickups"] == 1
        assert game.teams[1 - expected]["pickups"] == turn
        game.players[3 * expected]["pos"] = chase.point((x, 15), expected)
        step(game)
        assert game.carrier is None
    assert game.scores() == {"A": 11, "B": 11}


def test_ice_bonus_survives_hit_and_does_not_repeat_on_snow_or_while_holding(game):
    game.ice = (10, 8)
    game.players[0]["pos"] = (10, 10)
    game.forecast = [game.forecast[0].copy() for _ in game.forecast]
    start = game.snapshot()
    step(game, e="up")
    assert game.scores() == {"A": 1, "B": 0}
    assert start["teams"][0]["pickups"] == 0
    assert game.view(0)[1]["us"]["pickups"] == game.view(1)[1]["enemy"]["pickups"] == 1
    step(game, fire="shoot")
    assert game.drop == (10, 10) and game.scores() == {"A": 1, "B": 1}
    for _ in range(7):  # Two frozen turns and five steps back to the dropped gift.
        step(game, e="up")
    assert game.carrier == 0 and game.effects == [dict(kind="recover", side=0, end=(10, 10))]
    for _ in range(10):
        step(game)
        assert game.scores() == {"A": 1, "B": 1}
    for _ in range(5):
        step(game, e="down")
    assert game.scores() == {"A": 11, "B": 1}
    assert game.teams[0]["pickups"] == game.teams[0]["gifts"] == 1


def test_broken_gift_keeps_its_point_and_the_next_gift_has_a_new_one(game):
    game.ice = (10, 8)
    game.players[3]["pos"] = (10, 6)
    step(game, other="up")
    step(game, g="shoot")
    step(game, g="load")
    for _ in range(3):
        step(game)
    step(game, g="shoot")
    assert game.scores() == {"A": 3, "B": 1}
    assert game.drop is None and game.carrier is None
    x = game.ice[0]
    game.players[3]["pos"] = (x, chase.BANKS[1][x])
    step(game, other="up")
    assert game.scores() == {"A": 3, "B": 2}
    assert game.teams[1]["pickups"] == 2 and game.teams[1]["gifts"] == 0


def test_drop_then_destroy_or_recover(game):
    game.carrier = 0
    game.players[0]["pos"] = (9, 11)
    step(game, fire="shoot_left")
    assert game.drop == (9, 11) and game.carrier is None
    assert game.scores() == {"A": 0, "B": 1}
    for action in ("load", "shoot_left"):
        step(game, e="up", fire=action)
        assert game.players[0]["pos"] == (10, 15)
    for action in ("left", "up"):
        step(game, e=action, fire="shoot_left")
    assert game.drop == (9, 11)
    step(game, fire="shoot_left")
    assert game.drop is None and game.effects[0]["impact"] == "gift"
    assert game.scores()["B"] == 3
    assert game.effects[0]["points"] == 2
    assert game.view(1)[1]["us"]["broken"] == game.view(0)[1]["enemy"]["broken"] == 1
    game.drop = (9, 12)
    step(game, e="up")
    assert game.carrier is None
    step(game, e="up")
    assert game.carrier == 0 and game.drop is None
    assert not game.scores()["A"]


def test_shield_gift_with_body(game):
    game.drop = (9, 11)
    game.players[2]["pos"] = game.drop
    step(game, fire="shoot_left")
    assert game.drop == (9, 11) and game.players[2]["stun"] == 2
    assert game.scores()["B"] == 1


@pytest.mark.parametrize("x, start_y, outcome", [(2, 10, "miss"), (18, 8, "hit")])
def test_second_shot_after_a_dodge_depends_on_distance_to_base(game, x, start_y, outcome):
    game.carrier = 0
    game.trees = []
    elf, enemy = game.players[0], game.players[4]
    elf["pos"], enemy["pos"] = (x, start_y), (x, 0)
    step(game, e="left", fire="shoot")
    assert game.effects[0]["impact"] == "miss" and game.carrier == 0
    for turn in range(4):
        assert "shoot_left" not in game.turn_data(enemy)[1]["actions"]
        step(game, e="down", fire="load" if not turn else "stay")
    assert "shoot_left" in game.turn_data(enemy)[1]["actions"]
    step(game, e="down", fire="shoot_left")
    shot = next(ev for ev in game.effects if ev["kind"] == "shot")
    assert shot["impact"] == outcome
    if outcome == "hit":
        assert game.drop == (x - 1, start_y + 5) and elf["stun"] == 2
    else:
        assert game.teams[0]["delivered"] == [x - 1] and not elf["stun"]


@pytest.mark.parametrize("hit, expected", [(None, 10), (5, 11), (7, 13), (9, 15)])
def test_freeze_keeps_partial_load_and_delays_only_shooting(hit, expected):
    match = chase.Match([dict(team_id=t) for t in "AB"], 2000)
    match.trees = []
    for w in match.forecast:
        w["kind"] = "calm"
    ours = {1: "load", 5: "shoot_left", 6: "load", expected: "shoot"}
    theirs = {1: "load", hit: "shoot"}
    for turn in range(1, expected + 1):
        available = match.turn_data(match.players[1])[1]["actions"]
        assert ("shoot" in available) == (turn in (5, expected))
        assert match.turn_data(match.players[3])[1]["enemy_ready"] == ("shoot" in available)
        step(match, g=ours.get(turn, "stay"), fire=theirs.get(turn, "stay"))
        if turn == hit:
            assert match.players[1]["stun"] == 5
        if turn == 9:
            assert match.players[1]["ammo"] == 1
    assert match.players[1]["ammo"] == 0 and match.effects[0]["kind"] == "shot"


def test_elf_safe_delivery_on_hit(game):
    game.players[0]["pos"] = (9, 14)
    game.carrier = 0
    step(game, e="down", fire="shoot_left")
    assert game.scores() == {"A": 10, "B": 0}
    assert game.effects[0] == dict(kind="deliver", side=0, end=(9, 15), slot="p1", points=10)
    assert game.effects[1]["impact"] == "miss" and not game.players[0]["stun"]
    assert not game.drop and game.carrier is None


@pytest.mark.parametrize("side", [0, 1])
def test_delivery_columns_are_per_team_and_per_match(game, side):
    elf = game.players[3 * side]
    team = game.teams[side]
    start = game.snapshot()

    def move(cmd):
        commands = ["stay"] * 6
        commands[3 * side] = cmd
        game.step(commands)
        return chase.point(elf["pos"], side)

    game.carrier = side
    elf["pos"] = chase.point((9, 14), side)
    assert move("down") == (9, 15)
    assert team["gifts"] == 1 and team["delivered"] == [9]
    assert start["teams"][side]["delivered"] == []
    first = game.snapshot()
    view = game.view(side)[1]
    assert view["free_base"] == [x for x in range(chase.WIDTH) if x != 9]
    assert 9 in game.view(1 - side)[1]["free_base"]
    assert game.view(1 - side)[1]["enemy"]["delivered"] == [9]
    view["us"]["delivered"].clear()
    view["free_base"].append(9)
    assert team["delivered"] == [9]
    # With empty hands the whole safe strip is still passable.
    assert move("right") == (10, 15)
    assert move("left") == (9, 15)
    assert move("up") == (9, 14)
    game.carrier = side
    assert "down" not in game.steps(elf)
    assert move("down") == (9, 14)
    assert game.carrier == side and not game.effects
    assert game.scores()[team["id"]] == 10
    assert move("right") == (10, 14)
    assert move("down") == (10, 15)
    assert game.scores()[team["id"]] == 20
    assert team["delivered"] == [9, 10] and team["gifts"] == 2
    assert first["teams"][side]["delivered"] == [9]
    assert [e["kind"] for e in game.effects] == ["deliver", "landing"]
    assert game.carrier is None


@pytest.mark.parametrize("side", [0, 1])
def test_gust_stops_at_filled_base_and_courier_remains_vulnerable(game, side):
    game.trees = []
    elf = game.players[3 * side]
    game.teams[side].update(delivered=[10], gifts=1)
    game.carrier = side
    elf["pos"] = chase.point((10, 13), side)
    game.forecast[0].update(kind="wind", gust=True, wind="up" if side else "down")
    assert game.steps(elf)["down"] == chase.point((10, 14), side)
    commands = ["stay"] * 6
    commands[3 * side] = "down"
    commands[3 * (1 - side) + 1] = "shoot"
    game.step(commands)
    assert game.drop == chase.point((10, 14), side)
    assert game.carrier is None and elf["stun"] == 2
    assert chase.point(elf["pos"], side) == (10, 15)
    assert game.teams[side]["delivered"] == [10]
    assert game.effects[0]["impact"] == "hit"


@pytest.mark.parametrize("side", [0, 1])
def test_elf_and_snowman_walk_in_four_directions(game, side):
    elf, _, builder = game.players[3 * side : 3 * side + 3]
    game.trees = []
    elf["pos"] = chase.point((10, 13), side)
    builder["pos"] = chase.point((6, 13), side)
    straight = {"up", "down", "left", "right"}
    diagonal = {"up_left", "up_right", "down_left", "down_right"}
    assert chase.COMMANDS["elf"] == straight | {"stay"}
    assert game.steps(elf).keys() == straight
    assert not chase.COMMANDS["snowman"] & diagonal
    assert game.steps(builder).keys() == straight
    for cmd in sorted(diagonal):
        commands = ["stay"] * 6
        commands[3 * side] = commands[3 * side + 2] = cmd
        game.step(commands)
        assert elf["pos"] == chase.point((10, 13), side)
        assert builder["pos"] == chase.point((6, 13), side)
    for cmd, pos in [("up", (6, 12)), ("left", (5, 12)), ("down", (5, 13)), ("right", (6, 13))]:
        commands[3 * side] = "stay"
        commands[3 * side + 2] = cmd
        game.step(commands)
        assert builder["pos"] == chase.point(pos, side)
    game.trees.append(chase.point((6, 12), side))
    assert game.steps(builder).keys() == straight - {"up"}


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize(("cmd", "dx"), [("build_left", -1), ("build_right", 1)])
def test_snowman_can_build_to_the_side_but_must_line_up_before_pushing(game, side, cmd, dx):
    game.trees = []
    builder = game.players[3 * side + 2]
    builder["pos"] = chase.point((6, 15), side)
    commands = ["stay"] * 6
    for action in (cmd, "push"):
        commands[3 * side + 2] = action
        game.step(commands)
        (wall,) = game.teams[side]["walls"]
        assert builder["pos"] == chase.point((6, 15), side)
        assert (wall["x"], wall["y"]) == chase.point((6 + dx, 14), side)
    commands[3 * side + 2] = "left" if dx < 0 else "right"
    game.step(commands)
    commands[3 * side + 2] = "push"
    game.step(commands)
    assert builder["pos"] == chase.point((6 + dx, 14), side)
    assert (wall["x"], wall["y"]) == chase.point((6 + dx, 13), side)


def test_movement_conflict_and_no_crossing(game):
    game.players[2]["pos"] = (8, 15)
    step(game, e="left", s="right")
    assert game.players[0]["pos"] == (9, 15) and game.players[2]["pos"] == (8, 15)
    step(game, e="left", s="right")
    assert game.players[0]["pos"] == (8, 15) and game.players[2]["pos"] == (9, 15)
    game.ice = (4, 9)
    game.players[0]["pos"] = (10, 10)
    step(game, e="up")
    assert game.players[0]["pos"] == (10, 10)


def test_jump_cancellation_and_simultaneous_hits(game):
    game.trees = []
    for p in game.players[1::3]:
        p["pos"] = (7, p["pos"][1])
    step(game, g="jump 14", fire="shoot")
    assert game.players[1]["stun"] == 5 and game.players[1]["jump"] is None
    assert game.players[1]["pos"] == (10, 16)
    step(game, g="jump 7", fire="load")
    assert game.players[1]["remaining"] == 1 and game.players[1]["stun"] == 4
    step(game, g="shoot")
    assert game.players[1]["pos"] == (7, 16) and not game.effects
    for left in (2, 1, 0):
        step(game, g="shoot")
        assert game.players[1]["stun"] == left and game.players[1]["ammo"] == 1
        assert not game.effects
    step(game, g="shoot", fire="shoot")
    assert game.scores() == {"A": 1, "B": 2}
    assert all(p["stun"] == 5 and p["ammo"] == 0 for p in game.players[1::3])


def test_wall_resources_and_same_turn_interception(game):
    t = game.teams[0]
    game.players[2]["pos"] = (9, 14)
    step(game, s="build", fire="shoot_left")
    assert t["walls"] == [dict(id=1, x=9, y=13, hp=1)] and t["snow"] == 8
    step(game, s="repair 1")
    assert t["snow"] == 3 and t["walls"][0]["hp"] == 2
    step(game, s="repair 1")
    assert t["snow"] == 3
    step(game, s="push")
    assert t["snow"] == 2 and t["walls"][0]["y"] == 12
    for _ in range(20):
        step(game, s="collect")
    assert t["snow"] == 16
    step(game, s="build_left")
    step(game, s="build_right")
    assert t["snow"] == 8 and len(t["walls"]) == 2
    game.players[4]["ammo"] = 2
    step(game, fire="shoot_left")
    assert len(t["walls"]) == 2 and t["walls"][0]["hp"] == 1
    step(game, fire="shoot_left")
    assert t["walls"] == [dict(id=2, x=8, y=12, hp=2)]


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("dx, dy", [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y])
def test_carrier_protection_in_all_eight_cells_on_both_banks(game, side, dx, dy):
    game.trees = []
    elf = game.players[3 * side]
    elf["pos"] = chase.point((10, 12), side)
    game.carrier = side
    u, v = chase.point((10 + dx, 12 + dy), side)
    block = dict(id=1, x=u, y=v, hp=2)
    game.teams[side]["walls"] = [block]
    before = game.scores()
    step(game, g="shoot" if side else "stay", fire="stay" if side else "shoot")
    (shot,) = game.effects
    assert shot["impact"] == "wall" and shot["end"] == (u, v)
    assert shot["x"] == 10 and shot["hp_before"] == 2 and block["hp"] == 1
    assert not {"target_slot", "points", "role"}.intersection(shot)
    assert game.scores() == before and not elf["stun"] and game.carrier == side
    assert elf["pos"] == chase.point((10, 12), side) and game.drop is None
    if (dx, dy) == (0, -1):  # Already in the line of fire.
        assert "protected" not in shot
    else:
        assert shot["protected"] == elf["pos"]
        assert game.snapshot()["replay_hold_ms"] == 1750 - chase.FRAME_MS


@pytest.mark.parametrize("weather", ["calm", "thaw"])
def test_one_block_per_shot_lower_number_first_even_after_rebuild(game, weather):
    game.trees = []
    game.forecast[0]["kind"] = weather
    game.players[0]["pos"] = (10, 12)
    game.carrier = 0
    game.players[4]["ammo"] = 2
    second = dict(id=2, x=9, y=12, hp=2)
    first = dict(id=1, x=11, y=13, hp=2)
    walls = game.teams[0]["walls"] = [second, first]
    step(game, fire="shoot")
    assert game.effects[0]["wall_id"] == 1 and second["hp"] == 2
    assert (first in walls) == (weather == "calm")
    step(game, fire="shoot")
    assert game.effects[0]["wall_id"] == (1 if weather == "calm" else 2)
    assert walls == [second] and second["hp"] == (2 if weather == "calm" else 1)
    assert game.carrier == 0 and not game.teams[1]["hits"]


@pytest.mark.parametrize("action", ["build", "push", "repair 1", "remove"])
def test_interception_uses_positions_after_walk_and_construction(game, action):
    game.trees = []
    game.carrier = 0
    game.players[0]["pos"] = (10, 10)
    game.players[2]["pos"] = (9, 14 if action == "push" else 13)
    walls = game.teams[0]["walls"]
    if action != "build":
        walls.append(
            dict(id=1, x=9, y=game.players[2]["pos"][1] - 1, hp=1 if action == "repair 1" else 2)
        )
    step(game, e="down", s=action, fire="shoot")
    if action == "remove":
        assert not walls and game.drop == (10, 11)
    else:
        assert walls == [dict(id=1, x=9, y=12, hp=1)]
        assert game.effects[0]["protected"] == (10, 11)


@pytest.mark.parametrize("target", ["elf", "snowman", "drop", "miss", "distant", "tree", "wall"])
def test_zone_only_intercepts_a_real_hit_on_the_carrier(game, target):
    game.trees = [(10, 10)] if target == "tree" else []
    wall = dict(id=1, x=9, y=12, hp=2)
    game.teams[0]["walls"] = [wall]
    if target == "drop":
        game.drop = (10, 12)
    elif target == "snowman":
        game.players[2]["pos"] = (10, 12)
        game.players[0]["pos"] = (9, 11)
        game.carrier = 0
    elif target == "miss":
        game.players[0]["pos"] = (9, 11)
        game.players[1]["pos"] = (13, 16)
        game.carrier = 0
    else:
        game.players[0]["pos"] = (10, 14 if target == "distant" else 12)
        game.carrier = None if target == "elf" else 0
        if target == "wall":
            game.teams[0]["walls"].append(dict(id=2, x=10, y=10, hp=2))
    step(game, fire="shoot")
    shot = game.effects[0]
    assert "protected" not in shot and wall["hp"] == 2
    expected = {"drop": "gift", "elf": "hit", "snowman": "hit", "distant": "hit"}
    assert shot["impact"] == expected.get(target, target)


def test_shelter_on_forced_return_and_no_charge_for_a_delivery(game):
    game.trees = []
    game.carrier = 0
    game.players[0]["pos"] = (9, 9)
    game.players[4]["ammo"] = 2
    wall = dict(id=1, x=8, y=11, hp=2)
    game.teams[0]["walls"] = [wall]
    step(game, fire="shoot_left")
    assert game.effects[0]["protected"] == (9, 10) and wall["hp"] == 1
    game.players[0]["pos"] = (9, 14)
    wall["y"] = 14
    step(game, e="down", fire="shoot_left")
    assert game.teams[0]["delivered"] == [9] and game.teams[0]["walls"] == [wall]
    assert all("protected" not in e for e in game.effects)


def test_last_point_of_cover_then_unprotected_second_shot(game):
    game.trees = []
    game.carrier = 0
    game.players[0]["pos"] = (10, 12)
    game.teams[0]["walls"] = [dict(id=1, x=9, y=12, hp=1)]
    game.players[4]["ammo"] = 2
    step(game, g="shoot_left", fire="shoot")
    saved = game.snapshot()
    assert not saved["teams"][0]["walls"] and saved["carrier"] == 0
    assert saved["effects"][1]["protected"] == (10, 12)
    assert saved["replay_hold_ms"] == 2000
    step(game, fire="shoot")
    assert game.drop == (10, 12) and game.players[0]["stun"] == 2
    assert game.teams[1]["hits"] == 1 and game.players[4]["ammo"] == 0
    assert saved["effects"][1]["hp_before"] == 1 and saved["players"][0]["stun"] == 0


@pytest.mark.parametrize("start, final, safe", [(10, 12, True), (11, 13, False)])
def test_wind_checks_cover_only_at_the_final_cell(game, start, final, safe):
    game.trees = []
    game.forecast[0].update(kind="wind", gust=True, wind="down")
    game.carrier = 0
    game.players[0]["pos"] = (10, start)
    game.teams[0]["walls"] = [dict(id=1, x=9, y=11, hp=2)]
    step(game, e="down", fire="shoot")
    assert ("protected" in game.effects[0]) == safe
    assert (game.players[0]["pos"] if safe else game.drop) == (10, final)


def test_a_drop_is_still_on_the_ground_at_impact(game):
    game.trees = []
    game.drop = (10, 12)
    game.players[0]["pos"] = (10, 11)
    game.teams[0]["walls"] = [dict(id=1, x=9, y=12, hp=2)]
    step(game, e="down", fire="shoot")
    assert game.effects[0]["role"] == "elf" and game.carrier is None
    assert game.drop == (10, 12) and game.teams[0]["walls"][0]["hp"] == 2


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("offset", [(-1, 0), (1, 0), (0, 1)])
def test_snowman_intercepts_after_both_walk_and_only_once(game, side, offset):
    game.trees = []
    game.carrier = side
    team, enemy = game.teams[side], game.teams[1 - side]
    elf, _, builder = game.players[3 * side : 3 * side + 3]
    shooter = game.players[3 * (1 - side) + 1]
    shooter["ammo"] = 2
    for weather in game.forecast:
        weather.update(kind="calm", gust=False)
    dx, dy = offset
    elf["pos"] = chase.point((10, 11), side)
    builder["pos"] = chase.point((10 + dx, 11 + dy), side)
    commands = ["stay"] * 6
    commands[3 * side] = commands[3 * side + 2] = "down"
    commands[3 * (1 - side) + 1] = "shoot"
    game.step(commands)
    (shot,) = game.effects
    assert shot["impact"] == "hit" and shot["role"] == "snowman"
    assert shot["target_slot"] == builder["slot"]
    assert shot["end"] == chase.point((10 + dx, 12 + dy), side)
    assert shot["protected"] == elf["pos"] == chase.point((10, 12), side)
    assert shot["x"] == 10 and "wall_id" not in shot
    assert game.snapshot()["snowman_cover"] and game.snapshot()["replay_hold_ms"] == 1750 - chase.FRAME_MS
    assert team["snow"] == 16 and game.drop is None and game.carrier == side
    assert enemy["hits"] == shot["points"] == 1 and not elf["stun"]
    assert builder["pos"] == chase.point((7, 15), side) and builder["stun"] == 2
    commands[3 * side + 2] = "up"
    game.step(commands)
    assert game.drop == chase.point((10, 13), side) and game.carrier is None
    assert game.effects[0]["role"] == "elf" and "protected" not in game.effects[0]
    assert enemy["hits"] == 2 and builder["stun"] == 1 and not shooter["ammo"]
    game.step(commands)
    assert builder["pos"] == chase.point((7, 15), side) and not builder["stun"]


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("case", ["diagonal", "base", "frozen", "no_parcel", "loose", "moves_away"])
def test_snowman_cannot_intercept_outside_four_active_neighbours(game, side, case):
    game.trees = []
    game.carrier = None if case in ("no_parcel", "loose") else side
    elf, _, builder = game.players[3 * side : 3 * side + 3]
    elf["pos"] = chase.point((10, 14), side)
    if case == "loose":
        game.drop = elf["pos"]
        elf["pos"] = chase.point((9, 13), side)
    builder["pos"] = chase.point({"diagonal": (11, 13), "base": (10, 15)}.get(case, (11, 14)), side)
    builder["stun"] = int(case == "frozen")
    commands = ["stay"] * 6
    commands[3 * (1 - side) + 1] = "shoot"
    if case == "moves_away":
        commands[3 * side + 2] = "right"
    game.step(commands)
    shot = game.effects[0]
    assert "protected" not in shot and not builder["stun"]
    if case == "loose":
        assert shot["impact"] == "gift" and shot["points"] == 2
    else:
        assert shot["role"] == "elf" and elf["stun"] == 2
        assert (game.drop is None) == (case == "no_parcel")


def test_wall_then_body_then_delivery(game):
    game.trees = []
    game.carrier = 0
    game.players[0]["pos"] = (10, 11)
    game.players[2]["pos"] = (11, 11)
    game.players[4]["ammo"] = 2
    wall = dict(id=1, x=9, y=11, hp=2)
    game.teams[0]["walls"] = [wall]
    step(game, e="down", s="down", fire="shoot")
    assert game.effects[0]["wall_id"] == 1 and wall["hp"] == 1
    assert not game.players[2]["stun"] and not game.teams[1]["hits"]
    step(game, e="down", s="down", fire="shoot")
    assert game.effects[0]["role"] == "snowman" and game.effects[0]["protected"] == (10, 13)
    assert wall["hp"] == 1 and game.players[2]["stun"] == 2
    step(game, e="down")
    step(game, e="down")
    assert game.scores() == {"A": 10, "B": 1}


def test_builder_can_step_off_base_to_protect_but_not_while_safe(game):
    game.trees = []
    game.carrier = 0
    game.players[0]["pos"] = (10, 14)
    game.players[2]["pos"] = (9, 15)
    step(game, s="up", fire="shoot")
    assert game.effects[0]["end"] == (9, 14) and game.effects[0]["protected"] == (10, 14)
    assert game.players[2]["stun"] == 2 and game.carrier == 0


@pytest.mark.parametrize("first", ["tree", "snowman", "wall"])
def test_direct_obstacles_precede_both_protectors(game, first):
    game.trees = [(10, 10)] if first == "tree" else []
    game.carrier = 0
    game.players[0]["pos"] = (10, 12)
    game.players[2]["pos"] = (10, 11) if first == "snowman" else (11, 12)
    near = dict(id=1, x=9, y=12, hp=2)
    game.teams[0]["walls"] = [near]
    if first == "wall":
        game.teams[0]["walls"].append(dict(id=2, x=10, y=10, hp=2))
    step(game, fire="shoot")
    shot = game.effects[0]
    assert "protected" not in shot and near["hp"] == 2
    assert shot.get("role", shot["impact"]) == first
    assert game.carrier == 0 and not game.players[0]["stun"]


def test_snowman_protection_does_not_change_old_recordings_or_bot_protocol(game):
    game.trees = []
    game.players[0]["pos"], game.players[2]["pos"] = (10, 13), (11, 13)
    game.carrier = 0
    visible = [game.turn_data(p) for p in game.players]
    game.snowman_cover = False
    assert visible == [game.turn_data(p) for p in game.players]
    step(game, fire="shoot")
    assert game.drop == (10, 13) and not game.snapshot()["snowman_cover"]


def test_demo_elf_and_gunner_distinguish_cover_from_an_open_lane():
    code = {
        f"p{i}": (ROOT / "examples" / f"{role}.py").read_text()
        for i, role in enumerate(chase.ROLES, 1)
    }
    for behind_cover in (True, False):
        m = chase.Match([dict(team_id=t, codes_by_slot=code) for t in "AB"], 0)
        m.trees = []
        m.carrier = 0
        m.players[0]["pos"] = (10, 11)
        m.players[2]["pos"] = (6, 12)
        m.players[4]["ammo"] = 1
        if behind_cover:
            m.teams[0]["walls"] = [dict(id=1, x=9, y=12, hp=2)]
        actions = m.actions()
        assert not m.events
        assert (actions[0] == "down") == behind_cover
        assert actions[4] == ("jump 6" if behind_cover else "shoot")
        m.players[4]["ammo"] = 2
        assert m.actions()[4] == "shoot"


@pytest.mark.parametrize("folder", [ROOT / "examples", ROOT.parents[1] / "docs/sleigh_starters"])
def test_builder_waits_until_courier_leaves_then_pushes(folder):
    code = (folder / "snowman.py").read_text()
    m = chase.Match([dict(team_id="A", codes_by_slot={"p3": code}), dict(team_id="B")], 0)
    m.teams[0].update(snow=12, walls=[dict(id=1, x=9, y=12, hp=2)])
    m.players[0]["pos"] = (9, 11)
    m.players[2]["pos"] = (9, 13)
    assert m.actions()[2] == "collect"
    step(m, e="left", s="collect")
    assert m.actions()[2] == "push"
    step(m, s="push")
    assert m.teams[0]["walls"][0]["y"] == 11 and m.actions()[2] == "down"
    assert not m.events


def test_template_demo_and_slot_order():
    m = load_game_manifest(ROOT / "manifest.yaml")
    assert m.match_player_bounds == (2, 2)
    assert all(r.maximum == 1 for r in m.team_play.character_types)
    order = {"p1": "gunner", "p2": "snowman", "p3": "elf"}
    demo = dict(
        team_id="A",
        character_types_by_slot=order,
        codes_by_slot={
            slot: (ROOT / "examples" / (role + ".py")).read_text() for slot, role in order.items()
        },
    )
    starter = dict(
        team_id="B",
        codes_by_slot={s: (ROOT / "templates" / (s + ".py")).read_text() for s in order},
    )
    result = chase.run(dict(participants=[demo, starter], seed=21))
    assert not result["events"]
    assert result == chase.run(dict(participants=[demo, starter], seed=21))
    assert result["metrics"]["turns"] < chase.LIMIT == 300
    assert len(result["frames"]) == result["metrics"]["turns"] + 1
    assert result["metrics"]["finish_reason"] == "gift_target"
    assert result["frames"][-1]["frame"]["teams"][0]["gifts"] == chase.GIFT_TARGET == 7
    assert all(f["phase"] == "running" for f in result["frames"][:-1])
    assert result["frames"][-1]["phase"] == "finished"
    assert all(f["frame"]["turn_limit"] == 300 for f in result["frames"])
    assert all(f["frame"]["gift_target"] == 7 for f in result["frames"])
    assert result["frames"][0]["frame"]["players"][0]["slot"] == "p3"
    assert json.loads(json.dumps(result))["frames"][-1]["frame"]["scores"] == result["scores"]
    for row in result["frames"]:
        f = row["frame"]
        assert len({p["pos"] for p in f["players"]}) == 6
        assert f["carrier"] is None or f["drop"] is None
        for t in f["teams"]:
            assert 0 <= t["snow"] <= 16 and len(t["walls"]) <= 2
            assert (
                f["scores"][t["id"]] == t["pickups"] + 10 * t["gifts"] + t["hits"] + 2 * t["broken"]
            )
        for event in f["effects"]:
            if event["kind"] == "pickup":
                assert event["slot"] == ("p3" if event["side"] == 0 else "p1")
                assert event["points"] == 1


@pytest.mark.parametrize("enabled", [True, False])
def test_timed_calls_restore_collection_even_after_an_interrupted_move(game, enabled):
    bot = game.bots[0]
    if not bot.timed:
        pytest.skip("This platform does not provide a CPU timer")
    original = gc.isenabled()
    try:
        (gc.enable if enabled else gc.disable)()
        assert bot.call(gc.isenabled) is False
        assert gc.isenabled() is enabled
        from arena_bot_runtime import interrupt
        assert bot.call(interrupt) == "stay"
        assert gc.isenabled() is enabled
        assert not bot.disabled and game.events[-1]["type"] == "bot_timeout"
    finally:
        (gc.enable if original else gc.disable)()


def test_bad_program_is_local_to_slot():
    a = dict(team_id="red", codes_by_slot={"p2": "def make_move(*args): return 1 / 0"})
    game = chase.Match([a, dict(team_id="blue")], 0)
    step(game)
    assert game.actions() == ["stay"] * 6
    assert [(e["team_id"], e["slot_key"], e["type"]) for e in game.events] == [
        ("red", "p2", "bot_error")
    ]
    with pytest.raises(ValueError):
        chase.Match(
            [
                dict(a, character_types_by_slot={"p1": "elf", "p2": "elf", "p3": "elf"}),
                dict(team_id="blue"),
            ],
            0,
        )


def test_channel_is_contiguous_and_bend_protects_bank(game):
    assert set(chase.CHANNEL) == {(x, 9) for x in range(11)} | {(10, 8)} | {
        (x, 7) for x in range(10, 21)
    }
    assert all(
        abs(x - u) + abs(y - v) == 1 for (x, y), (u, v) in zip(chase.CHANNEL, chase.CHANNEL[1:])
    )
    for i in range(80):
        game.tick = i
        for side in range(2):
            field, state = game.view(side)
            assert all(field[x][y] == "~" for x, y in state["sleigh"])
            for x, y in enumerate(state["bank"]):
                assert y in (8, 10) and field[x][y - 1] == "~" and field[x][y] != "~"
                if y == 10:
                    assert "T" not in field[x][10:16]
    game.tick = 0
    game.phase = 20
    game.ice = (10, 8)
    game.players[0]["pos"] = (10, 10)
    game.players[3]["pos"] = (10, 6)
    assert game.sleigh() == [(10, 9), (10, 8), (10, 7)]
    step(game, e="up", other="up")
    assert game.carrier in (0, 1)
    assert game.players[3 * game.carrier]["pos"] == (10, 8)
    step(game)
    assert game.players[0]["pos"] == (10, 10) and game.players[3]["pos"] == (10, 6)


@pytest.mark.parametrize("side", [0, 1])
def test_shots_clear_own_trees_and_stop_at_first_enemy_tree(game, side):
    x = 2
    # In the target team's coordinates its forest is at row 12.
    target = 1 - side
    game.trees = [(x, 4), (x, 12)]
    game.players[3 * side + 1]["pos"] = chase.point((x, 16), side)
    elf = game.players[3 * target]
    elf["pos"] = chase.point((x, 13), target)
    game.carrier = target
    commands = ["stay"] * 6
    commands[3 * side + 1] = "shoot"
    game.step(commands)
    assert game.effects[0]["impact"] == "tree"
    assert game.effects[0]["end"] == chase.point((x, 12), target)
    assert game.carrier == target and not elf["stun"]
    step(game, g="load", fire="load")
    for _ in range(3):
        step(game)
    elf["pos"] = chase.point((x, 11), target)
    game.step(commands)
    assert game.effects[0]["impact"] == "hit"
    assert game.drop == chase.point((x, 11), target) and elf["stun"] == 2


def test_tree_blocks_second_shot_at_dropped_gift(game):
    game.trees = [(9, 12)]
    game.drop = (9, 13)
    step(game, fire="shoot_left")
    assert game.effects[0]["end"] == (9, 12)
    assert game.drop == (9, 13) and game.scores() == {"A": 0, "B": 0}


@pytest.mark.parametrize("side", [0, 1])
def test_cover_and_builder_move_together_forward_only(game, side):
    team = game.teams[side]
    game.trees = []
    team["snow"] = 4

    def move(cmd):
        a = ["stay"] * 6
        a[3 * side + 2] = cmd
        game.step(a)
        return game.view(side)

    field, state = move("build")
    assert field[7][14] == "W" and state["us"]["snow"] == 4
    for cmd in ("wall_right 1", "wall_down 1", "wall_left 1", "wall_up 2", "up"):
        field, state = move(cmd)
        assert field[7][14] == "W" and field[7][15] == "S" and team["snow"] == 4
    move("left")
    move("push")
    move("wall_up 1")
    assert team["snow"] == 4
    move("right")
    for j in range(4):
        field, state = move("push" if j % 2 else "wall_up 1")
        assert field[7][13 - j] == "W" and field[7][14 - j] == "S"
        assert state["us"]["snow"] == 3 - j
        assert game.view(1 - side)[0][7][16 - (13 - j)] == "W"
    move("push")
    assert team["snow"] == 0 and state["us"]["walls"] == [dict(id=1, x=7, y=10, hp=2)]
    move("remove")
    assert not team["walls"] and team["snow"] == 0


@pytest.mark.parametrize("side", [0, 1])
def test_safe_base_does_not_shield_gunner(game, side):
    game.trees = []
    for role in (0, 2):
        game.players[3 * side + role]["pos"] = chase.point((10 if role == 0 else 9, 15), side)
    fire = 3 * (1 - side) + 1
    actions = ["stay"] * 6
    actions[fire] = "shoot"
    game.step(actions)
    assert game.effects[0]["role"] == "gunner"
    assert game.players[3 * side + 1]["stun"] == 5
    game.players[fire].update(ammo=1)
    actions[fire] = "shoot_left"
    game.step(actions)
    assert game.effects[0]["impact"] == "miss"
    assert all(not game.players[3 * side + role]["stun"] for role in (0, 2))
    assert game.teams[1 - side]["hits"] == 1


@pytest.mark.parametrize("side", [0, 1])
def test_free_build_and_mirrored_wall_limits(game, side):
    game.trees = [chase.point((7, 13), side)]
    team = game.teams[side]
    team["snow"] = 0

    def move(cmd):
        commands = ["stay"] * 6
        commands[3 * side + 2] = cmd
        game.step(commands)
        return game.view(side)[1]["us"]["walls"][0]

    assert move("build") == dict(id=1, x=7, y=14, hp=2)
    move("build_right")
    assert move("push")["y"] == 14
    team["snow"] = 16
    assert move("push")["y"] == 14 and team["snow"] == 16
    game.trees = []
    for _ in range(8):
        move("push")
    bank = game.view(side)[1]["bank"][7]
    assert move("push")["y"] == bank
    assert team["snow"] == 16 - (14 - bank)


def test_wall_behind_elf_and_tree_cannot_intercept(game):
    game.players[0]["pos"] = (9, 12)
    game.players[2]["pos"] = (9, 15)
    step(game, s="build", fire="shoot_left")
    assert game.effects[0]["impact"] == "hit" and game.teams[0]["walls"][0]["hp"] == 2
    game.trees = [(9, 13)]
    game.players[4].update(ammo=1)
    step(game, fire="shoot_left")
    assert game.effects[0]["impact"] == "tree" and game.teams[0]["walls"][0]["hp"] == 2


def test_gift_stays_on_ice_while_sleigh_passes(game):
    initial = game.snapshot()["ice"]
    assert initial in chase.CHANNEL
    for _ in range(10):
        step(game)
        assert game.snapshot()["ice"] == initial
    assert game.view(1)[1]["ice"] == chase.point(initial, 1)
    x = game.center()
    assert x != initial[0]
    game.players[0]["pos"] = (x, chase.BANKS[0][x])
    step(game)
    assert game.carrier is None
    x = initial[0]
    game.players[0]["pos"] = (x, chase.BANKS[0][x])
    step(game)
    assert game.carrier is None
    step(game, e="up")
    assert game.players[0]["pos"] == initial
    assert game.carrier == 0 and game.snapshot()["ice"] is None
    step(game, e="down")
    assert game.players[0]["pos"] == (x, chase.BANKS[0][x])
    game.players[0]["pos"] = (x, 14)
    step(game, e="down")
    assert game.snapshot()["ice"] in chase.CHANNEL
    assert game.effects[-1] == dict(
        kind="landing", start=game.sleigh()[1], end=game.snapshot()["ice"]
    )


@pytest.mark.parametrize("side", [0, 1])
def test_ice_is_reserved_for_one_elf_then_return_is_forced(game, side):
    game.ice = (10, 8)
    game.priority = side
    for i in (0, 1):
        game.players[3 * i]["pos"] = (10, chase.BANKS[i][10])
        game.players[3 * i + 2]["pos"] = (9 + 2 * i, chase.BANKS[i][10])
    step(game, e="up", other="up", s="right", build="left")
    assert game.players[side * 3]["pos"] == (10, 8)
    assert game.players[3 * (1 - side)]["pos"] == (10, chase.BANKS[1 - side][10])
    assert len({p["pos"] for p in game.players}) == 6
    step(game, e="up", other="up", s="right", build="left")
    for i in (0, 1):
        assert game.players[3 * i]["pos"] == (10, chase.BANKS[i][10])
        assert game.players[3 * i + 2]["pos"] == (9 + 2 * i, chase.BANKS[i][10])
    assert game.carrier == side and not game.snapshot()["ice"]


@pytest.mark.parametrize("side", [0, 1])
def test_ice_rejects_build_and_push_even_at_bend(game, side):
    game.trees = []
    team = game.teams[side]
    game.ice = (10, 8)
    game.players[3 * side + 2]["pos"] = chase.point((10, 11), side)

    def command(cmd):
        a = ["stay"] * 6
        a[3 * side + 2] = cmd
        game.step(a)

    command("build")
    command("push")
    assert team["snow"] == 8 and game.view(side)[0][10][10] == "W"
    command("remove")
    command("up")
    command("build")
    assert team["snow"] == 8 and not team["walls"]


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("obstacle", ["wall", "tree"])
def test_elf_cannot_pass_through_obstacles_or_cut_corners(game, side, obstacle):
    game.trees = []
    elf = game.players[3 * side]
    elf["pos"] = chase.point((9, 13), side)
    q = chase.point((9, 12), side)
    if obstacle == "tree":
        game.trees.append(q)
    else:
        game.teams[side]["walls"] = [dict(id=1, x=q[0], y=q[1], hp=2)]

    def walk(cmd):
        commands = ["stay"] * 6
        commands[3 * side] = cmd
        game.step(commands)
        return chase.point(elf["pos"], side)

    for cmd in ("up", "up_left", "up_right"):
        assert cmd not in game.steps(elf)
        assert walk(cmd) == (9, 13)
    assert walk("left") == (8, 13)
    assert walk("up_right") == (8, 13)
    assert walk("up") == (8, 12)
    assert walk("up_right") == (8, 12)
    assert walk("up") == (8, 11)
    assert walk("right") == (9, 11)


def test_taking_cover_does_not_require_standing_in_wall(game):
    game.trees = []
    game.players[0]["pos"] = (10, 13)
    game.teams[0]["walls"] = [dict(id=1, x=10, y=12, hp=1)]
    step(game, e="up", fire="shoot")
    assert not game.teams[0]["walls"]
    assert game.players[0]["pos"] == (10, 13) and game.scores()["B"] == 0
    step(game, e="up")
    assert game.players[0]["pos"] == (10, 12)


def test_push_yields_to_elf_and_cannot_bury_drop(game):
    game.players[0]["pos"] = (8, 13)
    step(game, s="build")
    step(game, s="push", e="left")
    assert game.players[0]["pos"] == (7, 13)
    game.drop = (7, 13)
    step(game, e="right", s="push")
    assert game.players[2]["pos"] == (7, 15)
    assert game.teams[0]["snow"] == 16 and game.teams[0]["walls"][0]["y"] == 14
    game.drop = None
    step(game, s="push")
    assert game.players[2]["pos"] == (7, 14)


def test_builder_cannot_block_landings_or_build_over_elf(game):
    game.ice = (9, 9)
    game.players[0]["pos"] = (9, 10)
    game.players[2]["pos"] = (9, 11)
    for cmd in ["stay", "up", "down"]:
        step(game, e=cmd, s="build")
        assert not game.teams[0]["walls"] and game.teams[0]["snow"] == 16


def test_replay_time_and_slots_for_simultaneous_hits(game):
    manifest = load_game_manifest(ROOT / "manifest.yaml")
    assert manifest.team_play.frame_ms == chase.FRAME_MS == 457
    renderer = (ROOT / manifest.renderer_entrypoint).read_text(encoding="utf-8")
    assert f"const frameMs = {chase.FRAME_MS};" in renderer
    practice = (ROOT / "renderer/practice.html").read_text(encoding="utf-8")
    assert f"duration_ms: {chase.FRAME_MS} + match.frame.replay_hold_ms" in practice
    assert not game.snapshot()["replay_hold_ms"]
    step(game, g="shoot", fire="shoot")
    frame = game.snapshot()
    assert frame["replay_hold_ms"] == 2000
    assert [(s["slot"], s["target_slot"], s["impact"]) for s in frame["effects"]] == [
        ("p2", "p2", "hit")
    ] * 2
    assert chase.replay_hold_ms(frame["effects"][:1]) == 1400 - chase.FRAME_MS
    assert chase.replay_hold_ms([dict(kind="shot", impact="miss")]) == 800 - chase.FRAME_MS
    assert chase.replay_hold_ms([dict(kind="pickup", points=1)]) == 680 - chase.FRAME_MS
    delivery = dict(kind="deliver")
    assert chase.replay_hold_ms([delivery]) == 1150
    assert chase.replay_hold_ms([delivery, dict(kind="shot", impact="miss")]) == 1950 - chase.FRAME_MS
    assert chase.replay_hold_ms([delivery, *frame["effects"]]) == 2000


def test_two_load_commands_take_eight_turns_then_two_consecutive_shots():
    m = chase.Match([dict(team_id=t) for t in "AB"], 5)
    gun = m.players[1]
    initial = m.snapshot()
    assert m.turn_data(gun)[1]["ammo"] == 0
    assert not m.turn_data(m.players[3])[1]["enemy_ready"]
    for count in (0, 1):
        actions = m.turn_data(gun)[1]["actions"]
        assert "load" in actions and ("shoot" in actions) == bool(count)
        for i, command in enumerate(("load", "shoot", "jump 2", "load"), 1):
            step(m, g=command)
            assert not m.effects and gun["jump"] is None
            assert gun["ammo"] == count + (i == 4)
            assert gun["packing"] == i % 4
            if i < 4:
                assert m.turn_data(gun)[1]["actions"] == ["stay"]
                assert not m.turn_data(m.players[3])[1]["enemy_ready"]
    assert m.tick == 8 and "load" not in m.turn_data(gun)[1]["actions"]
    assert m.turn_data(m.players[3])[1]["enemy_ready"]
    for left in (1, 0):
        step(m, g="shoot_left")
        assert m.effects[0]["kind"] == "shot" and gun["ammo"] == left
    assert m.tick == 10
    step(m, g="shoot")
    assert not m.effects and gun["ammo"] == 0
    assert initial["players"][1]["ammo"] == initial["players"][1]["packing"] == 0


def test_full_stock_cannot_overflow_and_does_not_spend_on_invalid_shots(game):
    gun = game.players[1]
    gun.update(ammo=2, pos=(0, 16))
    for cmd in ("load", "shoot_left", "load"):
        step(game, g=cmd)
        assert not game.effects and gun["ammo"] == 2 and not gun["packing"]
    step(game, g="jump 4")
    step(game, g="shoot_right")
    assert gun["pos"] == (4, 16) and gun["ammo"] == 2 and not game.effects


def test_second_snowball_can_hit_after_dodge(game):
    game.carrier = 0
    game.players[0]["pos"] = (10, 11)
    game.players[1]["pos"] = (8, 16)  # The first shot misses the cannon too.
    game.players[4]["ammo"] = 2
    step(game, e="left", fire="shoot")
    assert game.effects[0]["impact"] == "miss" and game.carrier == 0
    assert game.turn_data(game.players[0])[1]["enemy_ready"]
    step(game, e="down", fire="shoot_left")
    assert game.drop == (9, 12) and game.players[4]["ammo"] == 0
    step(game, fire="shoot_left")
    assert game.drop == (9, 12) and not game.effects


def test_direct_hit_leaves_a_second_ball_to_break_the_gift_next_turn(game):
    game.carrier = 0
    game.players[0]["pos"] = (10, 11)
    game.players[4]["ammo"] = 2
    step(game, fire="shoot")
    assert game.drop == (10, 11) and game.scores()["B"] == 1
    step(game, fire="shoot")
    assert not game.drop and game.scores()["B"] == 3
    assert game.effects[0]["impact"] == "gift" and game.players[4]["ammo"] == 0


def test_forecast_is_repeatable_and_alternates_global_wind():
    assert chase.make_weather(13) != chase.make_weather(14)
    for seed in range(60):
        events = chase.make_weather(seed)
        assert events == chase.make_weather(seed) and len(events) == chase.LIMIT
        episodes = [e for e in events if e["kind"] == "wind" and e["left"] == 6]
        assert len(episodes) == 6
        assert all(a["wind"] != b["wind"] for a, b in zip(episodes, episodes[1:]))
        for cycle in (events[:90], events[90:180], events[180:270]):
            for k in ("blizzard", "thaw", "snowfall"):
                assert sum(e["kind"] == k for e in cycle) == 6
            for w in ("up", "down"):
                turns = [e for e in cycle if e["wind"] == w]
                assert len(turns) == 6 and sum(e["gust"] for e in turns) == 3
        for now, after in zip(events, events[1:]):
            if now["left"] == 1:
                assert now["next"] == after["kind"] and now["next_wind"] == after["wind"]


def test_last_thirty_turns_have_one_event_and_a_calm_finish():
    events = set()
    for seed in range(60):
        forecast = chase.make_weather(seed)
        assert all(w["kind"] == "calm" for w in forecast[270:282] + forecast[288:])
        last_event = forecast[282:288]
        assert [w["left"] for w in last_event] == list(range(6, 0, -1))
        assert all(w["kind"] == last_event[0]["kind"] for w in last_event)
        assert forecast[-1]["left"] == 1 and forecast[-1]["next"] is None
        events.add(last_event[0]["kind"])
    assert events == {"snowfall", "blizzard", "thaw"}


def test_last_turn_counts_delivery_and_exposes_only_the_current_turn_to_bots(game):
    game.tick = chase.LIMIT - 1
    game.carrier = 0
    game.players[0]["pos"] = (10, 14)
    for player in game.players:
        _, state = game.turn_data(player)
        assert state["turn"] == 300 and "turn_limit" not in state
    step(game, e="down", fire="shoot")
    assert game.tick == chase.LIMIT and game.carrier is None
    assert game.scores()["A"] == 10 and game.snapshot()["turn_limit"] == 300


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("tick", [200, 299])
def test_seven_distinct_deliveries_outweigh_points_even_on_the_last_turn(game, side, tick):
    game.tick = tick
    game.trees = []
    game.forecast[tick]["kind"] = "calm"
    game.forecast[tick]["gust"] = False
    team, rivals = game.teams[side], game.teams[1 - side]
    team.update(gifts=6, delivered=list(range(6)), pickups=7)
    rivals.update(gifts=6, delivered=list(range(6)), pickups=6, hits=14)
    game.carrier = side
    game.players[3 * side]["pos"] = chase.point((10, 14), side)
    assert game.delivery_winner is None and not game.finished
    field, state = game.turn_data(game.players[3 * side])
    assert sum(col[chase.BASE] == "B" for col in field) == 6 and "gift_target" not in state
    commands = ["stay"] * 6
    commands[3 * side] = "down"
    commands[3 * (1 - side) + 1] = "shoot"
    game.step(commands)
    assert game.finished and game.delivery_winner == team["id"]
    assert game.placements() == {team["id"]: 1, rivals["id"]: 2}
    assert game.scores() == {team["id"]: 77, rivals["id"]: 81}
    assert [e["kind"] for e in game.effects] == ["deliver", "shot"]
    assert team["delivered"] == list(range(6)) + [10]
    assert all(game.snapshot()[key] is None for key in ("ice", "drop", "carrier"))
    assert sum(col[chase.BASE] == "B" for col in game.board(game.players[3 * side])) == 7
    with pytest.raises(ValueError):
        step(game)
    assert game.tick == tick + 1


def test_six_deliveries_and_a_seventh_pickup_do_not_win(game):
    game.teams[0].update(gifts=6, delivered=list(range(6)), pickups=6)
    game.ice = (2, 9)
    game.players[0]["pos"] = (2, 10)
    step(game, e="up")
    assert game.teams[0]["pickups"] == 7 and game.carrier == 0
    assert not game.finished
    step(game)
    game.players[0]["pos"] = (2, 14)
    step(game, e="down")
    assert game.teams[0]["gifts"] == 6 and not game.finished
    assert game.carrier == 0 and game.players[0]["pos"] == (2, 14)


def test_no_deliveries_full_length_and_explicit_draw():
    result = chase.run(dict(participants=[dict(team_id=t) for t in "AB"]))
    assert len(result["frames"]) == 301
    assert result["metrics"]["turns"] == 300
    assert result["metrics"]["finish_reason"] == "turn_limit"
    assert result["scores"] == {"A": 0, "B": 0}
    assert result["placements"] == {"A": 1, "B": 1} and result["metrics"]["is_tie"]
    assert result["tie_resolution"] == "explicit_tie"


def test_blizzard_preserves_ammo_and_snowfall_never_gives_a_free_shot(game):
    game.forecast[0]["kind"] = "blizzard"
    for w in game.forecast[1:6]:
        w["kind"] = "snowfall"
    left, right = game.players[1::3]
    right["ammo"] = 0
    step(game, g="shoot", fire="load")
    assert not game.effects and left["ammo"] == 1 and right["packing"] == 1
    assert not game.view(0)[1]["enemy"]["gunner"]["loaded"]
    step(game, fire="shoot")
    assert not game.effects and right["packing"] == 3 and not right["ammo"]
    step(game, g="load")
    assert right["ammo"] == 1 and not right["packing"]
    assert left["packing"] == 2 and left["ammo"] == 1
    step(game, g="shoot")
    assert not game.effects and left["ammo"] == 2 and not left["packing"]
    step(game, g="shoot_left", fire="shoot_left")
    step(game, g="shoot_left", fire="shoot_left")
    assert len(game.effects) == 1 and not left["ammo"] and not right["ammo"]
    assert game.snapshot()["weather"]["kind"] == "snowfall"


def test_snowfall_bonus_counts_only_while_snow_is_falling(game):
    game.forecast[0]["kind"] = "snowfall"
    for cmd, progress in (("load", 2), ("stay", 3), ("stay", 0)):
        step(game, g=cmd)
        assert game.players[1]["packing"] == progress
    assert game.players[1]["ammo"] == 2


def test_thaw_destroys_fresh_wall_in_one_hit(game):
    game.forecast[0]["kind"] = "thaw"
    game.players[2]["pos"] = (9, 15)
    step(game, s="build", fire="shoot_left")
    assert not game.teams[0]["walls"] and game.effects[0]["impact"] == "wall"
    assert game.effects[0]["hp_before"] == 2
    assert game.scores() == {"A": 0, "B": 0}


@pytest.mark.parametrize("direction", ["up", "down"])
def test_wind_relative_to_both_teams_and_no_effect_on_builders(game, direction):
    game.forecast[0].update(kind="wind", wind=direction, gust=True)
    game.trees = []
    for i in [0, 1]:
        info = game.view(i)[1]["weather"]
        assert (info["wind"] == direction) == (i == 0)
        game.players[3 * i]["pos"] = chase.point((10, 13), i)
    step(game, e="up", other="up", s="up", build="up")
    for i in [0, 1]:
        expected = 11 if (direction == "up") == (i == 0) else 13
        assert chase.point(game.players[3 * i]["pos"], i) == (10, expected)
        assert chase.point(game.players[3 * i + 2]["pos"], i) == (7, 14)


@pytest.mark.parametrize("obstacle", ["tree", "wall", "elf_drop", "teammate"])
def test_gust_checks_intermediate_cell_and_destination(game, obstacle):
    game.forecast[0].update(kind="wind", wind="up", gust=True)
    if obstacle == "tree":
        game.trees = [(10, 13)]
    if obstacle == "wall":
        game.teams[0]["walls"] = [dict(id=1, x=10, y=13, hp=2)]
    if obstacle == "elf_drop":
        game.drop = (10, 14)
    if obstacle == "teammate":
        game.players[2]["pos"] = (10, 13)
    step(game, e="up")
    assert game.players[0]["pos"] == (10, 14)
    assert (game.carrier == 0) == (obstacle == "elf_drop")


def test_wind_does_not_skip_bank_or_cancel_return_to_land(game):
    game.ice = (10, 8)
    game.players[0]["pos"] = (10, 11)
    for i in range(3):
        game.forecast[i].update(kind="wind", wind="up", gust=True)
    step(game, e="up")
    assert game.players[0]["pos"] == (10, 10) and game.carrier is None
    step(game, e="up")
    assert game.players[0]["pos"] == (10, 8) and game.carrier == 0
    step(game, e="down")
    assert game.players[0]["pos"] == (10, 10)


def test_each_wind_pair_repeats_the_same_gust_offsets():
    initial_directions = set()
    for seed in range(60):
        forecast = chase.make_weather(seed)
        initial_directions.add(next(w["wind"] for w in forecast if w["wind"]))
        for offset in (0, 90, 180):
            cycle = forecast[offset : offset + 90]
            up, down = [[w["gust"] for w in cycle if w["wind"] == d] for d in ("up", "down")]
            assert len(up) == 6 and sum(up) == 3 and up == down
            for i in range(0, 90, 18):
                assert all(w["kind"] == "calm" for w in cycle[i : i + 12])
                event = cycle[i + 12 : i + 18]
                assert event[0]["kind"] != "calm"
                assert all(w["kind"] == event[0]["kind"] for w in event)
                assert [w["left"] for w in event] == [6, 5, 4, 3, 2, 1]
    assert initial_directions == {"up", "down"}


def test_bots_get_the_moves_and_weather_of_the_turn_about_to_be_played():
    code = """
def make_move(x, y, field, state):
    if state["wind"] == "up":
        assert "down" not in state["moves"]
        assert state["moves"]["up"] == (10, 11)
        return "up"
    assert "up" not in state["moves"]
    assert state["moves"]["down"] == (10, 15)
    return "down"
"""
    m = chase.Match([dict(team_id=t, codes_by_slot={"p1": code}) for t in "AB"], 0)
    m.trees = []
    m.forecast[0].update(kind="wind", wind="up", gust=True)
    for i in (0, 1):
        m.players[3 * i]["pos"] = chase.point((10, 13), i)
    actions = m.actions()
    assert not m.events and actions[0] == "up" and actions[3] == "down"
    m.step(actions)
    assert m.players[0]["pos"] == (10, 11) and m.players[3]["pos"] == (10, 1)
    assert m.snapshot()["weather"] == m.forecast[0]


def test_snowman_moves_one_square_even_in_a_gust_and_rejects_diagonal_commands():
    code = """
def make_move(x, y, field, state):
    assert state["moves"] == {
        "up": (x, y - 1), "down": (x, y + 1),
        "left": (x - 1, y), "right": (x + 1, y)
    }
    return "up" if state["turn"] == 1 else "up_right"
"""
    game = chase.Match([dict(team_id=t, codes_by_slot={"p3": code}) for t in "AB"], 0)
    game.trees = []
    game.forecast[0].update(kind="wind", wind="up", gust=True)
    for side in (0, 1):
        game.players[3 * side + 2]["pos"] = chase.point((6, 13), side)
    game.step(game.actions())
    assert not game.events
    for _ in range(2):
        commands = game.actions()
        assert commands[2::3] == ["stay", "stay"]
        game.step(commands)
    assert [(e["team_id"], e["slot_key"], e["type"]) for e in game.events] == [
        (team, "p3", "bot_error") for team in "AB"
    ]
    for side in (0, 1):
        assert game.players[3 * side + 2]["pos"] == chase.point((6, 12), side)


def test_preview_matches_the_current_board_and_forecast():
    preview = json.loads((ROOT / "renderer/preview.json").read_text())
    f = preview["frame"]
    assert f["turn_limit"] == chase.LIMIT
    assert f["gift_target"] == chase.GIFT_TARGET
    assert f["width"] == chase.WIDTH and f["height"] == chase.HEIGHT
    assert list(map(tuple, f["channel"])) == chase.CHANNEL
    assert f["weather"]["kind"] == "wind" and f["weather"]["wind"] in ("up", "down")
    assert len(f["players"]) == 6
    assert all(
        0 <= p["ammo"] <= 2 and 0 <= p["packing"] < 4 for p in f["players"] if p["role"] == "gunner"
    )
    assert all(t["walls"] for t in f["teams"])
    for t in f["teams"]:
        assert f["scores"][t["id"]] == t["pickups"] + 10 * t["gifts"] + t["hits"] + 2 * t["broken"]
    assert tuple(f["ice"]) in chase.CHANNEL


@pytest.mark.parametrize("side", [0, 1])
def test_only_cannon_is_frozen_for_five_turns(game, side):
    game.trees = []
    gun = game.players[3 * side + 1]
    gun["ammo"] = 0

    def volley(command, shot="stay"):
        commands = ["stay"] * 6
        commands[3 * side + 1] = command
        commands[3 * (1 - side) + 1] = shot
        game.step(commands)

    for w in game.forecast[1:3]:
        w["kind"] = "snowfall"
    volley("stay", "shoot")
    assert gun["stun"] == 5
    volley("load", "load")
    assert gun["packing"] == 2 and gun["stun"] == 4 and not gun["ammo"]
    volley("shoot")
    assert gun["ammo"] == 1 and gun["stun"] == 3 and not game.effects
    volley("jump 11")
    assert gun["jump"] == 11 and gun["remaining"] == 1
    volley("shoot")
    assert gun["pos"][0] == 11 and gun["stun"] == 1 and not game.effects
    volley("shoot", "shoot_right")
    assert game.effects[0]["impact"] == "miss" and len(game.effects) == 1
    assert not gun["stun"] and gun["ammo"] == 1
    volley("shoot_left")
    assert game.effects[0]["impact"] == "hit" and not gun["ammo"]


def test_frozen_cannon_still_calls_the_student_program():
    code = """
def make_move(x, y, field, state):
    if state["us"]["gunner"]["stun"]:
        return "jump 4"
    return "stay"
"""
    m = chase.Match([dict(team_id="A", codes_by_slot={"p2": code}), dict(team_id="B")], 1)
    m.players[1]["stun"] = 5
    assert m.actions()[1] == "jump 4"
    m.step(m.actions())
    m.step(m.actions())
    assert m.players[1]["pos"] == (4, 16) and m.players[1]["stun"] == 3


@pytest.mark.parametrize("first, column", [("left", 12), ("right", 14), ("stay", None)])
def test_tied_practice_position_has_two_safe_deliveries(monkeypatch, first, column):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    from play_sleigh import new_practice

    match = new_practice("practice", delivery=True)
    elf = match.players[0]
    assert match.tick == chase.LIMIT - 7 and list(match.scores().values()) == [34, 34]
    assert match.carrier == 0 and elf["pos"] == (13, 14)
    assert "down" not in match.steps(elf)
    assert 13 not in match.view(0)[1]["free_base"]
    for action in (first, "down"):
        commands = match.actions()
        commands[0] = action
        match.step(commands)
    assert not match.events
    if column is None:
        assert match.drop == (13, 14) and elf["stun"] == 1
        assert list(match.scores().values()) == [35, 35]
    else:
        assert match.carrier is None and match.drop is None
        assert match.teams[0]["delivered"] == [8, 13, column]
        assert list(match.scores().values()) == [45, 34]


def test_rehearsal_respects_the_length_of_new_and_archived_matches(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    from sleigh_rehearsal import check_frames, team

    frames = chase.run(dict(seed=2, participants=[team("Север"), team("Искра")]))["frames"]
    check_frames(frames)
    with pytest.raises(AssertionError):
        check_frames(frames[:181])
    archived = frames[:181]
    for row in archived:
        row["frame"].pop("turn_limit")
        row["frame"].pop("gift_target")
        row["frame"].pop("gift_turn_limit")
        row["frame"].pop("gift_turns_left")
    archived[-1]["phase"] = "finished"
    check_frames(archived)


def test_practice_runs_past_old_limit_and_stops_after_turn_300(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    from play_sleigh import Practice, games

    row = Practice.apply_turn({})
    try:
        # A random game can finish early. Keep both elves at home in this one.
        monkeypatch.setattr(games[row["id"]], "actions", lambda: ["stay"] * 6)
        assert row["tick"] == 0 and row["frame"]["turn_limit"] == 300
        for n in range(300):
            row = Practice.apply_turn(dict(id=row["id"], tick=n, role="snowman", command="stay"))
            assert row["tick"] == n + 1 and row["frame"]["turn_limit"] == 300
            assert row["finished"] == (n == 299)
        with pytest.raises(ValueError):
            Practice.apply_turn(dict(id=row["id"], tick=300, role="snowman", command="stay"))
    finally:
        games.pop(row["id"])


def test_seventh_parcel_practice_and_arena_agree_when_points_favour_opponent(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    from play_sleigh import Practice, games
    from sleigh_rehearsal import check_frames, team
    from sleigh_starters import compare

    teams = [team("Искра"), team("Метелица")]
    replay = chase.run(dict(seed=43, participants=teams))
    frames = replay["frames"]
    check_frames(frames)
    assert len(frames) == 257 and replay["metrics"]["turns"] == 256
    assert replay["metrics"]["winner_team_ids"] == ["Искра"]
    assert not replay["events"] and "tie_resolution" not in replay
    assert replay["placements"] == {"Искра": 1, "Метелица": 2}
    assert replay["scores"] == {"Искра": 87, "Метелица": 88}
    totals = compare(teams, [43])
    assert totals["lower"] == totals["early"] == totals["target_wins"] == 1
    assert totals["turns"] == 256
    with pytest.raises(AssertionError):
        check_frames(frames[:-1])
    row = Practice.apply_turn({"opening": "seven"})
    try:
        assert row["frame"] == frames[254]["frame"]
        for action in ("right", "down"):
            row = Practice.apply_turn(dict(id=row["id"], tick=row["tick"], role="elf", command=action))
            assert row["frame"] == frames[row["tick"]]["frame"]
        assert row["finished"] and row["delivery_winner"] == "Искра"
        assert row["weather"] is None and not row["gunner_actions"]
        with pytest.raises(ValueError):
            Practice.apply_turn(dict(id=row["id"], tick=256, role="elf", command="stay"))
    finally:
        games.pop(row["id"])


def test_seventh_delivery_wins_a_tied_score(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    from sleigh_rehearsal import team

    replay = chase.run(dict(seed=8, participants=[team("Лисицы"), team("Север")]))
    assert replay["scores"] == {"Лисицы": 89, "Север": 89}
    assert replay["metrics"]["winner_team_ids"] == ["Север"]
    assert not replay["metrics"]["is_tie"] and "tie_resolution" not in replay


def test_classroom_comparison_agrees_with_replays(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    from sleigh_starters import compare, openings

    variants = openings()
    assert len(variants) == 3
    initial = None
    for programs in variants.values():
        teams = [dict(team_id=t, codes_by_slot=programs) for t in "AB"]
        replay = chase.run(dict(seed=2000, participants=teams))
        assert not replay["events"]
        if initial is None:
            initial = replay["frames"][0]
        assert replay["frames"][0] == initial
        totals = compare(teams, [2000])
        baseline = compare(teams, [2000], 4)
        assert 0 <= baseline.pop("saves") <= totals["wall"]
        assert baseline == totals
        a, b = replay["frames"][-1]["frame"]["teams"]
        assert totals["points"] == sum(replay["scores"].values())
        assert totals["pickup"] == a["pickups"] + b["pickups"]
        assert totals["deliver"] == a["gifts"] + b["gifts"]
        assert totals["hit"] == a["hits"] + b["hits"]
        shots = [
            event
            for turn in replay["frames"]
            for event in turn["frame"]["effects"]
            if event["kind"] == "shot"
        ]
        assert totals["shots"] == len(shots)
        assert totals["hit_elf"] == sum(s.get("role") == "elf" for s in shots)
        assert 0 < totals["packing_turns"] < 2 * chase.LIMIT
        actual = {
            (z["tick"], s["side"])
            for z in replay["frames"]
            for s in z["frame"]["effects"]
            if s["kind"] == "shot"
        }
        assert totals["double_shots"] == sum((tick - 1, side) in actual for tick, side in actual)

        assert totals["gift"] == a["broken"] + b["broken"]
        assert totals["zero_teams"] == int(not a["gifts"]) + int(not b["gifts"])
        assert totals["zero_matches"] == int(not (a["gifts"] or b["gifts"]))


@pytest.mark.parametrize("blocked", [True, False])
def test_packing_trial_only_counts_hits_prevented_by_the_first_block(monkeypatch, blocked):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    from sleigh_starters import PackingTrial

    match = PackingTrial([dict(team_id=t) for t in "AB"], 1, 6)
    match.trees = [(10, 12)] if blocked else []
    match.teams[0]["walls"] = [dict(id=1, x=10, y=11, hp=2)]
    match.players[4]["ammo"] = 1
    step(match, fire="shoot")
    assert match.saves == int(not blocked)
    assert match.players[4]["ammo"] == 0
    step(match, fire="load")
    for _ in range(4):
        step(match)
    assert match.players[4]["packing"] == 5 and match.players[4]["ammo"] == 0
    step(match)
    assert match.players[4]["ammo"] == 1
    assert match.teams[0]["walls"][0]["hp"] == 1
    assert match.players[1]["stun"] == match.teams[1]["hits"] == 0


@pytest.mark.parametrize("program", ["templates/p1.py", "examples/elf.py", "player_guide_ru.md"])
def test_beginner_code_chooses_an_unused_column(program):
    code = (ROOT / program).read_text()
    if program.endswith(".md"):
        code = next(
            sample.split("```", 1)[0]
            for sample in code.split("```python\n")[1:]
            if "def make_move(" in sample
        )
    match = chase.Match([dict(team_id="A", codes_by_slot={"p1": code}), dict(team_id="B")], 0)
    match.players[0]["pos"] = (9, 14)
    match.teams[0].update(delivered=[9, 10], gifts=2)
    match.carrier = 0
    for expected in ["left", "down"]:
        commands = match.actions()
        assert not match.events
        assert commands[0] == expected
        match.step(commands)
    assert match.teams[0]["delivered"] == [9, 10, 8]


def test_sleigh_guide_screenshots_are_served_with_the_game(client):
    guide = (ROOT / "player_guide_ru.md").read_text()
    images = set(re.findall(r"!\[[^\]]*\]\(([^)]+)\)", guide))
    required = {
        "editor",
        "field",
        "delivery",
        "pickup",
        "aim",
        "push",
        "dodge",
        "timeline",
        "cover-zone",
        "escort",
        "finish",
        "check-turn",
        "check-route",
        "check-base",
        "map-letters",
        "collision",
        "priority",
        "recover",
        "melting",
        "last-turn",
        "replay",
        "detour",
        "jump",
        "corridor",
        "weather",
        "thaw",
        "scorecard",
    }
    assert required <= {Path(url).stem for url in images}
    for url in images:
        assert url.startswith("renderer/guide/")
        response = client.get("/api/v1/renderers/sleigh_chase_v1/" + url)
        assert response.status_code == 200 and response.headers["content-type"] == "image/webp"
        assert response.content == (ROOT / url).read_bytes()


def test_reference_lists_all_role_keys_outside_hints(game):
    guide = (ROOT / "player_guide_ru.md").read_text()
    reference = guide.split("<!-- page reference -->")[1].split("<!-- hint -->")[0]
    for hero in game.players[:3]:
        _, state = game.turn_data(hero)
        for key in state:
            assert f"`{key}`" in reference


def test_guide_map_and_move_example_match_the_game():
    guide = (ROOT / "player_guide_ru.md").read_text()
    game = chase.Match([dict(team_id=t) for t in "AB"], 2000)
    field = game.board(game.players[0])
    diagram = guide.split("```grid (2, 9)\n")[1].split("\n\n")[0]
    assert diagram.splitlines() == ["".join(row) for row in zip(*field, strict=True)]
    assert field[2][9] == "P" and field[4][9] == "@"
    assert field[10][15] == "E" and field[11][11] == "T"
    snippet = guide.split("```python\n", 1)[1].split("```", 1)[0]
    source = "def make_move(x, y, field, state):\n" + "\n".join(
        "    " + line for line in snippet.splitlines()
    )
    match = chase.Match([dict(team_id="A", codes_by_slot={"p1": source}), dict(team_id="B")], 2000)
    assert match.actions()[0] == "up"
    match.players[0]["pos"] = (11, 12)
    assert match.actions()[0] == "stay"
    assert not match.events


@pytest.mark.parametrize("side", [0, 1])
def test_plain_list_coordinates_for_each_role_and_side(game, side):
    game.ice = (10, 8)
    game.teams[side].update(delivered=[7, 11], gifts=2, pickups=2)
    game.teams[1 - side].update(delivered=[13], gifts=1, pickups=1)
    game.teams[side]["walls"] = [dict(id=1, x=5, y=chase.point((5, 14), side)[1], hp=2)]
    for p in game.players[3 * side : 3 * side + 3]:
        field, state = game.turn_data(p)
        assert type(field) is list and len(field) == 21
        assert all(type(column) is list and len(column) == 17 for column in field)
        assert all(type(cell) is str and len(cell) == 1 for column in field for cell in column)
        assert len({id(column) for column in field}) == 21
        assert field[10][8] == "P"
        assert field[10][15] == "E" and field[10][1] == "e"
        assert field[5][14] == "W" and field[13][1] == "b"
        assert field[7][15] == field[11][15] == "B"
        assert state["covered"]["S"] == (7, 15)
        assert game.board(game.players[3 * (1 - side)])[5][2] == "w"
        assert type(state) is dict and type(state["actions"]) is list
        assert not {"free_base", "ice", "drop", "us", "enemy", "positions", "sleigh"} & state.keys()
        assert all(not cmd.startswith("wall_up") for cmd in state["actions"])
        assert len(set(state["actions"])) == len(state["actions"])
        assert set(state["actions"]) <= chase.COMMANDS[p["role"]]
        assert not any(callable(value) for value in state.values())
        json.dumps(state)
        field[10][8] = "."
        state["actions"].clear()
        state["covered"].clear()
        if p["role"] != "gunner":
            state["bank"][10] = -1
            state["moves"].clear()
        fresh, info = game.turn_data(p)
        assert fresh[10][8] == "P" and "stay" in info["actions"]
        assert info["covered"]["S"] == (7, 15)
        assert chase.BANKS[side][10] in (6, 10)


@pytest.mark.parametrize("side", [0, 1])
def test_same_gift_letter_on_ice_or_own_snow_and_visible_under_cover(game, side):
    elf, snow = game.players[3 * side], game.players[3 * side + 2]
    opponent = game.players[3 * (1 - side)]
    scope = {}
    exec((ROOT / "templates/p1.py").read_text(), scope)
    find = scope["find"]
    game.ice = game.sleigh()[1]
    field, info = game.turn_data(elf)
    x, y = find(field, info, "@")
    assert field[x][y] == "P" and find(field, info, "P") == (x, y)
    assert not hasattr(field, "find")
    game.carrier = side
    field, info = game.turn_data(elf)
    assert info["has_gift"] and find(field, info, "P") is None
    assert field[x][y] == "@"
    game.carrier = None
    game.drop = snow["pos"] = chase.point((6, 13), side)
    field, info = game.turn_data(elf)
    assert not info["has_gift"]
    assert find(field, info, "S") == find(field, info, "P") == (6, 13)
    assert field[6][13] == "P" and find(field, info, "p") is None
    enemy, their = game.turn_data(opponent)
    assert enemy[6][3] == "p" and find(enemy, their, "P") is None
    assert find(enemy, their, "s") == find(enemy, their, "p") == (6, 3)


def test_plain_list_script_plays_without_imports_beside_an_existing_bot():
    modern = """def make_move(x, y, field):
    if not isinstance(field, list) or not isinstance(field[x], list):
        return "stay"
    if field[x][y] == "E" and field[2][9] == "P":
        field[2][9] = "."
        return "up"
    return "stay"
"""
    previous = """def make_move(x, y, field, state):
    if state["ice"] == (2, 9) and state["drop"] is None and 10 in state["free_base"]:
        return "load"
    return "stay"
"""
    m = chase.Match(
        [dict(team_id="A", codes_by_slot={"p1": modern, "p2": previous}), dict(team_id="B")], 2000
    )
    assert m.actions()[:2] == ["up", "load"]
    assert m.board(m.players[0])[2][9] == "P" and not m.events


def test_flat_state_is_detached_and_program_is_skipped_during_packing():
    source = """def make_move(x, y, field, state):
    assert isinstance(state, dict) and isinstance(field[x], list)
    assert "ice" not in state and "drop" not in state and "free_base" not in state
    assert "actions" in state and "moves" not in state
    assert "loaded" not in state and "reload" not in state
    assert field[x][y] == "G"
    actions = state["actions"]
    assert "stay" in actions
    actions.remove("stay")
    if state["turn"] in (2, 3, 4, 6, 7, 8, 10):
        raise ValueError("Should not be called while busy")
    if state["ammo"] < 2:
        assert "load" in actions
        return "load"
    assert "load" not in actions
    if x != 7:
        return "jump 7"
    return "shoot"
"""
    m = chase.Match([dict(team_id=k, codes_by_slot={"p2": source}) for k in "AB"], 0)
    m.trees = []
    m.players[4]["pos"] = (2, 0)
    for cmd in ["load", "stay", "stay", "stay"] * 2 + ["jump 7", "stay"]:
        commands = m.actions()
        assert not m.events and commands[1::3] == [cmd, cmd]
        m.step(commands)
    assert m.players[1]["pos"] == (7, 16) and m.players[4]["pos"] == (7, 0)
    commands = m.actions()
    assert commands[1::3] == ["shoot", "shoot"]
    m.step(commands)
    assert [p["pos"] for p in m.players[1::3]] == [(10, 16), (10, 0)]
    assert [p["stun"] for p in m.players[1::3]] == [5, 5]
    assert [p["ammo"] for p in m.players[1::3]] == [1, 1]
    assert not m.events


@pytest.mark.parametrize("use_get", [False, True])
def test_previously_published_gunner_can_still_read_old_flags(use_get):
    code = """def make_move(x, y, field, state):
    if not state["loaded"]:
        return "load"
    return "shoot" if not state["reload"] else "stay"
"""
    if use_get:
        code = code.replace('state["loaded"]', 'state.get("loaded")')
        code = code.replace('state["reload"]', 'state.get("reload")')
    game = chase.Match([dict(team_id="A", codes_by_slot={"p2": code}), dict(team_id="B")], 1)
    for _ in range(5):
        game.step(game.actions())
    assert not game.events and game.effects[0]["impact"] == "hit"


def test_snowfall_blizzard_and_cannon_freeze_in_action_list(game):
    gun = game.players[1]
    gun.update(ammo=1, pos=(0, 16))
    game.forecast[game.tick].update(kind="snowfall")
    _, info = game.turn_data(gun)
    assert info["ammo"] == 1 and "load" in info["actions"]
    assert "shoot" in info["actions"] and "shoot_right" in info["actions"]
    assert "shoot_left" not in info["actions"]
    assert "jump 20" in info["actions"] and "jump 21" not in info["actions"]
    game.forecast[game.tick].update(kind="blizzard")
    _, info = game.turn_data(gun)
    assert info["weather"] == "blizzard" and info["ammo"] == 1
    assert "load" in info["actions"] and "shoot" not in info["actions"]
    gun["stun"] = 2
    game.forecast[game.tick].update(kind="calm")
    _, info = game.turn_data(gun)
    assert "G" in info["frozen"] and "jump 20" in info["actions"]
    assert "load" in info["actions"] and "shoot" not in info["actions"]
    gun["ammo"] = 1
    assert "shoot" not in game.turn_data(gun)[1]["actions"]
    assert not game.turn_data(game.players[3])[1]["enemy_ready"]


def test_snowman_checks_and_elf_moves_on_a_plain_map(game):
    elf, snow = game.players[0], game.players[2]
    game.teams[0]["snow"] = 0
    _, info = game.turn_data(snow)
    assert info["snow"] == 0 and "build" in info["actions"] and "push" not in info["actions"]
    step(game, s="build")
    _, info = game.turn_data(snow)
    assert "push" not in info["actions"] and "collect" in info["actions"]
    step(game, s="collect")
    _, info = game.turn_data(snow)
    assert {"push", "remove"} <= set(info["actions"])
    assert "wall_up 1" not in info["actions"] and "up" not in info["actions"]
    step(game, s="push")
    field, info = game.turn_data(snow)
    assert field[7][14] == "S" and field[7][13] == "W"
    game.teams[0].update(delivered=[9], gifts=1)
    game.carrier = 0
    elf["pos"] = (9, 14)
    field, info = game.turn_data(elf)
    assert field[9][15] == "B" and "down" not in info["actions"] and "left" in info["actions"]
    assert info["moves"]["left"] == (8, 14)
    game.forecast[game.tick].update(kind="wind", gust=True, wind="up")
    field, info = game.turn_data(elf)
    assert info["moves"]["up"] == (9, 12) and "down" not in info["actions"]
    assert info["wind"] == "up" and info["weather"] == "wind"


def test_student_signature_and_shooting_example_are_usable_without_imports():
    import inspect

    guide = (ROOT / "player_guide_ru.md").read_text()
    manifest = load_game_manifest(ROOT / "manifest.yaml")
    for text in (guide, manifest.player_instruction):
        assert "make_move(x, y, field, state)" in text
        assert "import arena" not in text and "arena." not in text
    code = guide.split("```python\n")[3].split("```", 1)[0]
    program = "def make_move(x, y, field, state):\n" + "\n".join(
        "    " + line for line in code.splitlines()
    )
    m = chase.Match([dict(team_id=t, codes_by_slot={"p2": program}) for t in "AB"], 0)
    for expected in ["load", "stay", "stay", "stay"] * 2 + ["shoot", "load"]:
        commands = m.actions()
        assert not m.events and commands[1::3] == [expected, expected]
        m.step(commands)
    for name in ("p1", "p2", "p3"):
        source = (ROOT / "templates" / f"{name}.py").read_text()
        scope = {}
        exec(source, scope)
        assert list(inspect.signature(scope["make_move"]).parameters) == [
            "x",
            "y",
            "field",
            "state",
        ]
        assert not any(
            line.strip().startswith(("#", "from ", "import ")) for line in source.splitlines()
        )


def test_exercise_grid_and_nested_loops_in_guide(monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    from play_sleigh import new_practice

    guide = (ROOT / "player_guide_ru.md").read_text()
    scenario = new_practice("practice", delivery=True)
    field = scenario.board(scenario.players[0])
    diagram = guide.split("```grid (13, 15)\n")[1].split("\n\n")[0]
    assert diagram.splitlines() == ["".join(row) for row in zip(*field, strict=True)]
    assert field[13][15] == "B" and field[12][15] == field[14][15] == "."
    start = chase.Match([dict(team_id=i) for i in "AB"], 2000)
    loops = guide.split("```python\n")[2].split("```", 1)[0]
    exec(loops, {"field": start.board(start.players[0])})
    assert capsys.readouterr().out.strip() == "2 9"


def test_all_templates_and_examples_use_the_board_protocol_in_any_seat():
    from itertools import permutations

    roles = chase.ROLES
    for order in permutations(roles):
        seats = dict(zip(["p1", "p2", "p3"], order, strict=True))
        codes = {
            slot: (ROOT / "templates" / f"p{roles.index(role) + 1}.py").read_text()
            for slot, role in seats.items()
        }
        demo = {
            slot: (ROOT / "examples" / (role + ".py")).read_text() for slot, role in seats.items()
        }
        assert all(
            "state[" in program and "field." not in program and "arena" not in program
            for program in (*codes.values(), *demo.values())
        )
        m = chase.Match(
            [
                dict(team_id=t, character_types_by_slot=seats, codes_by_slot=source)
                for t, source in zip("AB", (codes, demo))
            ],
            2000,
        )
        assert all(not bot.board_only and not bot.legacy for bot in m.bots)
        while not m.finished:
            m.step(m.actions())
        assert not m.events
        assert sum(t["pickups"] for t in m.teams) > 0


def test_gunner_comparison_swaps_sides_without_replacing_teammates(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    import sleigh_starters

    seen = []
    actual = sleigh_starters.compare

    def track(teams, seeds):
        first, second = [entry["codes_by_slot"] for entry in teams]
        assert first["p1"] == second["p1"] and first["p3"] == second["p3"]
        assert first["p2"] != second["p2"]
        seen.append((first["p2"], second["p2"]))
        return actual(teams, seeds)

    monkeypatch.setattr(sleigh_starters, "compare", track)
    results = sleigh_starters.compare_gunners(iter([5100, 5101]))
    assert len(results) == 2 and len(seen) == 4
    for i in [0, 2]:
        assert seen[i] == seen[i + 1][::-1]
    assert all(sum(outcomes.values()) == 4 for outcomes in results.values())


def test_snowman_comparison_does_not_change_live_rules(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    import sleigh_starters

    plain, blocks, shield = sleigh_starters.compare_snowmen(iter([7700])).values()
    assert plain["protected"] == 0 < blocks["protected"]
    assert blocks["interceptions"] == 0 < shield["interceptions"]
    for counts in (plain, blocks, shield):
        assert counts["wins"] + counts["ties"] + counts["losses"] == 10
    assert sleigh_starters.engine.COVER_RADIUS == 1
    assert sleigh_starters.engine.Match.snowman_cover


@pytest.mark.parametrize("first, winner", [("up", True), ("stay", False), ("left", False)])
def test_two_turn_escort_exercise_with_the_real_strategies(monkeypatch, first, winner):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    from play_sleigh import Practice, games

    row = Practice.apply_turn({"opening": "escort"})
    try:
        assert row["tick"] == chase.LIMIT - 2 and row["frame"]["snowman_cover"]
        assert list(row["frame"]["scores"].values()) == [34, 34]
        assert row["moves"]["snowman"]["up"] == (14, 14)
        for action in (first, "stay"):
            row = Practice.apply_turn(
                dict(id=row["id"], tick=row["tick"], role="snowman", command=action)
            )
            if row["tick"] == chase.LIMIT - 1:
                (shot,) = row["frame"]["effects"]
                assert shot["role"] == ("snowman" if winner else "elf")
                assert ("protected" in shot) == winner
                assert list(row["frame"]["scores"].values()) == [34, 35]
        assert row["tick"] == chase.LIMIT
        assert list(row["frame"]["scores"].values()) == ([44, 35] if winner else [34, 37])
        assert not games[row["id"]].events
    finally:
        games.pop(row["id"])


def test_demo_gunner_prepares_for_the_handoff_and_keeps_a_second_throw():
    code = (ROOT / "examples" / "gunner.py").read_text()
    m = chase.Match([dict(team_id="A"), dict(team_id="B", codes_by_slot={"p2": code})], 1)
    m.trees = []
    m.ice = (4, 9)
    m.players[0]["pos"] = (4, 11)
    m.players[4]["ammo"] = 2
    assert m.actions()[4] == "jump 4"
    m.players[4]["pos"] = (4, 0)
    assert m.actions()[4] == "stay"
    m.carrier = 0
    m.players[2]["pos"] = (5, 11)
    step(m, fire=m.actions()[4])
    assert m.effects[0]["role"] == "snowman" and m.carrier == 0
    step(m, fire=m.actions()[4])
    assert m.drop == (4, 11) and not m.players[4]["ammo"]
    assert m.teams[1]["hits"] == 2 and not m.events


def test_cannon_trials_keep_the_live_limits_and_pair_both_banks(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.parents[1] / "scripts"))
    import sleigh_starters

    seen = []

    def record(teams, seeds, *, rules):
        seen.append(
            (
                tuple(t["team_id"] for t in teams),
                tuple(seeds),
                rules.Match.snowman_cover,
                rules.Match.packing_cost,
                rules.AMMO_LIMIT,
            )
        )
        return {"matches": len(seeds)}

    monkeypatch.setattr(sleigh_starters, "compare", record)
    totals = list(sleigh_starters.compare_cannons(iter((21, 22))))
    assert len(totals) == 4 and all(c["matches"] == 40 for _, c in totals)
    assert len(seen) == 80
    for i in range(0, 80, 2):
        assert seen[i][0] == seen[i + 1][0][::-1]
        assert seen[i][1] == (21, 22)
    assert [seen[j][2:] for j in range(0, 80, 20)] == [
        (False, 4, 2),
        (True, 4, 2),
        (True, 3, 2),
        (True, 4, 3),
    ]
    live = sleigh_starters.engine
    assert live.AMMO_LIMIT == 2 and live.Match.packing_cost == 4 and live.Match.snowman_cover
