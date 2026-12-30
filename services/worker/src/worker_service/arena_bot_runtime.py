"""Per-program runtime shared by isolated workers and browser checks."""
import gc
import random
import signal
import threading
import time
from types import ModuleType

LOAD_CPU_SECONDS = 0.5
TURN_CPU_SECONDS = 0.5
MAX_TIMEOUTS = 3


def _random_module(initial_seed):
    """Provide the standard generator methods without process-wide or OS randomness."""
    class Random(random.Random):
        def seed(self, a=None, version=2):
            super().seed(initial_seed if a is None else a, version)

    generator = Random()
    module = ModuleType("random")
    module.Random = Random
    for name in random.__all__:
        if hasattr(generator, name):
            setattr(module, name, getattr(generator, name))
    return module


def bot_imports(fallback, player, match_seed):
    """One lazy module per program, including imports inside make_move."""
    seed = repr((str(match_seed), player["team_id"], player["slot"]))
    module = None

    def load(name, globals=None, locals=None, fromlist=(), level=0):
        nonlocal module
        if name == "random" and not level:
            if module is None:
                module = _random_module(seed)
            return module
        return fallback(name, globals, locals, fromlist, level)

    return load


class BudgetExceeded(BaseException):
    pass


def interrupt(*args):
    raise BudgetExceeded()


class TurnBudget:
    """One instance per player program per match. Successful turns consume no future budget."""

    turn_cpu_seconds = TURN_CPU_SECONDS

    def __init__(self):
        self.running = False
        self.timeouts = 0
        self.disabled = False
        self.timed = hasattr(signal, "setitimer") and threading.current_thread() is threading.main_thread()

    def _invoke(self, fn, limit):
        if not self.timed:
            # Browser checks have an external worker deadline instead of signals.
            return fn()
        old = signal.signal(signal.SIGPROF, interrupt)
        try:
            signal.setitimer(signal.ITIMER_PROF, limit)
            return fn()
        finally:
            # A pending SIGPROF can arrive during cleanup. Restore the handler
            # even then and let the caller handle it as this player's timeout.
            try:
                signal.setitimer(signal.ITIMER_PROF, 0)
            finally:
                signal.signal(signal.SIGPROF, old)

    def invoke(self, fn, on_timeout, *, fallback=None, loading=False):
        if self.disabled:
            return fallback
        if self.running:
            return fn()
        self.running = True
        # Do not charge a player for a collection of the whole engine's objects.
        defer_gc = self.timed and gc.isenabled()
        if defer_gc:
            gc.disable()
        try:
            limit = LOAD_CPU_SECONDS if loading else self.turn_cpu_seconds
            start = time.process_time()
            result = self._invoke(fn, limit)
            if time.process_time() - start > limit:
                raise BudgetExceeded()
            return result
        except BudgetExceeded:
            self.timeouts += 1
            self.disabled = loading or self.timeouts >= MAX_TIMEOUTS
            if loading:
                message = "Превышено время запуска программы. Бот отключён до конца матча."
            else:
                status = "Бот отключён до конца матча." if self.disabled else "Ход пропущен."
                message = f"Превышен лимит {int(limit * 1000)} мс ({self.timeouts} из {MAX_TIMEOUTS}). {status}"
            on_timeout(message)
            return fallback
        finally:
            self.running = False
            if defer_gc:
                gc.enable()


class TeamBot(TurnBudget):
    """Common event and failure handling for games with individually scripted heroes."""

    turn_cpu_seconds = 1.0
    idle_command = "stay"

    def __init__(self, player, events):
        super().__init__()
        self.events = events
        self.player = player
        self.tick = self.turn = self.logs = 0
        self.record_turn = False
        self.replay_status = None
        self.failure = None

    def log(self, *args, sep=" ", end="\n", **kwargs):
        if self.logs < 60:
            self.logs += 1
            self.event("bot_print", sep.join(map(str, args)))

    def event(self, kind, message):
        self.events.append(dict(type=kind, tick=self.tick, team_id=self.player["team_id"],
                                slot_key=self.player["slot"], message=message[:480]))

    def replay_player(self, view, tick):
        # Public frames only contain the category, never source or exception text.
        status = self.replay_status
        if status and (status["disabled"] or tick - status["turn"] < 3):
            view["bot_status"] = status.copy()
        return view

    def _timeout(self, message):
        self.replay_status = dict(reason="timeout", turn=self.turn, disabled=self.disabled,
                                  count=self.timeouts, limit=MAX_TIMEOUTS)
        self.failure = dict(kind="runtime", message=message)
        self.event("bot_timeout", message)

    def call(self, fn, *, loading=False):
        if self.disabled:
            return self.idle_command
        self.failure = None
        try:
            return self.invoke(fn, self._timeout, fallback=self.idle_command, loading=loading)
        except Exception as error:
            self.disabled = True
            syntax = isinstance(error, SyntaxError) and error.filename == "<bot>"
            line = error.lineno if syntax else None
            tb = error.__traceback__
            while tb:
                if tb.tb_frame.f_code.co_filename == "<bot>":
                    line = tb.tb_lineno
                tb = tb.tb_next
            message = f"{type(error).__name__}: {error.msg if syntax else error}"[:420]
            kind = "compile" if syntax else "runtime"
            self.replay_status = dict(reason=kind, turn=self.turn, disabled=True)
            self.failure = dict(kind=kind, line=line, message=message)
            self.event("bot_error", (f"Строка {line} · " if line else "") + message)
            return self.idle_command
