"""One private process per winter hero. Only the judge owns the match.

Started with -I and an anonymous context file. Fork before reading that file,
then close every inherited descriptor in the players. The judge sends trusted
observations (including tuple keys) via marshal. NEVER decode player data with
marshal or pickle. Replies are a command index plus optional bounded diagnostics.
"""

from __future__ import annotations

import gc
import importlib
import json
import marshal
import os
import resource
import select
import signal
import socket
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

if __package__:
    from .arena_bot_runtime import MAX_TIMEOUTS, TeamBot
    from .game_sandbox import check_player_code, restrict_game_process
else:
    from arena_bot_runtime import MAX_TIMEOUTS, TeamBot
    from game_sandbox import check_player_code, restrict_game_process


MAX_REPLY = 192 * 1024
WALL_SECONDS = 2.5
FLAGS = ("board_only", "legacy", "old_ammo")
EVENTS = {"bot_timeout", "bot_error", "bot_print"}


def commands_for(game, player):
    commands = game["COMMANDS"]
    return sorted(commands[player["role"]] if isinstance(commands, dict) else commands)


def reply(index, events, disabled):
    if not events and not disabled:
        os.write(1, bytes([index]))
        return
    extra = b""
    if events:
        extra = json.dumps([(e["type"], e["message"]) for e in events], ensure_ascii=False).encode(
            "utf-8", "replace"
        )
        events.clear()
    packet = bytes([index, int(disabled)]) + extra
    if len(packet) > MAX_REPLY:
        raise ValueError("Too many diagnostics")
    data = memoryview(b"\xff" + len(packet).to_bytes(4, "big") + packet)
    while data:
        data = data[os.write(1, data) :]


def load_game(engine):
    path, code = engine
    namespace = {"__file__": path, "__name__": "winter_engine"}
    exec(code, namespace)  # noqa: S102 - packaged engine under the game filter
    return namespace


def player_main(channel, engine, sandbox):
    os.dup2(channel, 0)
    os.dup2(channel, 1)
    os.dup2(os.open(os.devnull, os.O_WRONLY), 2)
    if sys.platform == "darwin":
        for fd in os.listdir("/dev/fd"):
            if int(fd) > 2:
                try:
                    os.close(int(fd))
                except OSError:  # listdir's own descriptor
                    pass
    else:
        os.closerange(3, 2**31 - 1)
    stream = os.fdopen(0, "rb")
    if sandbox:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_AS, (40 << 20, 40 << 20))
        restrict_game_process(preload=True)
    game = load_game(engine)

    def checked_exec(code, scope):
        check_player_code(code)
        exec(code, scope)  # noqa: S102 - only in the locked-down child

    if sandbox:
        restrict_game_process(bot=True)
    os.write(1, b"R")

    def receive():
        size = int.from_bytes(stream.read(4), "big")
        return marshal.loads(stream.read(size))

    source, player = receive()
    commands = commands_for(game, player)
    events = []
    bot = game["Bot"](source, player, events, load_code=checked_exec)
    reply(
        sum(1 << i for i, key in enumerate(FLAGS) if getattr(bot, key, False)), events, bot.disabled
    )
    while not bot.disabled:
        tick, x, y, observation = receive()
        columns, *state = marshal.loads(observation)
        action = bot.choose(tick, x, y, [list(col) for col in columns], *state)
        reply(commands.index(action), events, bot.disabled)


class Channel:
    def __init__(self, pid, fd):
        self.pid = pid
        self.fd = fd
        os.set_blocking(fd, False)
        self.poll = select.poll()
        self.poll.register(fd, select.POLLIN)

    def close(self):
        if self.fd == -1:
            return
        os.close(self.fd)
        self.fd = -1
        try:
            os.kill(self.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        os.waitpid(self.pid, 0)

    def wait(self, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not self.poll.poll(int(remaining * 1000) + 1):
            raise TimeoutError("Player deadline")

    def read(self, size, deadline):
        data = bytearray()
        while len(data) < size:
            self.wait(deadline)
            chunk = os.read(self.fd, size - len(data))
            if not chunk:
                raise EOFError
            data.extend(chunk)
        return bytes(data)

    def request(self, message):
        deadline = time.monotonic() + WALL_SECONDS
        payload = marshal.dumps(message)
        data = memoryview(len(payload).to_bytes(4, "big") + payload)
        while data:
            try:
                data = data[os.write(self.fd, data) :]
            except BlockingIOError:
                self.poll.modify(self.fd, select.POLLOUT)
                try:
                    self.wait(deadline)
                finally:
                    self.poll.modify(self.fd, select.POLLIN)
        index = self.read(1, deadline)[0]
        if index != 255:
            return index, False, b""
        size = int.from_bytes(self.read(4, deadline), "big")
        if not 2 <= size <= MAX_REPLY:
            raise ValueError("Invalid player reply length")
        packet = self.read(size, deadline)
        return packet[0], bool(packet[1]), packet[2:]


def spawn(engine, sandbox):
    judge, child = socket.socketpair()
    pid = os.fork()
    if not pid:
        try:
            player_main(child.fileno(), engine, sandbox)
        finally:
            os._exit(1)
    child.close()
    return Channel(pid, judge.detach())


def bot_factory(game, channels):
    available = iter(channels)
    # The forest supplies one shared view per team per tick. The sleigh game
    # supplies a different view for every role, including legacy signatures.
    shared_view = game.get("SHARED_TEAM_VIEW", False)
    views = {}

    class RemoteBot(TeamBot):
        """Keep debug snapshots and event attribution on the judge side."""

        choose = game["Bot"].choose

        def __init__(self, source, player, events):
            super().__init__(player, events)
            self.channel = next(available)
            self.commands = commands_for(game, player)
            self.warnings = 0
            identity = {k: player[k] for k in ("team_id", "slot", "role")}
            flags = self.exchange((source, identity), loading=True)
            for i, key in enumerate(FLAGS):
                setattr(self, key, bool(flags & (1 << i)))

        def call(self, fn, *, loading=False):
            # The CPU timer runs in the child. The parent enforces a separate
            # wall deadline covering the whole request including the response.
            return fn()

        def move(self, x, y, field, *state):
            team = self.player["team_id"]
            cached = views.get(team)
            if shared_view and cached and cached[0] == self.tick:
                observation = cached[1]
            else:
                observation = marshal.dumps((["".join(col) for col in field], *state))
                if shared_view:
                    views[team] = self.tick, observation
            return self.exchange((self.tick, x, y, observation))

        def diagnostics(self, raw, loading):
            items = json.loads(raw)
            if type(items) is not list or len(items) > 62:
                raise ValueError
            for item in items:
                if type(item) is not list or len(item) != 2:
                    raise ValueError
                kind, message = item
                if type(kind) is not str or kind not in EVENTS or type(message) is not str:
                    raise ValueError
                message = message[:480].replace("\x00", "�").encode("utf-8", "replace").decode()
                if kind == "bot_print":
                    self.log(message)
                elif kind == "bot_timeout":
                    self.timeouts += 1
                    self.disabled = self.disabled or loading or self.timeouts >= MAX_TIMEOUTS
                    self._timeout(message)
                elif kind == "bot_error":
                    self.warnings += 1
                    if self.warnings > 2:
                        raise ValueError
                    if self.disabled:
                        self.replay_status = {
                            "reason": "compile" if loading else "runtime",
                            "turn": self.turn,
                            "disabled": True,
                        }
                    self.event("bot_error", message)

        def exchange(self, message, *, loading=False):
            try:
                index, self.disabled, raw = self.channel.request(message)
                if raw:
                    self.diagnostics(raw, loading)
                if loading:
                    if index >= 1 << len(FLAGS):
                        raise ValueError
                    return index
                return "stay" if self.disabled else self.commands[index]
            except (OSError, EOFError, ValueError, IndexError, RecursionError):
                self.disabled = True
                self.replay_status = {"reason": "runtime", "turn": self.turn, "disabled": True}
                self.event("bot_error", "Нет корректного ответа от процесса игрока. Бот отключён.")
                return 0 if loading else "stay"
            finally:
                if self.disabled:
                    self.channel.close()

    return RemoteBot


def main():
    engine, context_fd, count, sandbox = sys.argv[1:]
    sandbox = bool(int(sandbox))
    channels = []
    # Share immutable Python code and library pages across slots. No game
    # instructions run until the process-specific seccomp policy is active.
    for name in ("ast", "dataclasses", "typing", "random", "copy", "math", "heapq"):
        importlib.import_module(name)
    engine = engine, compile(Path(engine).read_bytes(), engine, "exec", dont_inherit=True)
    gc.freeze()
    try:
        for _ in range(int(count)):
            channels.append(spawn(engine, sandbox))
        if sandbox:
            restrict_game_process(judge=True)
        deadline = time.monotonic() + 5.0
        for channel in channels:
            if channel.read(1, deadline) != b"R":
                raise RuntimeError("Player isolation unavailable")
        with os.fdopen(int(context_fd), "rb") as stream:
            context = json.load(stream)
        game = load_game(engine)
        if "bot_factory" not in game["run"].__code__.co_varnames:
            raise RuntimeError("Frozen winter package requires an updated engine")
        result = game["run"](context, bot_factory=bot_factory(game, channels))
    finally:
        for channel in channels:
            channel.close()
    data = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
    if len(data) + 1 > int(os.environ["AGP_OUTPUT_LIMIT_BYTES"]):
        raise RuntimeError("Game engine output limit exceeded")
    sys.stdout.buffer.write(data + b"\n")


if __name__ == "__main__":
    main()
