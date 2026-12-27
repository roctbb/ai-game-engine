"""Compare three classroom openings locally, using the same seeds for both teams."""

import argparse
from collections import Counter
from copy import copy
from itertools import combinations
from pathlib import Path

from sleigh_rehearsal import (
    ROOT,
    ROLES,
    ROSTERS,
    check_frames,
    count_pickup_outcomes,
    load_engine,
    team,
    write_archive,
)

engine = load_engine()


def openings():
    folder = ROOT.parents[1] / "docs" / "sleigh_starters"
    current = {f.stem: f.read_text() for f in (ROOT / "templates").glob("p*.py")}
    simple = {
        f"p{i}": (folder / f"{role}.py").read_text() for i, role in enumerate(ROLES, 1)
    }
    advanced = simple.copy()
    for slot, flag in [("p1", "SIDE_SHOTS"), ("p2", "TARGET_GIFT")]:
        marker = f"{flag} = False"
        assert advanced[slot].count(marker) == 1
        advanced[slot] = advanced[slot].replace(marker, f"{flag} = True")
    return {
        "Шаблоны Арены": current,
        "Три учебные роли": simple,
        "Уклонение и прицел по подарку": advanced,
    }


class PackingTrial(engine.Match):
    """Local measurements only. Arena and the saved replays use engine.Match."""

    def __init__(self, teams, seed, packing_cost):
        super().__init__(teams, seed)
        self.packing_cost = packing_cost
        self.saves = 0

    def impact(self, shot):
        super().impact(shot)
        if shot["impact"] != "wall":
            return
        # Replay just this shot without the struck block. A second wall,
        # a tree, a frozen character or a safe base can still prevent a hit.
        probe = copy(self)
        probe.players = [p.copy() for p in self.players]
        probe.effects = []
        probe.teams = [
            dict(
                team,
                walls=[
                    w.copy() for w in team["walls"] if (w["x"], w["y"]) != shot["end"]
                ],
            )
            for team in self.teams
        ]
        attempt = dict(kind="shot", side=shot["side"], x=shot["x"])
        engine.Match.impact(probe, attempt)
        self.saves += attempt["impact"] == "hit"


def compare(teams, seeds, packing_cost=None, *, rules=engine):
    counts = Counter()
    for seed in seeds:
        game = (
            rules.Match(teams, seed)
            if packing_cost is None
            else PackingTrial(teams, seed, packing_cost)
        )
        last_shot = [-1, -1]
        last_interception = [-1, -1]
        streak = [0, 0]
        while not game.finished:
            commands = game.actions()
            for slot in (1, 4):
                if game.players[slot]["packing"] or commands[slot] == "load":
                    counts["packing_turns"] += 1
            game.step(commands)
            for effect in game.effects:
                counts[effect.get("impact", effect["kind"])] += 1
                if effect["kind"] == "shot":
                    counts["shots"] += 1
                    counts["protected"] += "protected" in effect
                    side = effect["side"]
                    if last_interception[side] == game.tick - 1:
                        counts["followup_shots"] += 1
                        counts["followup_hits"] += effect.get("role") == "elf"
                    if "protected" in effect and effect.get("role") == "snowman":
                        counts["interceptions"] += 1
                        last_interception[side] = game.tick
                    consecutive = last_shot[side] == game.tick - 1
                    streak[side] = streak[side] + 1 if consecutive else 1
                    counts["double_shots"] += consecutive
                    counts["triple_shots"] += streak[side] == 3
                    last_shot[side] = game.tick
                    if effect.get("role") == "elf":
                        counts["hit_elf"] += 1
                    elif effect.get("role") == "gunner":
                        counts["hit_gunner"] += 1
        assert not game.events, game.events[:2]
        if packing_cost is not None:
            counts["saves"] += game.saves
        a, b = game.teams
        counts["matches"] += 1
        counts["gifts"] += a["gifts"] + b["gifts"]
        counts["pickups"] += a["pickups"] + b["pickups"]
        counts["zero_teams"] += sum(t["gifts"] == 0 for t in (a, b))
        counts["picked_without_delivery"] += sum(
            t["gifts"] == 0 and t["pickups"] > 0 for t in (a, b)
        )
        counts["zero_matches"] += a["gifts"] + b["gifts"] == 0
        lower, upper = game.scores().values()
        if game.delivery_winner is None:
            count_pickup_outcomes(counts, game.teams, lower - upper)
        counts["points"] += lower + upper
        counts["turns"] += game.tick
        counts["early"] += game.tick < rules.LIMIT
        counts["target_wins"] += game.delivery_winner is not None
        first, second = game.placements().values()
        counts["lower"] += first < second
        counts["upper"] += first > second
        counts["tie"] += first == second
    return counts


def compare_gunners(seeds):
    """Keep both runners and builders fixed, reversing sides on every map."""
    _, ordinary, advanced = openings().values()
    idle = dict(ordinary, p2='def make_move(x, y, field, state): return "stay"')
    aim = dict(ordinary, p2=advanced["p2"])
    results = {}
    seeds = tuple(seeds)
    for label, first, second in (
        ("Обычный против ожидающего", ordinary, idle),
        ("Прицел по подарку против обычного", aim, ordinary),
    ):
        players = [
            dict(team_id="A", codes_by_slot=first),
            dict(team_id="B", codes_by_slot=second),
        ]
        lower = compare(players, seeds)
        upper = compare(players[::-1], seeds)
        results[label] = dict(
            wins=lower["lower"] + upper["upper"],
            ties=lower["tie"] + upper["tie"],
            losses=lower["upper"] + upper["lower"],
        )
    return results


def compare_snowmen(seeds):
    """Five builders vs idle twins, enabling each form of cover in turn."""
    seeds = tuple(seeds)
    control = load_engine()
    control.COVER_RADIUS = 0  # Isolated engine. Direct collisions still work.
    control.Match.snowman_cover = False
    blocks = load_engine()
    blocks.Match.snowman_cover = False
    results = {}
    for label, rules in (
        ("Без зон", control),
        ("Только блоки", blocks),
        ("Блоки и снеговик", engine),
    ):
        totals = Counter()
        for name in ROSTERS:
            active = team(name)
            idle = dict(
                team_id="idle",
                codes_by_slot=dict(
                    active["codes_by_slot"],
                    p3='def make_move(x, y, field, state): return "stay"',
                ),
            )
            for pair, seat in (([active, idle], "lower"), ([idle, active], "upper")):
                counts = compare(pair, seeds, rules=rules)
                totals["wins"] += counts[seat]
                totals["ties"] += counts["tie"]
                totals["losses"] += len(seeds) - counts[seat] - counts["tie"]
                totals["protected"] += counts["protected"]
                totals["interceptions"] += counts["interceptions"]
        results[label] = dict(totals)
    return results


def compare_cannons(seeds):
    """Change one rule at a time, keeping both line-ups, seeds and seats paired."""
    seeds = tuple(seeds)
    teams = [team(name) for name in ROSTERS]
    for label, bodyguard, cost, capacity in (
        ("Только блоки", False, 4, 2),
        ("Блоки и снеговик", True, 4, 2),
        ("Лепка за три хода", True, 3, 2),
        ("Запас три снежка", True, 4, 3),
    ):
        rules = load_engine()
        rules.Match.snowman_cover = bodyguard
        rules.Match.packing_cost = cost
        rules.AMMO_LIMIT = capacity
        totals = Counter()
        for pair in combinations(teams, 2):
            for seats in (pair, pair[::-1]):
                totals.update(compare(seats, seeds, rules=rules))
        yield label, totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maps", type=int, default=0, help="Number of maps to compare")
    options = parser.add_mutually_exclusive_group()
    options.add_argument(
        "--compare-packing",
        action="store_true",
        help="Compare 3, 4 and 5 turns to pack one snowball offline",
    )
    options.add_argument(
        "--compare-gunners",
        action="store_true",
        help="Evaluate only the gunner, with two matches per pair per map",
    )
    options.add_argument(
        "--compare-snowmen",
        action="store_true",
        help="Compare the five tournament builders with idle twins, with and without cover",
    )
    options.add_argument(
        "--compare-cannons",
        action="store_true",
        help="Swap seats and compare interception, faster packing and a larger reserve",
    )
    parser.add_argument(
        "--first", type=int, default=2000, help="First seed for the series"
    )
    parser.add_argument("--html", type=Path, help="Save three replays on one map")
    parser.add_argument("--seed", type=int, default=2000, help="Seed for the replays")
    args = parser.parse_args()
    duel = args.compare_gunners or args.compare_snowmen
    if (args.compare_packing or args.compare_cannons or duel) and not args.maps:
        parser.error("A comparison requires --maps")
    if args.maps < 0 or not (args.html or args.maps):
        parser.error("Use --maps with a positive count or supply --html")
    seeds = range(args.first, args.first + args.maps)
    if args.compare_cannons:
        for label, counts in compare_cannons(seeds):
            print(label, dict(counts), flush=True)
        if not args.html:
            return
    if duel:
        experiment = compare_gunners if args.compare_gunners else compare_snowmen
        for label, results in experiment(seeds).items():
            print(label, results, flush=True)
        if not args.html:
            return
    matches = []
    for label, programs in openings().items():
        teams = [dict(team_id=t, codes_by_slot=programs) for t in ("Синие", "Красные")]
        if args.html:
            result = engine.run(dict(participants=teams, seed=args.seed))
            assert not result["events"], result["events"][:2]
            check_frames(result["frames"])
            matches.append(dict(frames=result["frames"], names={}, label=label))
        if args.maps and not duel and not args.compare_cannons:
            if args.compare_packing:
                for cost in (3, 4, 5):
                    totals = compare(teams, seeds, cost)
                    print(label, args.maps, f"packing={cost}", dict(totals), flush=True)
            else:
                print(label, args.maps, dict(compare(teams, seeds)), flush=True)
    if args.html:
        write_archive(args.html, matches, "Одна карта, три стратегии")


if __name__ == "__main__":
    main()
