"""One private process per player slot. Only the judge owns the match.

Started with -I and an anonymous context file. Fork before reading that file,
then close every inherited descriptor in the players. The judge sends trusted
observations (including tuple keys) via marshal. NEVER decode player data with
marshal or pickle. Replies are a command index plus optional bounded diagnostics.
"""

from __future__ import annotations

import ast
import errno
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
EVENTS = {"bot_timeout", "bot_error", "bot_print"}


def commands_for(game, player):
    commands = game["COMMANDS"]
    choices = sorted(commands[player["role"]] if isinstance(commands, dict) else commands)
    if not 1 <= len(choices) <= 255 or game.get("IDLE_COMMAND", "stay") not in choices:
        raise ValueError("Expected 1–255 commands including the idle command")
    return choices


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
    path, code, legacy_flags = engine
    namespace = {"__file__": path, "__name__": "isolated_engine", "BOT_FLAGS": legacy_flags}
    exec(code, namespace)  # noqa: S102 - packaged engine under the game filter
    flags = namespace["BOT_FLAGS"]
    if len(flags) > 7 or any(not key.isidentifier() or key.startswith("_") for key in flags):
        raise ValueError("Invalid bot flags")
    return namespace


def close_inherited_fds():
    # This child is single-threaded. On kernels without close_range, closing
    # through INT_MAX would take billions of syscalls before the ready signal.
    directory = "/proc/self/fd" if sys.platform == "linux" else "/dev/fd"
    for fd in map(int, os.listdir(directory)):
        if fd > 2:
            try:
                os.close(fd)
            except OSError as exc:
                if exc.errno != errno.EBADF:  # listdir already closed its own fd
                    raise


def player_main(channel, engine, sandbox):
    os.dup2(channel, 0)
    os.dup2(channel, 1)
    os.dup2(os.open(os.devnull, os.O_WRONLY), 2)
    close_inherited_fds()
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

    source, player, match_seed = receive()
    commands = commands_for(game, player)
    events = []
    game["Bot"].idle_command = game.get("IDLE_COMMAND", "stay")
    # Older frozen games do not take a seed in their bot constructor.
    options = {} if match_seed is None else {"match_seed": match_seed}
    bot = game["Bot"](source, player, events, load_code=checked_exec, **options)
    reply(
        sum(1 << i for i, key in enumerate(game["BOT_FLAGS"]) if getattr(bot, key, False)), events, bot.disabled
    )
    while not bot.disabled:
        message = receive()
        if len(message) == 2:
            tick, args = message
        else:
            tick, x, y, observation = message
            columns, *state = marshal.loads(observation)
            args = (x, y, [list(col) for col in columns], *state)
        action = bot.choose(tick, *args)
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
    # A shared observation may only be reused if the judge explicitly opts in.
    idle = game.get("IDLE_COMMAND", "stay")
    shared_view = game.get("SHARED_TEAM_VIEW", False)
    # Optional compact encoding for the (x, y, character grid, ...) protocol.
    # Older judges opted into it implicitly via SHARED_TEAM_VIEW.
    grid_view = game.get("GRID_OBSERVATION", shared_view)
    views = {}

    class RemoteBot(TeamBot):
        """Keep debug snapshots and event attribution on the judge side."""

        choose = game["Bot"].choose
        idle_command = idle

        def __init__(self, source, player, events, *, match_seed=None):
            super().__init__(player, events)
            self.channel = next(available)
            self.commands = commands_for(game, player)
            self.warnings = 0
            identity = {k: player[k] for k in ("team_id", "slot", "role") if k in player}
            flags = self.exchange((source, identity, match_seed), loading=True)
            for i, key in enumerate(game["BOT_FLAGS"]):
                setattr(self, key, bool(flags & (1 << i)))

        def call(self, fn, *, loading=False):
            # The CPU timer runs in the child. The parent enforces a separate
            # wall deadline covering the whole request including the response.
            return fn()

        def move(self, *args):
            if not grid_view:
                return self.exchange((self.tick, args))
            x, y, field, *state = args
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
                    if index >= 1 << len(game["BOT_FLAGS"]):
                        raise ValueError
                    return index
                return idle if self.disabled else self.commands[index]
            except (OSError, EOFError, ValueError, IndexError, RecursionError):
                self.disabled = True
                self.replay_status = {"reason": "runtime", "turn": self.turn, "disabled": True}
                self.event("bot_error", "Нет корректного ответа от процесса игрока. Бот отключён.")
                return 0 if loading else idle
            finally:
                if self.disabled:
                    self.channel.close()

    return RemoteBot


def legacy_bot_flags(source):
    """Old isolated packages initialized compatibility flags directly in Bot.__init__."""
    if b"BOT_FLAGS" in source:
        return ()
    return tuple(
        target.attr
        for cls in ast.parse(source).body if isinstance(cls, ast.ClassDef) and cls.name == "Bot"
        for fn in cls.body if isinstance(fn, ast.FunctionDef) and fn.name == "__init__"
        for node in fn.body if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Constant) and node.value.value is False
        for target in node.targets if isinstance(target, ast.Attribute)
        and isinstance(target.value, ast.Name) and target.value.id == "self"
    )


def main():
    engine, context_fd, count, sandbox = sys.argv[1:]
    sandbox = bool(int(sandbox))
    channels = []
    # Share immutable Python code and library pages across slots. No game
    # instructions run until the process-specific seccomp policy is active.
    for name in ("ast", "dataclasses", "typing", "random", "copy", "math", "heapq"):
        importlib.import_module(name)
    source = Path(engine).read_bytes()
    engine = engine, compile(source, engine, "exec", dont_inherit=True), legacy_bot_flags(source)
    del source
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
            raise RuntimeError("Frozen isolated package requires an updated engine")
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
