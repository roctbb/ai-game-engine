"""Run a reproducible round robin or create a private rehearsal on a local Arena."""

import argparse
import base64
import json
from collections import Counter
import importlib.util
import itertools
from pathlib import Path
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1] / "games" / "sleigh_chase"
FRAME_MS = 457
ROLES = ("elf", "gunner", "snowman")
# Caution, lead the sleigh, target guns, break walls, rescue drops, repair.
ROSTERS = {
    "Метелица": ("stag", 2, 1, True, False, True, True),
    "Север": ("tower", 0, 1, False, True, True, False),
    "Искра": ("sun", 1, 0, False, False, True, True),
    "Сугробы": ("bee", 3, 0, True, True, False, True),
    "Лисицы": ("fox", 1, 1, True, False, False, False),
}


def team(name):
    _, *options = ROSTERS[name]
    variables = dict(
        zip(
            ("CAUTION", "LEAD", "CANNON_FIRST", "BREAK_WALLS", "RESCUE", "REPAIR"),
            options,
            strict=True,
        )
    )
    codes = {}
    for i, role in enumerate(ROLES, 1):
        lines = (ROOT / "examples" / (role + ".py")).read_text().splitlines()
        for j, line in enumerate(lines):
            key = line.split(" = ")[0]
            if key in variables:
                lines[j] = f"{key} = {variables[key]}"
        codes[f"p{i}"] = "\n".join(lines) + "\n"
    return dict(team_id=name, display_name=name, codes_by_slot=codes)


def check_ammo(gun, before, frame):
    """Reconstruct each load or throw independently of the bot's decision."""
    assert 0 <= gun["ammo"] <= 2 and 0 <= gun["packing"] < 4
    assert not gun["packing"] or (gun["ammo"] < 2 and not gun["remaining"])
    shots = sum(
        e["kind"] == "shot" and e["side"] == gun["side"] for e in frame["effects"]
    )
    if before is None:
        assert gun["ammo"] == gun["packing"] == shots == 0
        return
    ammo, progress = before["ammo"], before["packing"]
    if shots:
        assert shots == 1 and not (before["remaining"] or before["stun"] or progress)
        assert frame["weather"]["kind"] != "blizzard"
        ammo -= 1
    elif progress or gun["packing"]:
        assert not before["remaining"] and ammo < 2
        progress += 2 if frame["weather"]["kind"] == "snowfall" else 1
        if progress >= 4:
            ammo += 1
            progress = 0
    assert (gun["ammo"], gun["packing"]) == (ammo, progress)


def check_cover(frame, shot, previous):
    """A deflection spends a block or sends the builder home. Never both."""
    side = 1 - shot["side"]
    elf = frame["players"][3 * side]
    x, y = shot["protected"]
    u, v = shot["end"]
    assert frame["cover_radius"] == 1 and frame["carrier"] == side
    assert not elf["stun"] and tuple(elf["pos"]) == (x, y)
    assert x == shot["x"]
    assert max(abs(u - x), abs(v - y)) == 1
    assert frame["replay_hold_ms"] >= 1500 - FRAME_MS
    shooter = shot["side"]
    hits = frame["teams"][shooter]["hits"] - previous["teams"][shooter]["hits"]
    walls = frame["teams"][side]["walls"]
    if shot["impact"] == "hit":
        builder = frame["players"][3 * side + 2]
        assert frame["snowman_cover"] and abs(u - x) + abs(v - y) == 1
        assert v not in (1, frame["height"] - 2)
        assert shot["role"] == "snowman" and shot["target_slot"] == builder["slot"]
        assert "wall_id" not in shot and hits == shot["points"] == 1
        assert builder["stun"] == 2 and builder["pos"][1] == (
            1 if side else frame["height"] - 2
        )
        assert not any(max(abs(x - w["x"]), abs(y - w["y"])) <= 1 for w in walls)
        return
    assert shot["impact"] == "wall" and hits == 0
    assert "points" not in shot and "target_slot" not in shot
    for wall in walls:
        if max(abs(x - wall["x"]), abs(y - wall["y"])) <= 1:
            assert shot["wall_id"] <= wall["id"]
    block = next((w for w in walls if w["id"] == shot["wall_id"]), None)
    if shot["hp_before"] == 1 or frame["weather"]["kind"] == "thaw":
        assert block is None
    else:
        assert block == dict(id=shot["wall_id"], x=u, y=v, hp=1)


def check_frames(frames):
    limit = frames[0]["frame"].get("turn_limit", 180)
    target = frames[0]["frame"].get("gift_target")
    turns = len(frames) - 1
    assert limit in (180, 300) and 0 < turns <= limit
    assert target is None or target == 7
    if turns < limit:
        assert target is not None
        assert max(t["gifts"] for t in frames[-1]["frame"]["teams"]) == target
    weather = [row["frame"]["weather"] for row in frames[1:]]
    episodes = [w for w in weather if w["wind"] and w["left"] == 6]
    cycles = turns // 90
    assert cycles * 2 <= len(episodes) <= min(limit // 90, cycles + 1) * 2
    assert all(a["wind"] != b["wind"] for a, b in zip(episodes, episodes[1:]))
    for i in range(cycles):
        cycle = weather[i * 90 : (i + 1) * 90]
        gusts = [[w["gust"] for w in cycle if w["wind"] == d] for d in ("up", "down")]
        assert gusts[0] == gusts[1] and len(gusts[0]) == 6 and sum(gusts[0]) == 3
    if turns > 270:
        assert all(w["kind"] == "calm" for w in weather[270:282] + weather[288:])
    if turns > 282:
        assert weather[282]["kind"] in ("blizzard", "snowfall", "thaw")
        assert all(w["kind"] == weather[282]["kind"] for w in weather[282:288])
    previous = None
    expired = [0, 0]
    near_balance = 0
    for tick, row in enumerate(frames):
        assert row["tick"] == tick
        assert row["phase"] == ("finished" if tick == turns else "running")
        f = row["frame"]
        assert f.get("turn_limit", 180) == limit
        assert f.get("gift_target") == target
        if target is not None:
            gifts = [t["gifts"] for t in f["teams"]]
            assert max(gifts) <= target and gifts.count(target) <= 1
            if target in gifts:
                assert tick == turns
                assert any(
                    e["kind"] == "deliver" and e["side"] == gifts.index(target)
                    for e in f["effects"]
                )
        assert len({tuple(p["pos"]) for p in f["players"]}) == 6
        if "gift_turn_limit" in f:
            remaining = f["gift_turns_left"]
            if f["carrier"] is None:
                assert remaining == 0
            elif previous and previous["carrier"] == f["carrier"]:
                assert remaining == previous["gift_turns_left"] - 1 > 0
            else:
                assert remaining == f["gift_turn_limit"]
        for effect in f["effects"]:
            if effect["kind"] == "expire":
                side = effect["side"]
                assert previous["carrier"] == side and previous["gift_turns_left"] == 1
                assert f["carrier"] is None and f["drop"] is None
                expired[side] += 1
        last_gift = (
            target is not None
            and tick == turns
            and any(
                e["kind"] in ("deliver", "expire") or e.get("impact") == "gift"
                for e in f["effects"]
            )
        )
        if last_gift:
            assert not any(e["kind"] == "landing" for e in f["effects"])
        assert sum(f[key] is not None for key in ("carrier", "ice", "drop")) == (
            0 if last_gift else 1
        )
        ice = {tuple(q) for q in f["channel"]}
        if f["ice"] is not None:
            assert tuple(f["ice"]) in ice
            if tick == 0 or any(e["kind"] == "landing" for e in f["effects"]):
                x = f["ice"][0]
                bend = len(f["river"]) // 2
                near_balance += (x < bend) - (x > bend)
                assert abs(near_balance) <= 1, (tick, near_balance)
        for side, t in enumerate(f["teams"]):
            slot = side * 3 + 1
            gun = f["players"][slot]
            if "ammo" in gun:  # Older archives predate the reserve.
                check_ammo(gun, previous["players"][slot] if previous else None, f)
            assert f["scores"][t["id"]] == (
                t.get("pickups", 0)
                + t["gifts"] * 10
                + t["hits"]
                + 2 * t.get("broken", 0)
            )
            if "pickups" in t:
                # Each collected gift is either delivered, destroyed by the
                # opponent, expired, held, or waiting on this team's side.
                carried = f["carrier"] == side
                drop = f["drop"]
                dropped = drop is not None and (drop[1] < f["river"][drop[0]]) == bool(
                    side
                )
                assert t["pickups"] == (
                    t["gifts"] + f["teams"][1 - side]["broken"] + expired[side] + carried + dropped
                )
                if previous:
                    claims = [
                        e
                        for e in f["effects"]
                        if e["kind"] == "pickup" and e["side"] == side
                    ]
                    assert t["pickups"] == previous["teams"][side]["pickups"] + len(
                        claims
                    )
                    if claims:
                        assert len(claims) == 1 and claims[0]["points"] == 1
                        assert claims[0]["slot"] == f["players"][3 * side]["slot"]
            # Archives from before the single-use bases have no column history.
            if "delivered" in t:
                used = t["delivered"]
                assert len(set(used)) == len(used) == t["gifts"]
                assert all(0 <= x < f["width"] for x in used)
                base = 1 if side else f["height"] - 2
                x, y = f["players"][3 * side]["pos"]
                assert f["carrier"] != side or y != base
                if previous:
                    old_x, old_y = previous["players"][3 * side]["pos"]
                    scored = [
                        e["end"][0]
                        for e in f["effects"]
                        if e["kind"] == "deliver" and e["side"] == side
                    ]
                    assert used == previous["teams"][side]["delivered"] + scored
                    if scored:
                        assert (
                            scored == [x] and y == base and previous["carrier"] == side
                        )
                    if not f["players"][3 * side]["stun"]:
                        assert x == old_x or y == old_y
                        assert abs(x - old_x) <= 1
            walls = {(w["x"], w["y"]) for w in t["walls"]}
            assert len(walls) == len(t["walls"]) <= 2
            assert not walls & ice
            assert not walls.intersection(map(tuple, f["trees"]))
            assert not walls.intersection(tuple(p["pos"]) for p in f["players"])
            if previous:
                old = {
                    w["id"]: (w["x"], w["y"]) for w in previous["teams"][side]["walls"]
                }
                for w in t["walls"]:
                    before = old.get(w["id"])
                    if before and before != (w["x"], w["y"]):
                        dy = 1 if side else -1
                        assert before == (w["x"], w["y"] - dy)
                        struck = next(
                            (
                                e
                                for e in f["effects"]
                                if e.get("role") == "snowman" and e["side"] != side
                            ),
                            None,
                        )
                        builder = f["players"][3 * side + 2]
                        assert (
                            tuple(struck["end"] if struck else builder["pos"]) == before
                        )
                        assert tuple(previous["players"][3 * side + 2]["pos"]) == (
                            w["x"],
                            w["y"] - 2 * dy,
                        )
        for e in f["effects"]:
            if e.get("impact") == "hit":
                assert e["end"][1] not in (1, f["height"] - 2)
                assert e["slot"] and e["target_slot"] and f["replay_hold_ms"] >= 1200 - FRAME_MS
            if e["kind"] == "shot":
                assert f["weather"]["kind"] != "blizzard"
                if "protected" in e:
                    check_cover(f, e, previous)
                elif f.get("cover_radius"):
                    assert e["x"] == e["end"][0]
            if e["kind"] == "pickup":
                assert tuple(f["players"][3 * f["carrier"]]["pos"]) in ice
        previous = f


def compare_wind(game, seed, participants, result, stats):
    """Replay the same opening, turning only the wind periods into calm."""
    m = game.Match(participants, seed)
    for w in m.forecast:
        if w["wind"]:
            w.update(kind="calm", wind=None, gust=False)
        if w["next_wind"]:
            w.update(next="calm", next_wind=None)
    while not m.finished:
        m.step(m.actions())
    assert not m.events, m.events[:2]

    def outcome(places):
        a, b = [places[t["team_id"]] for t in participants]
        return (a < b) - (a > b)

    wind, calm = outcome(result["placements"]), outcome(m.placements())
    stats["outcome_changed"] += wind != calm
    stats["winner_reversed"] += wind * calm == -1
    stats["gifts_no_wind"] += sum(t["gifts"] for t in m.teams)
    for mode, value in (("wind", wind), ("no_wind", calm)):
        label = {1: "lower", 0: "draw", -1: "upper"}[value]
        stats[f"{mode}_{label}"] += 1


def load_engine():
    spec = importlib.util.spec_from_file_location("chase", ROOT / "engine.py")
    game = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(game)
    return game


def count_pickup_outcomes(counts, teams, margin):
    """Compare the same final position with and without points for ice pickups."""
    old_margin = margin - teams[0]["pickups"] + teams[1]["pickups"]
    counts["pickup_win_reversed"] += margin * old_margin < 0
    counts["pickup_tie_resolved"] += not old_margin and margin != 0
    counts["pickup_new_tie"] += not margin and old_margin != 0


def offline(maps, compare=False):
    game = load_engine()
    teams = list(map(team, ROSTERS))
    ranking = Counter()
    counts = Counter()
    wind_stats = Counter()
    for seed in range(maps):
        for a, b in itertools.permutations(teams, 2):
            r = game.run(dict(seed=seed, participants=[a, b]))
            assert not r["events"], r["events"][:2]
            counts["matches"] += 1
            for k, rank in r["placements"].items():
                ranking[k] += 0.5 if r["metrics"]["is_tie"] else int(rank == 1)
            check_frames(r["frames"])
            if compare:
                compare_wind(game, seed, [a, b], r, wind_stats)
            lower, upper = r["frames"][-1]["frame"]["teams"]
            margin = r["scores"][lower["id"]] - r["scores"][upper["id"]]
            counts["turns"] += r["metrics"]["turns"]
            counts["early"] += r["metrics"]["turns"] < game.LIMIT
            if r["metrics"]["finish_reason"] == "gift_target":
                counts["target_wins"] += 1
            else:
                count_pickup_outcomes(counts, (lower, upper), margin)
                counts["fewer_gifts_won"] += (
                    margin * (lower["gifts"] - upper["gifts"]) < 0
                )
            counts["no_deliveries"] += not (lower["gifts"] or upper["gifts"])
            for i, t in enumerate(r["frames"][-1]["frame"]["teams"]):
                counts[f"gifts_side_{i}"] += t["gifts"]
                counts["gifts"] += t["gifts"]
                counts["hits"] += t["hits"]
                counts["broken"] += t["broken"]
            protected_gift = False
            for row in r["frames"]:
                f = row["frame"]
                for e in f["effects"]:
                    counts[e.get("impact", e["kind"])] += 1
                    if "protected" in e:
                        counts["protected"] += 1
                        counts[
                            "by_snowman" if e["impact"] == "hit" else "by_block"
                        ] += 1
                        counts["protected_gifts"] += not protected_gift
                        protected_gift = True
                    if e["kind"] in ("deliver", "expire") or e.get("impact") == "gift":
                        if protected_gift:
                            counts[
                                "protected_delivered"
                                if e["kind"] == "deliver"
                                else "protected_lost"
                            ] += 1
                        protected_gift = False
            counts["protected_unfinished"] += protected_gift
    print(dict(counts), ranking.most_common())
    if compare:
        print(dict(wind_stats))


BOT_NAMES = (
    "Иней",
    "Филин",
    "Пломбир",
    "Звезда",
    "Полюс",
    "Ледокол",
    "Комета",
    "Уголёк",
    "Хрусталь",
    "Луна",
    "Буран",
    "Снежок",
    "Искорка",
    "Хвост",
    "Сугроб",
)


def write_archive(output, matches, title="Кубок северного ветра"):
    # Bundle only public frames and the published slot labels. The same renderer
    # runs in an isolated iframe on Arena and when opening this file offline.
    renderer = ROOT / "renderer"
    cover = (
        "data:image/webp;base64,"
        + base64.b64encode((renderer / "splash.webp").read_bytes()).decode()
    )
    data = json.dumps(
        dict(
            renderer=(renderer / "index.html")
            .read_text()
            .replace('src="splash.webp"', 'src="' + cover + '"'),
            matches=matches,
        ),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    template = Path(__file__).with_name("sleigh_replay.html").read_text()
    from html import escape

    template = template.replace("Кубок северного ветра", escape(title))
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(
        template.replace("__COVER__", cover).replace(
            "__DATA__", data.replace("<", r"\u003c")
        )
    )


def live(port, output=None, hosted=False):
    import httpx

    api = httpx.Client(base_url=f"http://127.0.0.1:{port}/api/v1/", timeout=30)
    key = uuid4().hex[:8]

    def call(path, who=None, data=None):
        response = api.request(
            "GET" if data is None else "POST", path, headers=who, json=data
        )
        if response.is_error:
            raise RuntimeError(path, response.status_code, response.text[:500])
        return response.json()

    def login(n, role="student"):
        name = f"Бот {BOT_NAMES[n]}" if role == "student" else f"sleigh-{key}-{n}"
        r = call("auth/dev-login", data=dict(nickname=name, role=role))
        return {"X-Session-Id": r["session_id"]}

    host = login("host", "teacher")
    game = next(g for g in call("games", host) if g["slug"] == "sleigh_chase_v1")
    lobby = call(
        "lobbies",
        host,
        dict(
            title="Погоня за санями · 7 класс"
            if hosted
            else "Погоня за санями · Репетиция",
            game_id=game["game_id"],
            access="code",
            access_code=key,
            max_teams=6,
            kind="training",
        ),
    )
    url = "lobbies/" + lobby["lobby_id"]
    print(url, "код", key, flush=True)
    names = {}

    def act(user, action, **kw):
        return call(url + "/roster", user, dict(action=action, **kw))

    demo = act(host, "demo")
    taken = {t["crest"] for t in demo["teams"]}
    for number, name in enumerate(ROSTERS):
        students = [login(number * 3 + i) for i in range(3)]
        ids = []
        for student in students:
            call(url + "/join", student, dict(access_code=key))
            ids.append(call(url + "/roster", student)["me"])
        captain = students[0]
        # The demonstration team picks a random crest when the lobby is created.
        crest = next(c for c in (ROSTERS[name][0], "comet", "pine") if c not in taken)
        roster = act(captain, "create", name=name, crest=crest)
        taken.add(crest)
        names[roster["members"][ids[0]]["team_id"]] = name
        for i in (1, 2):
            inv = next(iter(act(captain, "invite", target=ids[i])["invites"]))
            act(students[i], "accept", target=inv)
        for i, student in enumerate(students):
            role = ROLES[i]
            act(student, "choose", character=role)
            act(
                student,
                "draft",
                character=role,
                code=team(name)["codes_by_slot"][f"p{i + 1}"],
            )
            act(student, "publish", character=role, revision=1)
    cup = call(
        url + "/competitions/start",
        host,
        dict(
            title="Новогодний кубок · 7 класс"
            if hosted
            else "Погоня за санями · Кубок северного ветра",
            format="balanced_series",
            participant_selection="selected",
            team_ids=list(names),
            match_size=2,
            tie_break_policy="shared_advancement",
            presentation_mode="hosted" if hosted else "instant",
        ),
    )
    path = "competitions/" + cup["competition_id"]
    print(path, flush=True)
    if hosted:
        print(path + "/show", flush=True)
        if not output:
            api.close()
            return
    for _ in range(1800 if hosted else 150):
        cup = call(path, host)
        if cup["status"] in {"completed", "finished"}:
            break
        time.sleep(2)
    else:
        raise RuntimeError(cup["status"], call(path + "/matches", host))
    for row in cup["standings"]:
        print(
            row["rank"],
            names[row["team_id"]],
            row["played"],
            row["points"],
            row["score"],
        )
    matches = call(path + "/matches", host)
    assert len(matches) == 5
    recordings = []
    for m in matches:
        run = next(iter(m["run_ids_by_team"].values()))
        replay = call("replays/runs/" + run, host)
        assert not [
            e for e in replay["events"] if e["type"] in ("bot_error", "bot_timeout")
        ]
        frames = replay["frames"]
        check_frames(frames)
        context = call("runs/" + run + "/watch-context", host)
        labels = {p["team_id"]: p["names_by_slot"] for p in context["participants"]}
        assert all(len(labels[t["id"]]) == 3 for t in frames[0]["frame"]["teams"])
        recordings.append(dict(frames=frames, names=labels))
        assert frames[-1]["frame"]["scores"] == m["scores_by_team"]
        print(
            "runs/" + run + "/watch",
            [
                (
                    names[t["id"]],
                    t.get("pickups", 0),
                    t["gifts"],
                    t["hits"],
                    t.get("broken", 0),
                )
                for t in frames[-1]["frame"]["teams"]
            ],
        )
    api.close()
    if output:
        title = "Новогодний кубок · 7 класс" if hosted else "Кубок северного ветра"
        write_archive(output, recordings, title)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--local-port", type=int, help="Create a test lobby via local development login"
    )
    parser.add_argument("--maps", type=int, default=5)
    parser.add_argument(
        "--hosted",
        action="store_true",
        help="Create a hosted tournament, then run the show from the Arena UI",
    )
    parser.add_argument(
        "--compare-wind",
        action="store_true",
        help="Repeat each offline match without wind and compare results",
    )
    parser.add_argument(
        "--html",
        type=Path,
        help="Save all five local Arena replays in a standalone HTML file",
    )
    args = parser.parse_args()
    if args.compare_wind and args.local_port:
        parser.error("--compare-wind only applies to offline matches")
    if (args.hosted or args.html) and not args.local_port:
        parser.error("--hosted and --html require --local-port")
    if args.local_port:
        live(args.local_port, args.html, args.hosted)
    else:
        offline(args.maps, args.compare_wind)
