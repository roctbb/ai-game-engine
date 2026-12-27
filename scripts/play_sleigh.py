"""Local, turn-by-turn practice with the tournament engine and five example bots."""

import argparse
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock
from uuid import uuid4

from sleigh_rehearsal import ROOT, load_engine, team

engine = load_engine()
assets = {
    "/": ("text/html; charset=utf-8", ROOT / "renderer" / "practice.html"),
    "/index.html": ("text/html; charset=utf-8", ROOT / "renderer" / "index.html"),
    "/splash.webp": ("image/webp", ROOT / "renderer" / "splash.webp"),
}
games = OrderedDict()
game_lock = Lock()


def new_practice(name, delivery=False, *, escort=False, seven=False):
    """Start an ordinary match or a classroom endgame."""
    if seven:
        # Replay the real 6:6 position. The cells ahead and to the left are
        # occupied, and a seventh delivery wins even with a one-point deficit.
        game = engine.Match([team("Искра"), team("Метелица")], 43)
        for _ in range(254):
            game.step(game.actions())
        return game
    game = engine.Match(
        [
            dict(team("Метелица"), display_name="Ваша команда"),
            team("Лисицы"),
        ],
        32 if delivery or escort else name,
    )
    if delivery or escort:
        # Both exercises use the same map and a 34:34 tie.
        # Each side delivered two and lost two to shots. Blue carries a fifth.
        game.tick = engine.LIMIT - (2 if escort else 7)
        game.carrier = 0
        game.ice = (11, 7)
        for side, (delivered, columns, y) in enumerate(
            [([8, 13], (10, 6), 11), ([13, 12], (7, 5), 7)]
        ):
            pickups = 5 - side
            game.teams[side].update(
                pickups=pickups,
                gifts=len(delivered),
                delivered=delivered,
                hits=10 - pickups,
                broken=2,
                walls=[dict(id=i, x=x, y=y, hp=2) for i, x in enumerate(columns, 1)],
            )
        if escort:
            # The two trees keep the courier in lane 13. Only the builder's
            # first step changes whether the next throw reaches the courier.
            game.teams[0]["delivered"] = [8, 12]
            game.players[0]["pos"] = (13, 13)
            game.players[2]["pos"] = (14, 15)
            game.players[4].update(pos=(13, 0), ammo=2)
        else:
            game.players[0]["pos"] = (13, 14)
            game.players[1].update(ammo=2, jump=12, remaining=1)
            game.players[2]["pos"] = (6, 15)
            game.players[4].update(pos=(12, 0), ammo=1)
        game.players[3]["pos"] = (6, 8)
        game.players[5]["pos"] = (6, 1)
    return game


class Practice(BaseHTTPRequestHandler):
    timeout = 10

    def send_data(self, mime, data):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path not in assets:
            return self.send_error(404)
        mime, path = assets[self.path]
        self.send_data(mime, path.read_bytes())

    def do_POST(self):
        if (
            self.path != "/turn"
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.send_error(400)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length < 512:
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            with game_lock:
                result = self.apply_turn(data)
        except (ValueError, TypeError, KeyError, AttributeError):
            return self.send_error(400)
        self.send_data("application/json", json.dumps(result).encode())

    @staticmethod
    def apply_turn(data):
        name = data.get("id")
        if not name:
            name = uuid4().hex
            opening = data.get("opening")
            game = new_practice(
                name,
                delivery=opening == "delivery",
                escort=opening == "escort",
                seven=opening == "seven",
            )
            games[name] = game
            if len(games) > 32:
                games.popitem(last=False)
        else:
            game = games[name]
            games.move_to_end(name)
            role = data["role"]
            if data["command"] not in engine.COMMANDS[role]:
                raise ValueError()
            if game.tick != data["tick"] or game.finished:
                raise ValueError()
            choices = game.actions()
            choices[engine.ROLES.index(role)] = data["command"]
            game.step(choices)
        return dict(
            id=name,
            tick=game.tick,
            finished=game.finished,
            delivery_winner=game.delivery_winner,
            frame=game.snapshot(),
            weather=None if game.finished else game.weather(),
            gunner_actions=[]
            if game.finished
            else game.turn_data(game.players[1])[1]["actions"],
            moves={
                p["role"]: {} if game.finished else game.steps(p)
                for p in game.players[:3]
            },
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=18180, type=int)
    parser.add_argument(
        "--cup",
        type=Path,
        action="append",
        help="Serve a replay archive at /cup/<name> and the first one also at /cup",
    )
    args = parser.parse_args()
    for archive in args.cup or []:
        if not archive.is_file():
            parser.error(f"Replay file not found: {archive}")
        record = ("text/html; charset=utf-8", archive)
        assets.setdefault("/cup", record)
        assets["/cup/" + archive.stem] = record
    with ThreadingHTTPServer(("127.0.0.1", args.port), Practice) as server:
        print(f"http://127.0.0.1:{args.port}/", flush=True)
        server.serve_forever()
