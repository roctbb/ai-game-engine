import gc
import importlib.util
import json
import re
from itertools import zip_longest
from pathlib import Path
from types import SimpleNamespace
import pytest

from competition.domain.model import CompetitionMatchStatus
from competition.domain.series import standings

root = Path(__file__).resolve().parents[2] / "games" / "enchanted_forest"
spec = importlib.util.spec_from_file_location("forest", root / "engine.py")
forest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(forest)


@pytest.fixture()
def game():
    return forest.Match([dict(team_id=t, codes_by_slot={}) for t in "AB"], 1)


def step(game, *moves):
    game.step(list(moves) + ["stay"] * (len(game.players) - len(moves)))


@pytest.mark.parametrize("count", [2, 3, 4])
@pytest.mark.parametrize("tick", [0, 120, 230])
def test_bot_inputs_share_a_top_left_home_and_replay_stays_in_world_coordinates(count, tick):
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"[:count]], "view")
    game.tick = tick
    game.gifts = {(9, 2)}
    game.teams["B"]["loose"] = 1
    game.place_drift((5, 6), "B", layers=2, turns=17)
    before = game.replay_state()
    seen = []

    def observe(tick, x, y, field, state):
        me = state["players"][x, y]
        team = me["team_id"]
        corner = game.corners[ord(team) - ord("A")]
        seen.append((team, me["slot"]))
        assert (x, y) == {"p1": (3, 2), "p2": (2, 3), "p3": (3, 3)}[me["slot"]]
        assert state["teams"][team]["home"] == (2, 2)
        assert field[2][2] == "H" and field[16][16] == "T"
        assert isinstance(field, list) and all(isinstance(col, list) for col in field)
        world, players = game.map_view(team)
        for u, v in forest.ALL:
            i, j = forest.rotate((u, v), corner)
            assert field[u][v] == world[i][j]
        for key, info in state["teams"].items():
            assert forest.rotate(info["home"], corner) == before["teams"][key]["home"]
        assert {forest.rotate(q, corner): p for q, p in state["players"].items()} == players
        assert {forest.rotate(q, corner): t for q, t in state["bases"].items()} == game.bases_for(team)
        assert {forest.rotate(q, corner): n for q, n in state["drift_turns"].items()} == {(5, 6): 17}
        return "right"

    for bot in game.bots:
        bot.choose = observe
    commands = game.actions()
    assert seen == [(p["team_id"], p["slot"]) for p in game.players]
    assert game.replay_state() == before
    assert commands == [("right", "down", "left", "up")[c] for c in game.corners for _ in range(3)]
    game.step(commands)
    assert [p["pos"] for p in game.players[::3]] == [forest.rotate((4, 2), c) for c in game.corners]


def test_all_bot_commands_rotate_their_target_back_to_the_world():
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"], "directions")
    for bot in game.bots:
        bot.choose = lambda *args: command
    for command in sorted(forest.COMMANDS):
        moves = game.actions()
        if command in ("collect", "stay"):
            assert moves == [command] * 12
            continue
        prefix = next((p for p in ("shoot_", "dig_", "build_") if command.startswith(p)), "")
        local = forest.offset((3, 2), forest.DIRECTIONS[command.removeprefix(prefix)])
        for corner, (player, move) in enumerate(zip(game.players[::3], moves[::3])):
            assert move.startswith(prefix)
            delta = forest.DIRECTIONS[move.removeprefix(prefix)]
            assert forest.offset(player["pos"], delta) == forest.rotate(local, corner)


def test_connected_and_rotationally_symmetric(game):
    assert forest.N == 33 and forest.CENTER == (16, 16)
    borders, layouts = set(), set()
    for seed in range(32):
        trees = forest.woodland(seed)
        assert forest.woodland(seed) == trees
        assert {forest.rotate(p, 1) for p in trees} == trees
        assert forest.connected(trees)
        assert not trees.intersection(game.plaza)
        borders.add(frozenset(p for p in trees if forest.distance(p, forest.CENTER) == 11))
        layouts.add(frozenset(trees))
    assert len(borders) == 1 and len(layouts) > 20
    seen, pending = {(0, 0)}, [(0, 0)]
    while pending:
        p = pending.pop()
        for delta in forest.CARDINAL.values():
            q = forest.offset(p, delta)
            if game.clear(q) and q not in seen:
                pending.append(q)
                seen.add(q)
    assert seen == set(forest.ALL) - game.walls
    assert len(game.gifts) == 16
    assert all(not p["snow"] for p in game.players)
    game.gifts.clear()
    for _ in range(35):
        step(game)
    assert len(game.gifts) == 6 and game.gifts <= set(game.plaza)


def test_each_side_has_one_barricadable_gate_to_the_clearing():
    for seed in range(32):
        trees = forest.woodland(seed)
        for radius, count in [(8, 2), (5, 1)]:
            y = 16 - radius
            gaps = [x for x in range(y, 33 - y) if (x, y) not in trees]
            assert len(gaps) == count
            for x in gaps:
                assert (x - 1, y) in trees and (x + 1, y) in trees
                assert (x, y - 1) not in trees and (x, y + 1) not in trees
        # The four rotated gaps are the only entrances. Any one may be closed.
        gates = {forest.rotate((gaps[0], 11), i) for i in range(4)}
        assert forest.connected(trees | {(gaps[0], 11)})
        assert not forest.connected(trees | gates)


def test_an_inner_barricade_blocks_a_courier_until_the_elf_clears_it(game):
    x = next(x for x in range(12, 21) if (x, 11) not in game.trees)
    gate = x, 11
    game.gifts.clear()
    builder, elf, deer = game.players[2], game.players[4], game.players[3]
    builder.update(pos=(x, 12), snow=3)
    deer["pos"] = (x, 10)
    elf["pos"] = (x - 1, 10)
    step(game, "stay", "stay", "build_up")
    assert game.drifts[gate] == 3 and not builder["snow"]
    assert game.map_view("A")[0][x][11] == "."
    assert game.map_view("B")[0][x][11] == "3"
    step(game, "stay", "stay", "stay", "down")
    assert deer["pos"] == (x, 10)
    step(game, "stay", "stay", "stay", "right", "right")
    for hp in (3, 2, 1):
        assert game.map_view("A")[0][x][11] == "."
        assert game.map_view("B")[0][x][11] == str(hp)
        step(game, "stay", "stay", "stay", "stay", "dig_down")
    assert not game.drifts and game.clear(gate)
    step(game, "stay", "stay", "stay", "left", "down")
    assert elf["pos"] == gate and deer["pos"] == (x, 10)


def test_movement_and_collisions(game):
    deer, elf, snow = game.players[:3]
    for i, p in enumerate((deer, elf, snow)):
        p["pos"] = (8 + i, 1)
    step(game, "right", "left", "up_left")
    assert [p["pos"] for p in game.players[:3]] == [(8, 1), (9, 1), (10, 1)]
    step(game, "right", "right", "right")
    assert [p["pos"] for p in game.players[:3]] == [(9, 1), (10, 1), (11, 1)]
    step(game, "down_left", "down_right")
    assert deer["pos"] == (8, 2) and elf["pos"] == (10, 1)
    deer["pos"] = (8, 4)
    step(game, "down_left")
    assert deer["pos"] == (8, 4)
    deer["pos"], elf["pos"] = (7, 2), (9, 2)
    step(game, "right", "left")
    assert len({p["pos"] for p in game.players}) == 6


@pytest.mark.parametrize("teams", [2, 3, 4])
def test_opposing_teams_reverse_movement_priority_on_the_second_turn(teams):
    participants = [dict(team_id=t, codes_by_slot={}) for t in "ABCD"[:teams]]

    def winners(seed):
        game = forest.Match(participants, seed)
        game.gifts.clear()
        # Adjacent slots in the old queue won 11:1 in a four-team match.
        a, b = game.players[2:4]
        result = []
        for _ in range(24):
            a["pos"], b["pos"] = (9, 1), (11, 1)
            step(game, "stay", "stay", "right", "left")
            result.append(game.at((10, 1))["team_id"])
        return result

    outcomes = winners("priority")
    assert outcomes == winners("priority")
    assert outcomes != winners("different")
    assert all({first, second} == {"A", "B"} for first, second in zip(outcomes[::2], outcomes[1::2]))


def test_movement_draw_preserves_allied_priority_and_other_actions(game):
    game.gifts.clear()
    deer, elf, builder, _, _, rival = game.players
    for tick in range(12):
        deer["pos"], elf["pos"] = (9, 1), (11, 1)
        builder.update(pos=(9, 3), snow=3)
        rival.update(pos=(11, 3), snow=3)
        step(game, "right", "left", "build_right", "stay", "stay", "build_left")
        # The original rotating queue still resolves allied moves and competing builds.
        assert game.at((10, 1)) is (elf if tick % 6 == 1 else deer)
        assert builder["snow"] == (3 if tick % 6 in (3, 4, 5) else 0)
        assert builder["snow"] + rival["snow"] == 3
        game.remove_drift((10, 3), "melt")


def test_only_adjacent_elves_can_dig_and_neither_shot_damages_a_drift(game):
    game.gifts.clear()
    deer, elf, builder, victim = game.players[:4]
    deer["pos"] = (6, 2)
    elf.update(pos=(4, 2), snow=0)
    builder.update(pos=(5, 3), snow=5)
    victim["pos"] = (5, 1)
    for _ in range(3):
        step(game, "collect", "collect")
    step(game, "stay", "stay", "build_up")
    assert game.drifts == {(5, 2): 3} and not deer["snow"] and builder["snow"] == 2
    assert deer["pos"] == (6, 2)
    step(game, "dig_left", "stay", "dig_up")
    assert game.drifts == {(5, 2): 3}
    step(game, "dig_left", "shoot_right", "shoot_up")
    assert elf["snow"] == 2 and builder["snow"] == 1 and not victim["frozen"]
    assert [c["impact"] for c in game.effects if c["kind"] == "flight"] == ["wall", "wall"]
    assert game.drifts == {(5, 2): 3}
    elf["pos"] = (4, 1)
    step(game, "stay", "dig_down_right")
    assert game.drifts == {(5, 2): 3}
    elf["pos"] = (4, 2)
    for hp in (2, 1, 0):
        step(game, "stay", "dig_right")
        assert game.drifts.get((5, 2), 0) == hp
    assert not game.drifts and not game.thaw_at and elf["snow"] == 2


def test_a_wall_blocks_opponents_for_45_turns_including_construction(game):
    game.gifts.clear()
    builder, deer, elf = game.players[2:5]
    deer["pos"] = (6, 2)
    elf["pos"] = (4, 2)
    builder.update(pos=(5, 3), snow=3)
    game.tick = 17
    step(game, "stay", "stay", "build_up")
    for remaining in range(44, 1, -1):
        assert game.replay_state()["drifts"] == [(5, 2, 3, remaining, "A")]
        step(game, "stay", "stay", "stay", "left")
        assert deer["pos"] == (6, 2)
    assert game.replay_state()["drifts"] == [(5, 2, 3, 1, "A")]
    step(game, "stay", "stay", "stay", "left", "dig_right")
    assert deer["pos"] == (6, 2) and game.tick == 62
    assert not game.drifts and not game.thaw_at and not game.drift_owners
    assert [c["kind"] for c in game.effects] == ["dig", "melt"]
    step(game, "stay", "stay", "stay", "left")
    assert deer["pos"] == (5, 2)


@pytest.mark.parametrize("index", [0, 1, 2])
def test_all_teammates_can_cross_but_cannot_rebuild_on_the_drift(game, index):
    game.gifts.clear()
    builder = game.players[2]
    builder.update(pos=(5, 3), snow=6)
    step(game, "stay", "stay", "build_up")
    step(game, "stay", "stay", "build_up")
    assert builder["snow"] == 3 and game.thaw_at[5, 2] == 45
    hero = game.players[index]
    hero["pos"] = (4, 2)
    commands = ["stay"] * 3
    commands[index] = "right"
    step(game, *commands)
    assert hero["pos"] == (5, 2)
    field, players = game.map_view("B")
    assert field[5][2] == forest.PLAYER_SYMBOLS[hero["role"]] and players[5, 2]["under"] == "3"
    assert game.map_view("A")[1][5, 2]["under"] == "."
    step(game, *commands)
    assert hero["pos"] == (6, 2) and game.drifts[5, 2] == 3


def test_drift_beside_a_diagonal_blocks_shots_but_neither_deer(game):
    game.gifts.clear()
    deer, _, builder, enemy = game.players[:4]
    game.place_drift((5, 2), "A")
    deer["pos"] = (4, 2)
    step(game, "down_right")
    assert deer["pos"] == (5, 3)
    builder.update(pos=(4, 2), snow=1)
    step(game, "stay", "stay", "shoot_down_right")
    assert game.effects[0]["impact"] == "wall"
    builder["pos"] = (7, 2)
    deer["pos"] = (6, 3)
    enemy["pos"] = (4, 2)
    step(game, "stay", "stay", "stay", "down_right")
    assert enemy["pos"] == (5, 3)


@pytest.mark.parametrize("command", ["up_left", "up_right", "down_left", "down_right"])
def test_deer_can_cut_a_corner_with_both_sides_blocked(game, command):
    deer = game.players[0]
    deer["pos"] = (7, 2)
    dx, dy = forest.DIRECTIONS[command]
    game.place_drift((7 + dx, 2), "B")
    game.place_drift((7, 2 + dy), "B")
    step(game, command)
    assert deer["pos"] == (7 + dx, 2 + dy)


@pytest.mark.parametrize("blocker", ["drift", "hero"])
def test_deer_still_needs_a_passable_diagonal_destination(game, blocker):
    deer, elf = game.players[:2]
    deer["pos"] = (4, 2)
    if blocker == "drift":
        game.place_drift((5, 3), "B")
    else:
        elf["pos"] = (5, 3)
    step(game, "down_right")
    assert deer["pos"] == (4, 2)


def test_crossing_deer_diagonals_only_allow_the_first_move(game):
    deer, rival = game.players[0], game.players[3]
    deer["pos"], rival["pos"] = (4, 2), (5, 2)
    game.move(["down_right", "stay", "stay", "down_left"], [0, 3])
    assert deer["pos"] == (5, 3) and rival["pos"] == (5, 2)


def test_drift_stops_friendly_shots_but_does_not_protect_the_occupant(game):
    game.gifts.clear()
    game.place_drift((5, 2), "A")
    deer, elf, _, rival, shooter = game.players[:5]
    deer["pos"] = (5, 2)
    elf.update(pos=(4, 2), snow=1)
    rival["pos"] = (6, 2)
    step(game, "stay", "shoot_right")
    assert game.effects[0]["impact"] == "wall" and not rival["frozen"]
    shooter.update(pos=(5, 1), snow=1)
    step(game, "stay", "stay", "stay", "stay", "shoot_down")
    assert game.effects[0]["impact"] == "hit" and deer["frozen"]
    assert game.drifts[5, 2] == 3 and game.drift_owners[5, 2] == "A"


def test_drift_timer_for_a_bot_is_a_copy_and_rebuilding_uses_a_new_deadline():
    bot = """def make_move(x, y, field, state):
    timer = state["drift_turns"]
    if timer:
        own = state["players"][x, y]["team_id"] == "A"
        u, v = (5, 2) if own else (27, 30)
        assert field[u][v] == ("." if own else "3")
        assert timer[(u, v)] == 44 and "drift_owners" not in state
        timer.clear()
        return "right"
    return "stay" """
    game = forest.Match(
        [dict(team_id=t, codes_by_slot=dict.fromkeys(("p1", "p2", "p3"), bot)) for t in "AB"], 1
    )
    game.gifts.clear()
    elf, builder = game.players[1:3]
    elf["pos"] = (4, 2)
    builder.update(pos=(5, 3), snow=3)
    step(game, "stay", "stay", "build_up")
    assert game.actions()[::3] == ["right", "left"]
    for _ in range(3):
        step(game, "stay", "dig_right")
    builder["snow"] = 3
    step(game, "stay", "stay", "build_up")
    assert game.actions()[::3] == ["right", "left"]
    assert not game.events and game.thaw_at == {(5, 2): 49}
    for _ in range(40):
        step(game)
    assert game.drifts == {(5, 2): 3}
    assert game.replay_state()["drifts"] == [(5, 2, 3, 4, "A")]


def test_gate_reopens_on_third_dig(game):
    gate = (8, 5)
    assert all(forest.rotate(q, i) in game.trees for i in range(4) for q in [(7, 5), (9, 5)])
    assert all(
        forest.rotate(q, i) not in game.trees
        for i in range(4)
        for q in [(8, 4), gate, (8, 6), (18, 5), (19, 5)]
    )
    game.gifts.clear()
    deer, elf, builder = game.players[:3]
    deer["pos"] = (8, 4)
    builder.update(pos=(8, 6), snow=2)
    step(game, "stay", "stay", "build_up")
    assert game.clear(gate) and builder["snow"] == 2
    step(game, "stay", "stay", "collect")
    step(game, "stay", "stay", "build_up")
    assert not game.clear(gate) and builder["snow"] == 0
    assert game.effects[0] == dict(kind="build", pos=gate)
    assert game.replay_state()["drifts"] == [(8, 5, 3, 44, "A")]
    step(game, "down_left")
    assert deer["pos"] == (8, 4)
    elf["pos"] = (8, 4)
    deer["pos"] = (7, 4)
    for hp in (2, 1, 0):
        step(game, "stay", "dig_down")
        assert game.drifts.get(gate, 0) == hp
        assert game.effects[0]["kind"] == ("dig" if hp else "break")
    step(game, "stay", "down")
    assert elf["pos"] == gate


def test_only_grinch_builds_and_a_step_takes_priority_over_a_new_wall(game):
    game.gifts.clear()
    deer, elf, grinch = game.players[:3]
    elf.update(pos=(8, 4), snow=3)
    grinch.update(pos=(8, 6), snow=3)
    step(game, "stay", "build_down")
    assert not game.drifts and not game.effects and elf["snow"] == 3
    step(game, "stay", "down", "build_up")
    assert elf["pos"] == (8, 5) and not game.drifts and grinch["snow"] == 3
    step(game, "stay", "up", "build_up")
    assert elf["pos"] == (8, 4) and game.drifts == {(8, 5): 3} and grinch["snow"] == 0
    deer["pos"] = (8, 6)
    grinch["pos"] = (8, 7)
    game.drifts[8, 5] = 1
    step(game, "up", "dig_down")
    assert deer["pos"] == (8, 5) and not game.drifts and not game.drift_owners


def test_invalid_builds_do_not_cost_ammo(game):
    grinch, other = game.players[2], game.players[5]
    grinch["snow"] = 3
    for pos, command in [
        ((2, 4), "build_up"),
        ((12, 16), "build_right"),
        ((7, 4), "build_down"),
        ((0, 0), "build_left"),
    ]:
        grinch["pos"] = pos
        step(game, "stay", "stay", command)
        assert not game.drifts and grinch["snow"] == 3
    grinch["pos"] = (8, 4)
    game.gifts.add((8, 5))
    step(game, "stay", "stay", "build_down")
    assert not game.drifts and grinch["snow"] == 3
    game.gifts.clear()
    other["pos"] = (8, 5)
    step(game, "stay", "stay", "build_down")
    assert not game.drifts and grinch["snow"] == 3
    other.update(pos=(8, 6), snow=3)
    step(game, "stay", "stay", "build_down", "stay", "stay", "build_up")
    assert game.drifts == {(8, 5): 3} and grinch["snow"] + other["snow"] == 3


def test_bases_and_theft(game):
    deer, elf, snow = game.players[:3]
    deer["gifts"], elf["gifts"] = 2, 3
    step(game)
    assert game.scores()["A"] == 120
    assert [e["kind"] for e in game.effects] == ["deliver", "deliver", "light"]
    snow["pos"] = (31, 30)
    game.teams["B"]["loose"] = 3
    step(game)
    assert game.scores()["B"] == 60 and snow["gifts"] == 0
    snow["pos"] = (5, 3)
    game.gifts.add(snow["pos"])
    game.players[3]["pos"] = (3, 3)
    step(game)
    assert snow["pos"] in game.gifts and snow["gifts"] == 0
    assert game.scores() == {"A": 100, "B": 61}
    assert game.effects[0]["kind"] == "steal"


@pytest.mark.parametrize("tick", [0, 120, 230])
def test_stock_is_visible_in_both_maps_but_is_not_new_loot(game, tick):
    game.tick = tick
    game.gifts = {(7, 4)}
    game.teams["A"]["loose"] = 3
    game.teams["B"]["loose"] = 1
    replay = game.replay_state()
    assert replay["gifts"] == [(7, 4)]
    for viewer in game.teams:
        field, heroes = game.map_view(viewer)
        markers = {(x, y) for x, col in enumerate(field) for y, ch in enumerate(col) if ch == "*"}
        assert markers - game.gifts == set().union(*(t["stock_cells"] for t in replay["teams"].values()))
        for owner, t in replay["teams"].items():
            x, y = t["home"]
            assert field[x][y] == "H"
            cells = set(t["stock_cells"])
            assert len(cells) == t["loose"] and cells.isdisjoint(heroes)
            assert all(forest.distance(pos, t["home"]) == 1 for pos in cells)
            assert all(game.bases_for(viewer)[pos] == owner for pos in cells)
    # Moving onto our own stock cannot pick it up or score it again.
    game.players[0]["pos"] = replay["teams"]["A"]["stock_cells"][0]
    step(game)
    assert not game.players[0]["gifts"] and game.scores()["A"] == 60
    assert not any(e["kind"] in {"pickup", "deliver", "steal"} for e in game.effects)
    game.players[0]["gifts"] = 1
    step(game)
    assert game.scores()["A"] == 100 and not game.stock_cells()["A"]
    assert not any(game.map_view("A")[0][x][y] == "*" for x, y in game.stock_slots["A"])
    game.players[0]["pos"] = game.stock_cells()["B"][0]
    step(game)
    assert game.players[0]["gifts"] == 1 and not game.stock_cells()["B"]
    assert [e["kind"] for e in game.effects] == ["steal"]


def test_fireworks_share_one_wide_shot_after_the_volley():
    delivery = {"kind": "deliver"}
    lights = [{"kind": "light", "pos": pos} for pos in [(2, 2), (30, 30)]]
    hit = {"kind": "flight", "impact": "hit"}
    assert forest.replay_hold_ms([delivery], None) == 0
    assert forest.replay_hold_ms([delivery, lights[0]], None) == forest.FIREWORK_HOLD_MS
    assert forest.replay_hold_ms(lights, None) == forest.FIREWORK_HOLD_MS
    assert forest.replay_hold_ms([hit, *lights], None) == 1400 - forest.FRAME_MS + forest.FIREWORK_HOLD_MS
    assert forest.replay_hold_ms([hit, hit, *lights], None) == 2000
    assert forest.replay_hold_ms(lights, "star") == forest.STAR_HOLD_MS
    assert forest.replay_hold_ms([hit, hit, *lights], "star") == 2000


def test_crowded_cabin_preserves_heroes_over_the_reserve():
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABC"], "crowd")
    game.teams["A"]["loose"] = 3
    ring = game.stock_slots["A"]
    for p, q in zip(game.players, ring):
        p["pos"] = q
    field, players = game.map_view("B")
    assert all(field[x][y] in "DEG" for x, y in ring)
    assert sum(players[pos]["under"] == "*" for pos in ring) == 3
    assert sum(players[pos]["under"] == "b" for pos in ring) == 5


@pytest.mark.parametrize("second_gifts,winners", [(0, ["A"]), (1, ["A", "B"]), (2, ["B"])])
def test_fourth_light_finishes_after_every_deposit(game, monkeypatch, second_gifts, winners):
    for t in game.teams.values():
        t.update(lights=3, loose=3)
    game.players[0]["gifts"] = 1
    game.players[3]["gifts"] = second_gifts
    monkeypatch.setattr(forest, "Match", lambda *_: game)
    result = forest.run()
    assert result["metrics"] == dict(
        turns=1, finish_reason="star", winner_team_ids=winners, is_tie=len(winners) == 2
    )
    assert [item["phase"] for item in result["frames"]] == ["running", "finished"]
    first, last = (item["frame"] for item in result["frames"])
    assert first["turns_left"] == last["turn_limit"] == 330 and first["finish_reason"] is None
    assert last["tick"] == 1 and last["turns_left"] == last["event_left"] == 0
    assert last["next_event"] is None and last["winning_lights"] == 4
    assert last["replay_hold_ms"] == forest.STAR_HOLD_MS
    assert last["scores"] == result["scores"] == {"A": 400, "B": [360, 400, 420][second_gifts]}
    assert last["teams"]["A"]["lights"] == 4 and not last["teams"]["A"]["stock_cells"]
    assert result.get("tie_resolution") == ("explicit_tie" if second_gifts == 1 else None)
    step(game, "right")
    assert game.tick == 1 and game.scores() == result["scores"]


@pytest.mark.parametrize("tick", [79, 149, 229, 329])
def test_star_ends_on_played_board_without_next_weather_or_refills(game, tick):
    game.tick = tick
    game.teams["A"].update(lights=3, loose=3)
    game.players[0]["gifts"] = 1
    prior = game.replay_state()
    step(game)
    result = game.replay_state()
    assert result["tick"] == tick + 1 and result["finish_reason"] == "star"
    assert result["event"] == prior["event"] and result["bell"] == prior["bell"]
    assert result["teams"]["A"]["base_zones"] == prior["teams"]["A"]["base_zones"]
    assert [e["kind"] for e in game.effects] == ["deliver", "light"]


def test_projectile_freeze_and_immunity(game):
    game.gifts.clear()
    snow, victim = game.players[2:4]
    snow.update(pos=(8, 2), snow=5)
    victim.update(pos=(12, 1), gifts=2)
    step(game, "stay", "stay", "shoot_right", "down")
    assert game.effects[-1]["start"] == (12, 2) and game.effects[-1]["pos"] == victim["pos"]
    base = victim["pos"]
    assert game.bases[base] == "B" and victim["frozen"] and not victim["gifts"]
    assert len(game.gifts) == 2
    assert all(forest.distance((12, 2), q) == 1 for q in game.gifts)
    assert [e["kind"] for e in game.effects] == ["flight", "drop", "drop", "return"]
    assert game.effects[0]["impact"] == "hit" and game.effects[0]["pos"] == (12, 2)
    snapshot = game.replay_state()
    assert snapshot["players"][2]["hits"] == 1
    assert "hits" not in game.map_view("A")[1][snow["pos"]]
    assert victim["frozen"] == 3 and victim["immune"] == 6
    for turns_left in (2, 1, 0):
        step(game, "stay", "stay", "stay", "up")
        assert victim["pos"] == base and victim["frozen"] == turns_left
    # Two playable turns with a shield and a third hit without it.
    victim["pos"] = (9, 2)
    for _ in range(2):
        step(game, "stay", "stay", "shoot_right")
        assert game.effects[0]["impact"] == "shield" and not victim["frozen"]
        assert game.replay_state()["players"][2]["hits"] == 1
    step(game, "stay", "stay", "shoot_right")
    assert victim["frozen"] == 3 and game.bases[victim["pos"]] == "B"
    assert game.replay_state()["players"][2]["hits"] == 2
    assert snapshot["players"][2]["hits"] == 1


@pytest.mark.parametrize(("initiative", "skipped"), [(False, 3), (True, 2)])
def test_ice_countdown_stops_exactly_the_skipped_bot_calls(initiative, skipped):
    game = forest.Match(
        [dict(team_id=t, codes_by_slot={}, initiative=initiative and t == "B") for t in "AB"], 1
    )
    victim = game.players[3]
    victim["pos"] = (10, 2)
    game.hit(victim)
    home = victim["pos"]
    calls = []

    def choose(tick, x, y, field, state):
        calls.append(tick)
        return "up"

    game.bots[3].choose = choose
    for left in range(skipped, 0, -1):
        assert game.replay_state()["players"][3]["frozen"] == left
        assert game.map_view("A")[1][home]["frozen"] == left
        game.step(game.actions())
        assert not calls and victim["pos"] == home
    assert game.replay_state()["players"][3]["frozen"] == 0
    game.step(game.actions())
    assert calls == [skipped] and victim["pos"] == (home[0], home[1] + 1)


def test_initiative_shortens_only_the_teams_first_freeze_and_keeps_two_shield_turns():
    game = forest.Match(
        [dict(team_id=t, codes_by_slot={}, initiative=t == "B") for t in "AB"], 1
    )
    game.gifts.clear()
    first, second, victim, ally = game.players[1:5]
    first.update(pos=(8, 2), snow=2)
    second.update(pos=(8, 3), snow=6)
    victim.update(pos=(10, 2), gifts=2)
    ally.update(pos=(10, 3))
    # Hitting the shield cannot consume the bonus.
    ally["immune"] = 2
    step(game, "stay", "stay", "shoot_right")
    assert game.initiative == "B" and not ally["frozen"]
    assert game.replay_state()["teams"]["B"]["initiative"]
    assert "initiative" not in game.turn_info()["teams"]["B"]
    step(game, "stay", "shoot_right", "shoot_right")
    assert game.initiative is None and not victim["gifts"] and len(game.gifts) == 2
    assert "initiative" not in game.replay_state()["teams"]["B"]
    assert game.bases[victim["pos"]] == "B"
    assert (victim["frozen"], victim["immune"]) == (2, 5)
    assert (ally["frozen"], ally["immune"]) == (3, 6)
    assert [cue["slot"] for cue in game.effects if cue["kind"] == "initiative"] == ["p1"]
    for left in (1, 0):
        step(game)
        assert (victim["frozen"], ally["frozen"]) == (left, left + 1)
    victim["pos"] = (9, 3)
    for _ in range(2):
        step(game, "stay", "stay", "shoot_right")
        assert game.effects[0]["impact"] == "shield" and not victim["frozen"]
    step(game, "stay", "stay", "shoot_right")
    assert (victim["frozen"], victim["immune"]) == (3, 6)


def test_two_grinches_keep_individual_hit_totals_on_a_shared_target(game):
    game.gifts.clear()
    first, second, victim = game.players[1:4]
    first.update(role="grinch", pos=(7, 3), snow=2, max_snow=10, capacity=0)
    second.update(pos=(6, 3), snow=2)
    victim.update(pos=(9, 3), gifts=1)
    step(game, "stay", "shoot_right", "shoot_right")
    shots = [cue for cue in game.effects if cue["kind"] == "flight"]
    assert [(s["team_id"], s["slot"], s["impact"]) for s in shots] == [("A", "p2", "hit"), ("A", "p3", "hit")]
    assert [p["hits"] for p in game.replay_state()["players"][1:3]] == [1, 1]
    assert sum(cue["kind"] == "return" for cue in game.effects) == 1
    assert sum(cue["kind"] == "drop" for cue in game.effects) == 1
    game.players[4].update(pos=(10, 3))
    step(game, "stay", "shoot_down", "shoot_right")
    assert [p["hits"] for p in game.replay_state()["players"][1:3]] == [1, 2]


def test_forest_timing_matches_the_lobby_and_local_replay():
    from game_catalog.infrastructure.manifest_loader import load_game_manifest

    manifest = load_game_manifest(root / "manifest.yaml")
    assert manifest.team_play.frame_ms == forest.FRAME_MS == 457
    assert forest.volley_hold_ms([{"impact": "hit"}]) == 943
    renderer = (root / manifest.renderer_entrypoint).read_text(encoding="utf-8")
    assert f"const frameMs = {forest.FRAME_MS};" in renderer


@pytest.mark.parametrize(
    "impacts, extra",
    [
        ([], 0),
        (["miss"], 800 - forest.FRAME_MS),
        (["hit"], 1400 - forest.FRAME_MS),
        (["shield", "wall"], 1600 - forest.FRAME_MS),
        (["miss", "hit"], 2200 - forest.FRAME_MS),
        (["hit", "hit"], 2000),
        (["hit", "wall", "hit"], 2000),
        (["hit"] * 12, 2000),
    ],
)
def test_volley_timing_reserves_a_closeup_for_each_throw(impacts, extra):
    assert forest.volley_hold_ms([{"impact": value} for value in impacts]) == extra


def test_simultaneous_throws_hit_after_movement_and_never_retarget(game):
    game.gifts.clear()
    elf, grinch, front, behind = game.players[1:5]
    elf.update(pos=(6, 3), snow=1)
    grinch.update(pos=(5, 3), snow=1)
    front.update(pos=(11, 4), gifts=1)
    behind.update(pos=(12, 3), snow=1)
    # Both throws hit the same courier. Returning the courier early would expose the elf behind it.
    step(game, "stay", "shoot_right", "shoot_right", "up", "shoot_left")
    assert [c["impact"] for c in game.effects if c["kind"] == "flight"] == ["hit", "hit", "miss"]
    assert [c.get("target") for c in game.effects if c["kind"] == "flight"] == [
        {"team_id": "B", "slot": "p1"}, {"team_id": "B", "slot": "p1"}, None,
    ]
    assert sum(c["kind"] == "return" for c in game.effects) == 1
    assert sum(c["kind"] == "drop" for c in game.effects) == 1
    assert game.bases[front["pos"]] == "B" and not behind["frozen"]


@pytest.mark.parametrize("tick", [0, 4])
def test_crossfire_is_independent_of_turn_priority(game, tick):
    game.tick = tick
    a, b = game.players[1], game.players[4]
    a.update(pos=(6, 1), snow=1)
    b.update(pos=(11, 1), snow=1)
    step(game, "stay", "shoot_right", "stay", "stay", "shoot_left")
    assert a["frozen"] and b["frozen"] and a["snow"] == b["snow"] == 0
    assert {cue["start"] for cue in game.effects if cue["kind"] == "flight"} == {(6, 1), (11, 1)}
    for cue in game.effects:
        if cue["kind"] == "flight":
            other = "B" if cue["team_id"] == "A" else "A"
            assert cue["target"] == {"team_id": other, "slot": "p2"}
    assert game.bases[a["pos"]] == "A" and game.bases[b["pos"]] == "B"
    snapshot = game.replay_state()
    assert snapshot["players"][1]["hits"] == snapshot["players"][4]["hits"] == 1


@pytest.mark.parametrize("tick", [19, 20, 39, 40, 59, 60, 99, 100, 119, 120, 139, 140, 149, 150, 169, 170])
def test_weather_in_player_records_matches_the_action_this_turn(game, tick):
    game.tick = tick
    windy = 40 <= tick < 60 or 150 <= tick < 170
    snowing = 20 <= tick < 40 or 100 <= tick < 120
    for p, snow in zip(game.players, (0, 2, 8, 0, 3, 10), strict=True):
        p["snow"] = snow
    reaches = [0, 7, 10] * 2 if windy else [0, 5, 8] * 2
    gains = [0, 1, 2 if snowing else 1, 0, 0, 0]
    captured = []

    def observe(tick, x, y, field, state):
        by_slot = {(p["team_id"], p["slot"]): p for p in state["players"].values()}
        heroes = [by_slot[p["team_id"], p["slot"]] for p in game.players]
        captured.append([(p["reach"], p["collect_gain"]) for p in heroes])
        return "collect"

    for bot in game.bots:
        bot.choose = observe
    moves = game.actions()
    expected = list(zip(reaches, gains, strict=True))
    assert captured == [expected] * len(game.players)
    snapshot = game.replay_state()
    assert [(p["reach"], p["collect_gain"]) for p in snapshot["players"]] == expected
    game.step(moves)
    assert [p["snow"] - old["snow"] for p, old in zip(game.players, snapshot["players"], strict=True)] == gains


def test_one_bot_uses_current_reach_and_collect_gain_without_reading_weather():
    code = """
def make_move(x, y, field, state):
    me = state["players"][x, y]
    if me["snow"] and me["reach"] >= 6:
        return "shoot_right"
    if me["collect_gain"] == 2:
        return "collect"
    return "stay"
"""
    game = forest.Match([dict(team_id=t, codes_by_slot={"p2": code}) for t in "AB"], 1)
    elf, victim = game.players[1], game.players[3]
    elf["pos"], victim["pos"] = (6, 1), (12, 1)
    game.tick = 39
    game.step(game.actions())
    assert elf["snow"] == 2
    game.step(game.actions())
    assert elf["snow"] == 1 and victim["frozen"] == forest.FREEZE_TURNS
    game.tick = 60
    assert game.actions()[1] == "stay"


def test_frozen_collect_gain_is_zero_until_the_first_playable_turn(game):
    game.tick = 20
    elf = game.players[1]
    elf["frozen"] = 1
    assert game.map_view("B")[1][elf["pos"]]["collect_gain"] == 0
    step(game, "stay", "collect")
    assert elf["snow"] == 0 and not elf["frozen"]
    assert game.map_view("B")[1][elf["pos"]]["collect_gain"] == 2


@pytest.mark.parametrize("tick,reach", [(0, 5), (40, 7)])
def test_moving_out_of_and_into_range_uses_final_position(game, tick, reach):
    game.tick = tick
    elf, victim = game.players[1], game.players[3]
    elf.update(pos=(6, 1), snow=2)
    victim["pos"] = (6 + reach, 1)
    step(game, "stay", "shoot_right", "stay", "right")
    assert not victim["frozen"] and victim["pos"] == (7 + reach, 1)
    assert game.effects[0]["impact"] == "miss" and game.effects[0]["pos"] == (6 + reach, 1)
    step(game, "stay", "shoot_right", "stay", "left")
    assert victim["frozen"] and game.effects[0]["impact"] == "hit"
    assert game.effects[0]["pos"] == (6 + reach, 1) and game.bases[victim["pos"]] == "B"


def test_side_step_dodges_a_shot_unless_the_move_is_blocked(game):
    game.gifts.clear()
    elf, victim = game.players[1], game.players[3]
    elf.update(pos=(4, 2), snow=3)
    victim.update(pos=(7, 2), gifts=1)
    step(game, "stay", "shoot_right", "stay", "down")
    assert victim["pos"] == (7, 3) and victim["gifts"] == 1
    assert game.effects[0]["impact"] == "miss" and not victim["frozen"]
    victim["pos"] = (7, 2)
    game.drifts[7, 3] = 3
    step(game, "stay", "shoot_right", "stay", "down")
    assert victim["frozen"] and game.effects[0]["pos"] == (7, 2)


def test_no_delivery_or_pickup_before_instant_hit_on_arrival(game):
    game.gifts.clear()
    shooter, victim = game.players[2:4]
    shooter.update(pos=(9, 2), snow=2)
    game.gifts.add((11, 2))
    victim["pos"] = (11, 1)
    step(game, "stay", "stay", "shoot_right", "down")
    assert victim["frozen"] and (11, 2) in game.gifts
    assert [c["kind"] for c in game.effects] == ["flight", "return"]
    game.players[5]["pos"] = (31, 31)
    shooter["pos"] = (26, 29)
    victim.update(pos=(29, 28), gifts=2, immune=0, frozen=0)
    step(game, "stay", "stay", "shoot_right", "down")
    assert victim["pos"] == (29, 29) and victim["frozen"] and not victim["gifts"]
    assert game.scores()["B"] == 0 and not any(c["kind"] == "return" for c in game.effects)


def test_throw_sees_wall_even_if_elf_digs_it_out_that_turn(game):
    game.gifts.clear()
    elf, grinch, victim = game.players[1:4]
    elf["pos"] = (11, 3)
    grinch.update(pos=(6, 2), snow=1)
    victim["pos"] = (14, 2)
    game.drifts[11, 2] = 1
    step(game, "stay", "dig_up", "shoot_right")
    assert not game.drifts and not victim["frozen"] and game.effects[0]["impact"] == "wall"


def test_diagonal_shot_corner_and_direct_hit(game):
    elf, defender, victim = game.players[1:4]
    elf.update(pos=(5, 1), snow=2)
    defender.update(pos=(8, 1), snow=2)
    victim.update(pos=(10, 3), gifts=1)
    game.drifts[(9, 1)] = 3
    step(game, "stay", "shoot_down_right", "shoot_down_right")
    assert elf["snow"] == 2 and defender["snow"] == 1
    assert game.effects[0]["impact"] == "wall"
    assert victim["gifts"] == 1
    game.drifts.clear()
    step(game, "stay", "stay", "shoot_down_right")
    assert victim["frozen"] and defender["snow"] == 0
    assert game.effects[0]["impact"] == "hit"
    defender.update(pos=(9, 1), snow=3)
    game.players[4].update(pos=(6, 1), snow=2)
    step(game, "stay", "shoot_right")
    assert game.players[4]["frozen"] and game.players[4]["snow"] == 2
    assert game.bases[game.players[4]["pos"]] == "B"


def test_full_home_returns_to_nearest_free_tile():
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"], 2)
    victim, *others = game.players
    victim.update(pos=(11, 1), gifts=2)
    base = [p for p, owner in game.bases.items() if owner == "A"]
    for p, pos in zip(others, base):
        p["pos"] = pos
    game.hit(victim)
    assert forest.distance(victim["pos"], game.teams["A"]["home"]) == 2
    assert len({p["pos"] for p in game.players}) == 12
    assert all(p not in game.bases for p in game.gifts)


def test_collect_limits_and_replay_effects(game):
    game.tick = 20
    elf, defender = game.players[1:3]
    elf["snow"], defender["snow"] = 2, 8
    step(game, "collect", "collect", "collect")
    assert (elf["snow"], defender["snow"]) == (3, 10)
    assert sorted(game.effects, key=lambda e: e["count"]) == [
        dict(kind="collect", pos=elf["pos"], count=1),
        dict(kind="collect", pos=defender["pos"], count=2),
    ]
    assert "effects" not in game.turn_info()
    step(game, "collect", "collect", "collect")
    assert game.effects == []
    game.players[0]["pos"] = q = next(iter(game.gifts))
    step(game)
    assert game.effects == [dict(kind="pickup", pos=q)]
    step(game)
    step(game)
    assert sum(e["kind"] == "spawn" for e in game.effects) == 1


@pytest.mark.parametrize("teams", [2, 3, 4])
def test_blizzard_forecast_distribution_and_conservation(teams):
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"[:teams]], "gust")
    for tick in (80, 170, 210):
        game.tick = tick - 1
        assert game.turn_info()["next_event"] == "blizzard" and game.turn_info()["event_left"] == 1
        before = game.gifts.copy()
        step(game)
        assert game.turn_info()["event"] == "blizzard"
        moves = [cue for cue in game.effects if cue["kind"] == "scatter"]
        parcels = {cue["pos"] for cue in moves}
        assert len(moves) == len(parcels) == 2 * teams
        for group in (moves[:teams], moves[teams:]):
            assert [m["pos"] for m in group] == [forest.rotate(group[0]["pos"], c) for c in game.corners]
        assert all(m["start"] in before.intersection(game.plaza) for m in moves)
        assert all(forest.distance(q, forest.CENTER) < 11 for q in parcels)
        assert not parcels.intersection(before | set(game.plaza) | set(game.bases))
        assert all(game.clear(q) and not game.at(q) for q in parcels)
        created = sum(e["kind"] == "spawn" for e in game.effects)
        assert len(game.gifts) == len(before) + created
        step(game)
        assert not game.effects
        game.spawn(12)


def test_blizzard_avoids_occupied_tiles_and_incomplete_groups(game):
    game.gifts = set(game.plaza[:4])
    game.players[0].update(pos=game.plaza[0], gifts=2)
    game.teams["A"].update(loose=3, lights=1)
    before = game.scores()
    game.scatter()
    assert len(game.effects) == 2 and len(game.gifts) == 4
    assert game.plaza[0] in game.gifts and game.scores() == before
    game.scatter()
    assert len(game.effects) == 2
    game.gifts = set(game.plaza)
    game.drifts = {
        p: 3 for p in forest.ALL if 6 <= p[0] <= 12 and 7 <= p[1] < forest.N // 2 and game.clear(p)
    }
    game.effects.clear()
    game.scatter()
    assert not game.effects and game.gifts == set(game.plaza)


def test_illustrated_guide_uses_assets_served_with_the_game(client):
    guide = (root / "player_guide_ru.md").read_text()
    urls = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", guide)
    assert {
        "match", "fair", "lights", "deer", "elf", "grinch", "drift3", "drift2", "drift1",
        "editor", "field", "delivery", "salute", "diagonal", "dig", "gates", "build",
        "shot", "shield", "blizzard", "stats", "lineup", "steal", "fairs", "console", "check-turn", "check-route",
    } <= {Path(url).stem for url in urls}
    for url in urls:
        assert url.startswith("renderer/guide/") and (root / url).is_file()
        image = client.get("/api/v1/renderers/enchanted_forest_v1/" + url)
        assert image.status_code == 200 and image.headers["content-type"] == "image/webp"
        assert image.content[8:12] == b"WEBP"
    preview = json.loads((root / "renderer/preview.json").read_text())["frame"]
    assert f"Ход {preview['tick']}." in guide and len(preview["teams"]) == 4
    assert (8, 5) in {(x, y) for x, y, hp, _, owner in preview["drifts"] if hp == 3 and owner in preview["teams"]}


def test_all_commands_are_listed_in_the_guide():
    guide = (root / "player_guide_ru.md").read_text()
    table = guide.split("| Действие | Кто может | Команды |", 1)[1].split("\n\n", 1)[0]
    by_role = {}
    for line in table.strip().splitlines()[1:]:
        action, roles, commands = (cell.strip() for cell in line.strip("|").split("|"))
        assert action and roles
        for command in re.findall(r"`([a-z_]+)`", commands):
            assert command not in by_role
            by_role[command] = roles
    assert set(by_role) == forest.COMMANDS
    assert by_role == {
        "stay": "Все",
        "collect": "Эльф и Гринч",
        **{d: "Все" if d in forest.CARDINAL else "Олень" for d in forest.DIRECTIONS},
        **{"shoot_" + d: "Эльф и Гринч" if d in forest.CARDINAL else "Гринч" for d in forest.DIRECTIONS},
        **{"build_" + d: "Гринч" for d in forest.CARDINAL},
        **{"dig_" + d: "Эльф" for d in forest.CARDINAL},
    }


def test_guide_lists_every_event_start(game):
    guide = (root / "player_guide_ru.md").read_text()
    table = guide.split("| Событие | Начало периода | Что меняется |", 1)[1].split("\n\n", 1)[0]
    starts = []
    for row in table.strip().splitlines()[1:]:
        _, label, ticks, _, _ = row.split("|")
        event = label.split("`")[1]
        starts.extend((int(tick), event) for tick in ticks.split(","))
    actual = []
    for tick in range(forest.LIMIT):
        state = game.turn_info()
        if state["bell"] > len(actual):
            actual.append((tick, state["event"]))
        step(game)
    assert sorted(starts) == actual


def test_guide_gift_counts_match_opening_capacity_and_refill():
    guide = (root / "player_guide_ru.md").read_text()
    assert "по два подарка у каждой базы и ещё восемь на серединах сторон" in guide
    assert "На поляне лежат по два подарка на команду" in guide
    table = guide.split("| Команд | Прирост | Предел | В звездопад |", 1)[1].split("\n\n", 1)[0]
    rows = [list(map(int, re.findall(r"\d+", line))) for line in table.splitlines()[2:]]
    assert [row[0] for row in rows] == [2, 3, 4]
    for teams, batch, limit, starfall_limit in rows:
        game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"[:teams]], "guide")
        assert len(game.gifts.difference(game.plaza)) == 2 * teams + 8
        assert len(game.gifts.intersection(game.plaza)) == 2 * teams
        game.gifts.clear()
        for _ in range(5):
            step(game)
        assert len(game.gifts) == batch
        game.spawn(len(game.plaza))
        assert len(game.gifts) == limit
        game.tick = 59
        game.gifts.clear()
        step(game)
        assert len(game.gifts) == 2 * batch
        game.spawn(len(game.plaza))
        assert len(game.gifts) == starfall_limit


def test_downloaded_turn_can_be_used_to_run_a_bot_locally(monkeypatch, tmp_path):
    guide = (root / "player_guide_ru.md").read_text()
    example = re.search(r"```json\n(.*?)\n```", guide, re.S)[1]
    (tmp_path / "example.json").write_text(example)
    monkeypatch.chdir(tmp_path)
    gift = re.search(r"## 🎁 Поиск подарка.*?```python\n(.*?)\n```", guide, re.S)[1]
    loader = re.findall(r"```python\n(.*?)\n```", guide, re.S)[-1]
    output = []
    env = {"print": output.append}
    exec(gift, env)
    exec(loader, env)
    assert output == ["right"]
    state = env["state"]
    assert state["players"][3, 2]["role"] == "deer" and state["teams"]["A"]["home"] == (2, 2)
    assert state["bases"][3, 2] == "A" and state["bases"][29, 31] == "B"
    assert (2, 2) not in state["bases"] and len(state["bases"]) == 16
    assert state["drift_turns"][8, 5] == 44 and env["turn"]["field"][8][5] == "."
    assert state["drift_turns"][6, 4] == 44 and env["turn"]["field"][6][4] == "3"


def test_documented_example_and_preview():
    guide = (root / "player_guide_ru.md").read_text()
    diagram, checks, illustration = re.search(r"```grid \(3, 2\)\n(.*?)\n```", guide, re.S)[1].split("\n\n")
    assert illustration.endswith("](renderer/guide/field.webp)")
    snippets = re.findall(r"```python\n(.*?)\n```", guide, re.S)
    template = (root / "templates/p1.py").read_text()
    for slot in ("p2", "p3"):
        assert (root / f"templates/{slot}.py").read_text() == template
    preview = json.loads((root / "renderer/preview.json").read_text())["frame"]
    assert preview["size"] == forest.N
    assert preview["tick"] + preview["turns_left"] == forest.LIMIT
    assert all(p == forest.player_view(p, preview["event"]) for p in preview["players"])
    game = forest.Match([dict(team_id=t, codes_by_slot={"p1": template}) for t in "AB"], "guide-15")
    # Bring the opposing Grinch into the same 10 × 7 fragment as our gate.
    gate = ["right"] * 5 + ["down"]
    deliver = ["left"] * 4 + ["right"] * 4
    approach = ["up"] * 26 + ["left"] * 23
    for own, courier, rival in zip_longest(gate, deliver, approach, fillvalue="stay"):
        step(game, "stay", "stay", own, courier, "stay", rival)
    for action in ["collect"] * 3 + ["build_down"]:
        step(game, "stay", "stay", action, "stay", "stay", action)
    assert game.tick == 53 and game.drift_owners == {(8, 5): "A", (6, 4): "B"}
    field, players = game.map_view("A")
    assert diagram == "\n".join("".join(row) for row in zip(*field))
    assert len(field) == 33 and all(len(column) == 33 for column in field)
    assert field[3][2] == field[29][30] == "D" and field[7][2] == "*"
    assert field[31][31] == "*" and game.teams["B"]["loose"] == 1
    assert (31, 31) not in game.gifts and game.bases_for("A")[31, 31] == "B"
    assert field[7][5] == "#" and field[8][5] == "." and field[5][8] == "#"
    assert field[6][4] == "3"
    opposing, _ = game.bot_view("B")
    assert opposing[24][27] == "3" and opposing[26][28] == "."
    sample = json.loads(re.search(r"```json\n(.*?)\n```", guide, re.S)[1])
    captured = {}

    def capture(tick, x, y, field, state):
        captured.update(x=x, y=y, field=field, state=state)
        return "stay"

    game.bots[0].choose = capture
    game.actions()
    for key in ("players", "drift_turns", "bases"):
        captured["state"][key] = {str(k): v for k, v in captured["state"][key].items()}
    assert sample == json.loads(json.dumps(captured))
    assert players[3, 2]["team_id"] != players[29, 30]["team_id"]
    assert players[3, 2]["under"] == "b"
    lines = checks.splitlines()
    assert lines.pop(1).split(maxsplit=1) == ["DEG", '{pos} in state["players"]']
    for line, symbols in zip(lines, ("DEG", "*", "123", "#123", "#HT123"), strict=True):
        check, expression = line.split(maxsplit=1)
        operator = "==" if symbols == "*" else "in"
        assert check == symbols and expression == f'field[{{x}}][{{y}}] {operator} "{symbols}"'
    right, sizes, inspect_deer, record, find_deer, gift, home, shoot, build, local, _ = snippets
    assert json.loads(record) == players[3, 2]
    messages = []
    state = {**game.turn_info(), "players": players, "bases": game.bases_for("A")}
    env = dict(x=3, y=2, field=field, state=state, print=lambda *args: messages.append(args))
    exec(sizes, env)
    assert (env["width"], env["height"], env["cell"]) == (33, 33, "D")
    for code in (inspect_deer, find_deer, home):
        exec(code, env)
    assert (env["home_x"], env["home_y"]) == (2, 2) and env["on_base"]
    assert messages == [("deer", 0), ("Олень соперника", 29, 30, "Подарков", 0)]
    empty = [["."] * 33 for _ in range(33)]
    exec(inspect_deer, {**env, "field": empty, "state": {"players": {}}})
    assert len(messages) == 2
    for code in (right, gift):
        exec(code, env)
        assert env["make_move"](3, 2, field, state) == "right"
    exec(local, env)
    assert messages[-2:] == [("right",), ("stay",)]
    exec(shoot, env)
    shoot_right = env["make_move"]
    assert shoot_right(2, 3, field, state) == "collect"
    elf = {"team_id": "A", "snow": 1, "reach": 5}
    shot_state = dict(drift_turns={}, event="quiet", players={(0, 0): elf, (3, 0): {"team_id": "B"}})
    assert shoot_right(0, 0, [[c] for c in "E.*D"], shot_state) == "shoot_right"
    shot_state["drift_turns"][2, 0] = 44
    assert shoot_right(0, 0, [[c] for c in "E..D"], shot_state) == "stay"
    shot_state["drift_turns"].clear()
    for wall in "#HT123":
        assert shoot_right(0, 0, [[c] for c in "E." + wall + "D"], shot_state) == "stay"
    elf["reach"] = 7
    line = [["E"]] + [["."] for _ in range(7)] + [["D"]]
    shot_state = dict(drift_turns={}, event="tailwind", players={(0, 0): elf, (8, 0): {"team_id": "B"}})
    assert shoot_right(0, 0, line, shot_state) == "stay"
    shot_state["players"][7, 0] = shot_state["players"].pop((8, 0))
    line.pop(1)
    assert shoot_right(0, 0, line, shot_state) == "shoot_right"
    exec(build, env)
    grinch = {"players": {(8, 6): {"snow": 3}}, "drift_turns": {(8, 5): 44}}
    assert env["make_move"](8, 6, field, grinch) == "stay"
    grinch["drift_turns"].clear()
    assert env["make_move"](8, 6, empty, grinch) == "build_up"
    game = forest.Match([dict(team_id=t, codes_by_slot={"p1": template}) for t in "AB"], "guide-15")
    for _ in range(4):
        assert game.actions()[0] == "right"
        step(game, "right")
    assert game.players[0]["gifts"] == 1
    game.players[0]["pos"] = (7, 4)
    assert game.actions()[0] == "right"
    for q in ((4, 5), (forest.N - 1, 2)):
        game.players[0]["pos"] = q
        assert game.actions()[0] == "stay"
    assert not [e for e in game.events if e["team_id"] == "A" and e["slot_key"] == "p1"]


def test_map_dictionary_handles_duplicate_roles_covered_gifts_and_drifts(game):
    for p in game.players:
        p["role"] = "deer"
    game.players[0]["pos"] = point = next(iter(game.gifts))
    game.drifts = {(8, 5): 3, (18, 5): 2, (19, 5): 1}
    field, players = game.map_view("A")
    assert isinstance(field, list) and all(isinstance(column, list) for column in field)
    assert sum(column.count("D") for column in field) == 6
    assert players[point]["under"] == "*" and "pos" not in players[point]
    assert field[8][5] == "3" and field[18][5] == "2" and field[19][5] == "1"
    for p in game.players:
        x, y = p["pos"]
        assert field[x][y] == "D"
        assert players[x, y]["team_id"] == p["team_id"] and players[x, y]["slot"] == p["slot"]


def test_each_program_receives_independent_columns_players_and_base_cells():
    codes = {
        "p1": """def make_move(x, y, field, state):
    assert isinstance(field, list) and isinstance(field[x], list) and field[x][y] == "D"
    assert field[7][5] == "#" and field[7][2] == "*"
    field[7][5] = "."
    field.clear()
    assert not set(state).intersection({"me", "walls", "gifts", "drifts"})
    state["players"][(x, y)]["gifts"] = 99
    state["teams"].clear()
    state["bases"].clear()
    return "right" """,
        "p2": """def make_move(x, y, field, state):
    assert field[x][y] == "E" and field[7][5] == "#"
    assert state["bases"][x, y] == state["players"][x, y]["team_id"]
    assert len(state["teams"]) == 2 and len(state["players"]) == 6
    assert all(p["gifts"] == 0 for p in state["players"].values())
    return "collect" """,
        "p3": """def make_move(x, y, field, state):
    assert state["players"][x, y]["role"] == "grinch"
    assert field[2][2] == "H" and len(state["bases"]) == 16
    assert not state["drift_turns"]
    state["players"].clear()
    return "left" """,
    }
    game = forest.Match([dict(team_id=t, codes_by_slot=codes) for t in "AB"], "guide-15")
    assert game.actions() == ["right", "collect", "left", "left", "collect", "right"]
    assert not game.events and not game.players[0]["gifts"]
    assert len(game.bases_for("A")) == len(game.bases_for("B")) == 16


def test_dataclass_coordinates_and_memory_are_private_to_each_program():
    code = '''import dataclasses as dc
import typing
from dataclasses import dataclass, field
from typing import ClassVar, Optional, Set, TypedDict

class Player(TypedDict):
    team_id: str

@dataclass(frozen=True, slots=True)
class Point:
    size: ClassVar[int] = 33
    x: int
    y: int

@dc.dataclass
class Route:
    start: Optional["Point"]
    visited: Set[Point] = field(default_factory=set)

route = Route(Point(2, 2))

def make_move(x: int, y: int, field: typing.List[typing.List[str]], state: dict) -> str:
    p = Point(x, y)
    me: Player = state["players"][x, y]
    assert me["team_id"] in state["teams"]
    assert dc.astuple(p) == (x, y)
    assert dc.asdict(route.start) == {"x": 2, "y": 2}
    assert dc.replace(p, x=2, y=2) == route.start
    assert not Route(p).visited
    if p in route.visited:
        return "right"
    route.visited.add(p)
    return "stay"
'''
    codes = dict.fromkeys(("p1", "p2", "p3"), code)
    game = forest.Match([dict(team_id=t, codes_by_slot=codes) for t in "AB"], "dataclasses")
    moves = game.actions()
    assert not game.events and moves == ["stay"] * 6
    game.step(moves)
    assert game.actions() == ["right"] * 3 + ["left"] * 3
    assert not game.events


def test_player_type_error_is_not_a_signal_to_repeat_the_move():
    code = "def make_move(x, y, field, state):\n    print('once')\n    return 1 + 'a'"
    game = forest.Match(
        [dict(team_id=t, codes_by_slot=dict.fromkeys(("p1", "p2", "p3"), code)) for t in "AB"], 1
    )
    assert game.actions() == ["stay"] * 6
    assert sum(e["type"] == "bot_print" for e in game.events) == 6
    assert sum("TypeError" in e["message"] for e in game.events) == 6


@pytest.mark.parametrize("teams, seed", [(2, 0), (2, 6), (3, 88), (4, 49)])
def test_demo_couriers_leave_the_gate(teams, seed):
    examples = {
        f"p{i}": (root / f"examples/{name}.py").read_text()
        for i, name in enumerate(("courier", "scout", "defender"), 1)
    }
    data = [dict(team_id=str(i), codes_by_slot=examples) for i in range(teams)]
    # Unlike a standalone worker, this process also holds the entire API test
    # suite. Collect its objects before the bots start their turn timers.
    gc.collect()
    result = forest.run({"participants": data, "seed": str(seed)})
    assert not result["events"]
    # Two opening parcels are not enough for a garland. Couriers must go on collecting.
    assert all(t["lights"] >= 1 for t in result["frames"][-1]["frame"]["teams"].values())
    assert sum(result["scores"].values()) >= 200 * teams
    frames = result["frames"]
    effects = [cue for frame in frames for cue in frame["frame"]["effects"]]
    assert any(e["kind"] == "build" for e in effects)
    # A defender can force a detour. In that case the wall melts untouched.
    assert any(e["kind"] in {"break", "melt"} for e in effects)
    # The renderer uses the player array for team colours and motion between frames.
    lineup = [(team["team_id"], slot) for team in data for slot in examples]
    hits = {}
    for frame in frames:
        state = frame["frame"]
        assert [(p["team_id"], p["slot"]) for p in state["players"]] == lineup
        shots = [e for e in state["effects"] if e["kind"] == "flight"]
        if state["finish_reason"] == "star":
            assert state["replay_hold_ms"] == max(forest.STAR_HOLD_MS, forest.volley_hold_ms(shots))
        elif any(e["kind"] == "light" for e in state["effects"]):
            assert state["replay_hold_ms"] == min(2000, forest.volley_hold_ms(shots) + forest.FIREWORK_HOLD_MS)
        elif shots:
            assert state["replay_hold_ms"] == forest.volley_hold_ms(shots)
        else:
            assert "replay_hold_ms" not in state
        for shot in shots:
            shooter = (shot["team_id"], shot["slot"])
            if shot["impact"] == "hit":
                hits[shooter] = hits.get(shooter, 0) + 1
        for p in state["players"]:
            if p["max_snow"]:
                assert p["hits"] == hits.get((p["team_id"], p["slot"]), 0)
    for i, p in enumerate(frames[0]["frame"]["players"]):
        if p["role"] == "grinch":
            continue
        path = [f["frame"]["players"][i]["pos"] for f in frames]
        for j in range(0, len(path) - 25, 5):
            assert len(set(path[j : j + 25])) > 2


def test_demo_elf_clears_a_blocked_gate():
    code = (root / "examples/scout.py").read_text()
    game = forest.Match([dict(team_id="A", codes_by_slot={"p2": code}), dict(team_id="B", codes_by_slot={})], "gate")
    game.players[1].update(pos=(8, 4), snow=1)
    game.gifts = {(8, 6)}
    game.drifts[8, 5] = 3
    game.thaw_at[8, 5] = 20
    for expected in ["dig_down"] * 3 + ["down", "down"]:
        commands = game.actions()
        assert commands[1] == expected
        game.step(commands)
    assert not game.drifts and game.players[1]["gifts"] == 1


@pytest.mark.parametrize("teams", [2, 3, 4])
def test_collected_opening_gift_is_never_replaced_outside_the_forest(teams):
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"[:teams]], "outskirts")

    def outside():
        return {p for p in game.gifts if forest.distance(p, forest.CENTER) > 11}

    remaining = outside()
    pickup = (16, 1)
    remaining.remove(pickup)
    game.players[0]["pos"] = pickup
    step(game)
    assert game.players[0]["gifts"] == 1
    assert outside() == remaining
    game.players[0]["pos"] = (3, 2)
    while game.tick < forest.LIMIT:
        step(game)
        assert outside() == remaining, game.tick


@pytest.mark.parametrize("teams", [2, 3, 4])
def test_opening_gifts_include_a_pair_on_every_side_and_two_per_active_base(teams):
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"[:teams]], "supply")
    pairs = {(16, 1), (16, 3), (29, 16), (31, 16), (16, 29), (16, 31), (1, 16), (3, 16)}
    outside = {p for p in game.gifts if forest.distance(p, forest.CENTER) > 11}
    first = {p for p in outside if p[1] < 5 and p[0] < forest.N // 2}
    assert len(first) == 2 and min(x for x, _ in first) <= 8 and max(x for x, _ in first) >= 10
    assert outside == pairs | {forest.rotate(p, corner) for p in first for corner in game.corners}
    assert len(outside) == 8 + 2 * teams
    assert len(game.gifts.intersection(game.plaza)) == 2 * teams
    assert game.gifts.isdisjoint(game.walls) and game.gifts.isdisjoint(game.bases)
    assert set(game.replay_state()["gifts"]) == game.gifts
    for tid in game.teams:
        field, _ = game.map_view(tid)
        assert all(field[x][y] == "*" for x, y in game.gifts)


@pytest.mark.parametrize("teams", [2, 3, 4])
def test_plaza_refill_scales_with_team_count(teams):
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"[:teams]], "supply")
    for tick, multiplier, limit in ((4, 1, 3), (64, 2, 4), (84, 1, 3), (194, 2, 4), (214, 1, 3)):
        game.gifts.clear()
        game.tick = tick
        step(game)
        assert len(game.gifts) == multiplier * ((teams + 1) // 2)
        game.spawn(100)
        assert len(game.gifts) == limit * teams
    game.gifts.update(game.plaza[:20])
    before = game.gifts.copy()
    game.spawn(100)
    assert game.gifts == before


@pytest.mark.parametrize("teams", [2, 3, 4])
@pytest.mark.parametrize("start", [60, 190])
def test_starfall_refills_a_full_plaza_until_the_blizzard(teams, start):
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"[:teams]], "stars")
    game.tick = start - 1
    game.gifts = set(game.plaza[: 3 * teams])
    step(game)
    assert game.tick == start and len(game.gifts) == 4 * teams
    assert sum(cue["kind"] == "spawn" for cue in game.effects) == teams
    while game.tick < start + 19:
        step(game)
        assert not game.effects

    step(game)
    assert game.turn_info()["event"] == "blizzard"
    assert len(game.gifts.difference(game.plaza)) == 2 * teams
    assert len(game.gifts.intersection(game.plaza)) == 2 * teams + (teams + 1) // 2
    game.spawn(100)
    assert len(game.gifts.intersection(game.plaza)) == 3 * teams


def test_fair_expands_to_each_gate_for_thirty_actions_only():
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"], "fair")
    game.tick = 119
    game.gifts = {(7, 4)}
    game.drifts[6, 4] = 3
    game.thaw_at[6, 4] = 135
    assert game.turn_info()["next_event"] == "big_bases" and len(game.bases) == 32
    step(game)
    assert game.tick == 120 and game.turn_info()["event"] == "big_bases"
    assert game.turn_info()["event_left"] == 30
    field, players = game.map_view("A")
    assert len(game.bases) == 44 * 4
    assert field[6][4] == "3" and field[7][4] == "*" and field[8][4] == "b"
    for i, key in enumerate("ABCD"):
        (rect,) = game.replay_state()["teams"][key]["base_zones"]
        entrance, gate = forest.rotate((8, 4), i), forest.rotate((8, 5), i)
        assert game.bases[entrance] == key and gate not in game.bases
        assert rect[0] <= entrance[0] <= rect[2] and rect[1] <= entrance[1] <= rect[3]
        assert game.teams[key]["home"] not in game.bases
    deer, elf, builder = game.players[:3]
    deer.update(pos=(8, 4), gifts=2)
    elf["pos"] = (7, 4)
    builder.update(pos=(8, 5), snow=3)
    assert game.map_view("A")[1][8, 4]["under"] == "b"
    step(game, "stay", "stay", "build_up")
    assert game.teams["A"]["loose"] == 3 and not elf["gifts"] and not deer["gifts"]
    deer["pos"] = (8, 3)
    step(game, "stay", "stay", "build_up")
    assert builder["snow"] == 3 and (8, 4) not in game.drifts
    for tick in range(122, 150):
        info = game.turn_info()
        assert info["tick"] == tick and info["bell"] == 7
        assert info["event"] == "big_bases" and info["next_event"] == "tailwind"
        assert info["event_left"] == 150 - tick and game.bases[8, 4] == "A"
        if tick < 149:
            step(game)
    deer["gifts"] = 1
    step(game)
    assert game.teams["A"]["lights"] == 1
    assert game.tick == 150 and len(game.bases) == 32 and (8, 4) not in game.bases
    deer["gifts"] = 1
    step(game, "stay", "stay", "build_up")
    assert deer["gifts"] == 1 and game.drifts[8, 4] == 3


@pytest.mark.parametrize("owner_first", [False, True])
@pytest.mark.parametrize("tick", [0, 120, 230])
def test_raids_take_only_loose_gifts_after_all_teams_deposit(game, tick, owner_first):
    game.gifts.clear()
    game.tick = tick
    owner, raider = game.players[::3]
    if not owner_first:
        owner, raider = raider, owner
    home = game.teams[owner["team_id"]]
    home["loose"] = 3
    a, b = ((8, 4), (3, 1)) if tick else ((3, 2), (3, 1))
    steps = 0 if owner_first else 2
    owner.update(pos=forest.rotate(a, steps), gifts=1)
    raider["pos"] = forest.rotate(b, steps)
    step(game)
    assert home["lights"] == 1 and not raider["gifts"]
    owner["gifts"] = 2
    step(game)
    assert home["lights"] == 1 and home["loose"] == 0 and raider["gifts"] == 2
    assert [c["kind"] for c in game.effects] == ["deliver", "steal"]


@pytest.mark.parametrize("teams", [2, 3, 4])
def test_final_fair_gives_each_team_two_arms_and_leaves_vacant_corners_neutral(teams):
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"[:teams]], "sectors")
    game.gifts.clear()
    game.tick = 229
    assert len(game.bases) == 8 * teams
    step(game)
    all_corners = set()
    for corner in range(4):
        sector = {
            forest.rotate((x, y), corner)
            for x in range(17)
            for y in range(16)
            if x < 5 or y < 5
        }
        assert len(sector) == 140 and sector.isdisjoint(all_corners)
        all_corners |= sector
        if corner not in game.corners:
            assert sector.isdisjoint(game.bases)
            continue
        key = list(game.teams)[game.corners.index(corner)]
        home = game.teams[key]["home"]
        zones = game.replay_state()["teams"][key]["base_zones"]
        assert sector == {
            (x, y)
            for a, b, u, v in zones
            for x in range(a, u + 1)
            for y in range(b, v + 1)
        }
        own = {q for q, owner in game.bases.items() if owner == key}
        assert own == sector - {home}
        field, heroes = game.map_view(key)
        visible = game.bases_for(key)
        assert {q for q, owner in visible.items() if owner == key} == own
        for other, t in game.teams.items():
            if other != key:
                assert {q for q, owner in visible.items() if owner == other} == {
                    q for q in forest.ALL if forest.distance(q, t["home"]) == 1
                }
        for x, y in forest.ALL:
            tile = heroes[x, y]["under"] if (x, y) in heroes else field[x][y]
            assert (tile == "b") == ((x, y) in visible)
    assert all_corners == {p for p in forest.ALL if forest.distance(p, forest.CENTER) > 11}
    assert len(game.bases) == teams * 139
    assert not game.bases.keys() & game.walls


@pytest.mark.parametrize("tick, delivery", [(120, (8, 4)), (230, (4, 15)), (230, (16, 4))])
def test_only_the_owner_sees_the_extension_and_can_use_it_for_deliveries(game, tick, delivery):
    game.tick = tick
    game.gifts.clear()
    courier, raider = game.players[::3]
    courier.update(pos=delivery, gifts=2)
    a, b = delivery
    adjacent = (a - 1, b)
    raider["pos"] = adjacent
    game.teams["A"]["loose"] = 1
    views = {}

    def capture(tick, x, y, field, state):
        me = state["players"][x, y]["team_id"]
        views[me] = field, state
        return "stay"

    for bot in game.bots:
        bot.choose = capture
    game.step(game.actions())
    assert game.teams["A"]["loose"] == 3 and not courier["gifts"] and not raider["gifts"]
    for key, (field, state) in views.items():
        tile = "b" if key == "A" else "."
        turns = 0 if key == "A" else 2
        u, v = forest.rotate(delivery, turns)
        i, j = forest.rotate((a - 2, b), turns)
        assert field[u][v] == "D" and field[i][j] == tile
        assert state["players"][u, v]["under"] == state["players"][forest.rotate(adjacent, turns)]["under"] == tile
        assert ((u, v) in state["bases"]) == (key == "A")
        assert "base" not in state["teams"]["A"] and "base_zones" not in state["teams"]["A"]
        assert state["bases"][forest.rotate((3, 1), turns)] == "A"
    raider["pos"] = (4, 1)
    step(game, "stay", "stay", "stay", "left")
    assert game.teams["A"]["loose"] == 1 and raider["gifts"] == 2
    assert [cue["kind"] for cue in game.effects] == ["steal"]
    raider["pos"] = forest.rotate(delivery, 2)
    step(game)
    assert game.teams["B"]["loose"] == 2 and not raider["gifts"]
    raider["pos"] = (3, 1)
    step(game)
    assert not game.teams["A"]["loose"] and raider["gifts"] == 1


def test_crossing_a_shared_boundary_does_not_transfer_gifts():
    game = forest.Match([dict(team_id=t, codes_by_slot={}) for t in "ABCD"], "border")
    game.tick = 230
    game.gifts.clear()
    game.teams["B"]["loose"] = 3
    courier = game.players[0]
    courier["pos"] = (16, 2)
    assert game.bases[16, 2] == "A" and game.bases[17, 2] == "B"
    step(game, "right")
    assert courier["pos"] == (17, 2) and not courier["gifts"] and game.teams["B"]["loose"] == 3
    step(game, "left")
    assert game.scores()["A"] == 0 and game.scores()["B"] == 60


def test_last_blizzard_then_fair_through_the_last_delivery(game):
    assert forest.LIMIT == 330
    for _ in range(209):
        step(game)
    assert game.turn_info()["next_event"] == "blizzard"
    step(game)
    assert game.turn_info()["event"] == "blizzard"
    assert game.turn_info()["next_event"] == "big_bases"
    assert sum(cue["kind"] == "scatter" for cue in game.effects) == 4
    for _ in range(19):
        step(game)
        assert not any(cue["kind"] == "scatter" for cue in game.effects)
    assert game.tick == 229 and game.turn_info()["event_left"] == 1
    assert (8, 4) not in game.bases
    for turn in range(230, 330):
        step(game)
        info = game.turn_info()
        assert info["tick"] == turn and info["bell"] == 12
        assert info["event"] == "big_bases" and info["next_event"] is None
        assert info["event_left"] == info["turns_left"] == 330 - turn
        assert game.bases[8, 4] == "A"
    game.teams["A"]["loose"] = 3
    game.gifts.discard((8, 4))  # Keep the starting gift out of this last delivery.
    game.players[0].update(pos=(8, 5), gifts=1)
    step(game, "up")
    assert game.scores()["A"] == 100
    assert [e["kind"] for e in game.effects] == ["deliver", "light"]
    result = game.replay_state()
    assert result["tick"] == 330 and result["turns_left"] == result["event_left"] == 0
    assert result["finish_reason"] == "turn_limit"
    assert result["teams"]["A"]["base_zones"] == ((0, 0, 16, 4), (0, 5, 4, 15))


def test_demo_grinch_leads_a_moving_target_and_can_hit_after_a_step():
    code = (root / "examples/defender.py").read_text()
    game = forest.Match(
        [dict(team_id="A", codes_by_slot={"p3": code}), dict(team_id="B", codes_by_slot={})], "aim"
    )
    game.gifts.clear()
    grinch, deer = game.players[2:4]
    game.tick = 100
    grinch.update(pos=(8, 2), snow=2)
    deer.update(pos=(13, 0), gifts=1)
    game.actions()  # Observe the courier before it crosses the line of fire.
    step(game, "stay", "stay", "stay", "down")
    throw = game.actions()[2]
    assert throw == "shoot_right" and deer["pos"] == (13, 1)
    step(game, "stay", "stay", throw, "down")
    assert game.effects[0]["impact"] == "hit" and game.effects[0]["pos"] == (13, 2)
    assert game.bases[deer["pos"]] == "B"


def test_shared_places_and_game_score_tiebreak():
    def match(a, b, c, d):
        scores = dict(zip("ABCD", (a, b, c, d)))
        return SimpleNamespace(
            team_ids=list(scores),
            scores_by_team=scores,
            status=CompetitionMatchStatus.FINISHED,
            placements_by_team={
                k: 1 + sum(n > v for n in scores.values()) for k, v in scores.items()
            },
        )

    rnd = SimpleNamespace(matches=[match(100, 100, 40, 20), match(100, 100, 0, 60)])
    rows = standings(SimpleNamespace(rounds=[rnd]))
    assert [(r["team_id"], r["rank"], r["points"]) for r in rows] == [
        ("A", 1, 5),
        ("B", 1, 5),
        ("D", 3, 1),
        ("C", 4, 1),
    ]


def test_bad_bot_stays_but_match_finishes():
    bad = 'def make_move(x, y, field, state):\n    return ["right"]'
    crash = "def make_move(x, y, field, state):\n    return 1 / 0"
    res = forest.run({"codes_by_slot": {"p1": bad, "p2": crash, "p3": bad}})
    assert len(res["frames"]) == 331 and res["tie_resolution"] == "explicit_tie"
    assert len(res["events"]) == 6 and all(item["type"] == "bot_error" for item in res["events"])
