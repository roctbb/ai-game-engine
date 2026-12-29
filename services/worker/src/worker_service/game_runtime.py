"""Per-program CPU limits and bounded diagnostics around a game entrypoint.

This file is also included in isolated game archives; the Docker runner requires libseccomp.
Player code keeps its existing signature, globals and restricted builtins.
"""
from __future__ import annotations

import ast
import builtins
from contextlib import redirect_stdout
import dis
from functools import wraps
from itertools import islice
import json
import math
import os
from pathlib import Path
import runpy
import sys
import tempfile
import types

if __package__:
    from .game_sandbox import check_player_code, restrict_game_process
    from .arena_bot_runtime import BudgetExceeded, TurnBudget
else:
    from game_sandbox import check_player_code, restrict_game_process
    from arena_bot_runtime import BudgetExceeded, TurnBudget


class BoundedOutput:
    """Spool engine prints to disk, retaining the same final JSON-line protocol."""
    def __init__(self):
        self.stream = tempfile.TemporaryFile(mode='w+', encoding='utf-8')
        self.limit = int(os.getenv('AGP_OUTPUT_LIMIT_BYTES', str(64 * 1024 * 1024)))
        self.size = 0

    def write(self, text):
        self.size += len(text.encode('utf-8'))
        if self.size > self.limit:
            raise RuntimeError('Game engine output limit exceeded')
        return self.stream.write(text)

    def flush(self):
        self.stream.flush()

    def last_line(self):
        self.stream.seek(0)
        last = ''
        for line in self.stream:
            if line.strip():
                last = line
        if not last:
            raise RuntimeError('Game engine did not print result payload')
        return last


def preview(value: object, depth: int = 0) -> object:
    kind = type(value)
    if value is None or kind is bool:
        return value
    if kind is int:
        return value if value.bit_length() < 128 else "большое число"
    if kind is float:
        return value if math.isfinite(value) else str(value)
    if kind is str:
        return value[:240] + ("…" if len(value) > 240 else "")
    if depth >= 3:
        return "…"
    if kind in (list, tuple, set, frozenset):
        values = list(islice(value, 16))
        result = [preview(item, depth + 1) for item in values]
        if len(value) > 16:
            result.append(f"… ещё {len(value) - 16}")
        return result
    if kind is dict:
        return {str(key)[:80]: preview(item, depth + 1) for key, item in islice(value.items(), 16)
                if type(key) in (str, int, float, bool)}
    return f"<{kind.__name__}>"


def execute(entrypoint: str) -> None:
    # Populate the engine contract only after the last exec (Linux MAX_ARG_STRLEN).
    if path := os.environ.pop("AGP_CONTEXT_PATH", None):
        os.environ["AGP_RUN_CONTEXT"] = Path(path).read_text(encoding="utf-8")
    context = json.loads(os.environ.get("AGP_RUN_CONTEXT", "{}"))
    entrypoint = str(Path(entrypoint).resolve())
    single = context.get("run_kind") == "single_task"
    sources = context.get("codes_by_slot") or {}
    source_slots = {source.strip(): str(slot) for slot, source in sources.items() if isinstance(source, str)}
    for player in context.get("participants") or ():
        if isinstance(player, dict):
            for slot, source in (player.get("codes_by_slot") or {}).items():
                if isinstance(source, str):
                    source_slots.setdefault(source.strip(), str(slot))
    debug = single and context.get("debug_trace") is True
    events: list[dict[str, object]] = []
    calls: dict[int, dict[str, object]] = {}
    errors: set[tuple[str, object, str]] = set()
    error_objects: list[BaseException] = []
    debug_count = 0
    debug_bytes = 0
    limited = False
    original_exec = builtins.exec

    def add_error(slot: str, tick: int, exc: BaseException, line: int | None) -> None:
        key = (slot, line, type(exc).__name__)
        if any(exc is previous for previous in error_objects) or key in errors or len(errors) >= 32:
            return
        if line is None and any(role == slot and name == type(exc).__name__ for role, _, name in errors):
            return
        error_objects.append(exc)
        errors.add(key)
        events.append({"type": "bot_error", "tick": tick, "role": slot, "line": line,
                       "message": f"{type(exc).__name__}: {str(exc)[:800]}"})

    def instrumented_exec(source, globals=None, locals=None, **kwargs):
        caller = sys._getframe(1)
        if globals is None:
            globals, locals = caller.f_globals, caller.f_locals if locals is None else locals
        elif locals is None:
            locals = globals
        # Only intercept the engine loading a player into its own namespace.
        # Engines using TurnBudget directly compile with their own filename.
        if caller.f_code.co_filename != entrypoint or globals is not locals or globals is caller.f_globals:
            return original_exec(source, globals, locals, **kwargs)
        if isinstance(source, types.CodeType) and not source.co_filename.startswith("<bot:"):
            # Some engines compile their own code objects and enforce their own
            # timeouts. They still use the same player language restrictions.
            check_player_code(source)
        if isinstance(source, str):
            mapped = source_slots.get(source.strip())
            if mapped is None and "__builtins__" not in globals:
                return original_exec(source, globals, locals, **kwargs)
            values = caller.f_locals
            slot = str(values.get("slot_key") or values.get("slot") or values.get("role") or mapped or "agent")
        elif isinstance(source, types.CodeType) and source.co_filename.startswith("<bot:"):
            slot = source.co_filename[5:-1]
        else:
            return original_exec(source, globals, locals, **kwargs)

        budget = TurnBudget()
        # Internal calls and recursion stay inside a single timed invocation.
        scope = globals.copy()

        def timeout(message):
            events.append({"type": "bot_timeout", "role": slot, "slot_key": slot,
                           "tick": tick_for(sys._getframe()), "message": message})

        def load():
            code = compile(source, f"<bot:{slot}>", "exec") if isinstance(source, str) else source
            check_player_code(code)
            original_exec(code, scope, scope, **kwargs)

        try:
            budget.invoke(load, timeout, loading=True)
        except (SyntaxError, PermissionError) as exc:
            if single:
                add_error(slot, 0, exc, getattr(exc, "lineno", None))
            raise
        if budget.disabled:
            return

        def guarded(fn):
            @wraps(fn)
            def call(*args, **kw):
                return budget.invoke(lambda: fn(*args, **kw), timeout)
            return call

        for name, value in scope.items():
            if isinstance(value, types.FunctionType) and value.__globals__ is scope:
                value = guarded(value)
            elif name == "Bot" and isinstance(value, type):
                for method, fn in vars(value).items():
                    if isinstance(fn, types.FunctionType) and fn.__globals__ is scope:
                        setattr(value, method, guarded(fn))
            globals[name] = value

    def tick_for(frame) -> int:
        parent = frame.f_back
        for _ in range(12):
            if parent is None:
                break
            values = parent.f_locals
            pc = values.get("print_context") or values.get("clock")
            if type(pc) is dict and type(pc.get("tick")) is int:
                return max(0, pc["tick"])
            for key in ("turn", "tick", "turn_index"):
                if type(values.get(key)) is int and not parent.f_code.co_filename.startswith("<bot:"):
                    return max(0, values[key])
            parent = parent.f_back
        return 0

    def trace(frame, event, arg):
        nonlocal debug_count, debug_bytes, limited
        filename = frame.f_code.co_filename
        bot = filename.startswith("<bot:")
        fn = frame.f_locals.get("fn") if frame.f_code.co_name == "_safe_call" else None
        if isinstance(fn, types.FunctionType):
            fn = getattr(fn, "__wrapped__", fn)
        safe_call = isinstance(fn, types.FunctionType) and fn.__code__.co_filename.startswith("<bot:")
        if not bot and not safe_call:
            return None
        frame.f_trace_lines = False
        frame.f_trace_opcodes = False
        key = id(frame)
        if event == "call":
            if frame.f_code.co_name == "<module>":
                return trace
            parent_bot = frame.f_back is not None and frame.f_back.f_code.co_filename.startswith("<bot:")
            slot = filename[5:-1] if bot else fn.__code__.co_filename[5:-1]
            names = frame.f_code.co_varnames[:frame.f_code.co_argcount + frame.f_code.co_kwonlyargcount]
            calls[key] = {"slot": slot, "tick": tick_for(frame), "top": bot and not parent_bot,
                          "arguments": {name: preview(frame.f_locals.get(name)) for name in names} if debug and bot and not parent_bot else {}}
        elif event == "exception":
            call = calls.get(key)
            if call is not None:
                call["exception"] = (arg[1], frame.f_lineno if bot else None)
        elif event == "return":
            call = calls.pop(key, None)
            if call is None:
                return trace
            failed = arg is None and "exception" in call and (
                not bot or dis.opname[frame.f_code.co_code[frame.f_lasti]] not in ("RETURN_VALUE", "RETURN_CONST")
            )
            if failed and isinstance(call["exception"][0], (BudgetExceeded, GeneratorExit)):
                # Timeouts already have an event. Short-circuited generators close normally.
                return trace
            if failed:
                exc, line = call["exception"]
                add_error(call["slot"], call["tick"], exc, line)
            if debug and call["top"]:
                snapshot = {"type": "debug_snapshot", "tick": call["tick"], "role": call["slot"],
                            "function": frame.f_code.co_name, "line": frame.f_lineno,
                            "arguments": call["arguments"], "locals": {
                                name: preview(value) for name, value in islice(frame.f_locals.items(), 24)
                                if name not in call["arguments"] and not name.startswith("__") and not callable(value)}, "returned": preview(arg)}
                if failed:
                    snapshot["exception"] = f"{type(call['exception'][0]).__name__}: {str(call['exception'][0])[:300]}"
                size = len(json.dumps(snapshot, ensure_ascii=False))
                if debug_count < 500 and debug_bytes + size <= 1_000_000:
                    events.append(snapshot)
                    debug_count += 1
                    debug_bytes += size
                elif not limited:
                    events.append({"type": "debug_limit", "tick": call["tick"], "message": "Достигнут лимит отладочной записи. Игра продолжена без записи переменных."})
                    limited = True
        return trace

    output = BoundedOutput()
    builtins.exec = instrumented_exec
    if single:
        sys.settrace(trace)
    try:
        with redirect_stdout(output):
            runpy.run_path(entrypoint, run_name="__main__")
        result = output.last_line()
    finally:
        if single:
            sys.settrace(None)
        builtins.exec = original_exec
        output.stream.close()
    if not events and not debug:
        sys.stdout.write(result)
        return
    payload = json.loads(result)
    if events:
        payload.setdefault("events", []).extend(events)
    if errors:
        payload.setdefault("metrics", {})["bot_errors"] = len(errors)
    if debug:
        payload["debug_recorded"] = debug_count
        payload["debug_truncated"] = limited
    print(json.dumps(payload, ensure_ascii=False))


def isolated_processes(engine: Path, context: dict) -> int:
    """Read the frozen package only. Nothing from it executes before sandboxing."""
    entry = Path(context.get("engine_entrypoint") or engine.name)
    if entry.is_absolute() or ".." in entry.parts or not entry.parts or len(entry.parts) > len(engine.parents):
        raise ValueError("Invalid engine entrypoint")
    root = engine.parents[len(entry.parts) - 1]
    if root / entry != engine:
        raise ValueError("Mismatched engine entrypoint")
    profile = root / "arena.json"
    config = json.loads(profile.read_bytes()).get("isolated_bots") if profile.is_file() else None
    participants = context.get("participants") or []
    if config is not None:
        slots, minimum, maximum = (config[key] for key in ("slots", "min_players", "max_players"))
        if any(type(n) is not int for n in (slots, minimum, maximum)):
            raise ValueError("Invalid isolated bot limits")
    else:
        # Previously frozen packages predate arena.json. A judge with an explicit
        # bot_factory argument must still run in isolated processes, even after a rename.
        source = engine.read_bytes()
        if b"bot_factory" not in source:
            return 0
        if not any(
            isinstance(f, ast.FunctionDef) and f.name == "run"
            and any(arg.arg == "bot_factory" for arg in (*f.args.args, *f.args.kwonlyargs))
            for f in ast.parse(source).body
        ):
            return 0
        slots = max((len(p.get("codes_by_slot", {})) for p in participants),
                    default=len(context.get("codes_by_slot", {})))
        minimum, maximum = 2, 32 // max(1, slots)
    count = len(participants) or minimum
    if (not 1 <= minimum <= count <= maximum or slots < 1 or slots * maximum > 32
            or len({p["team_id"] for p in participants}) != len(participants)):
        raise ValueError("Invalid isolated match roster")
    return count * slots


def start_isolated_runtime(engine: Path, sandbox: bool) -> None:
    package = os.environ.get("AGP_CONTEXT_PATH")
    raw = Path(package).read_bytes() if package else os.environ.get("AGP_RUN_CONTEXT", "{}").encode()
    count = isolated_processes(engine, json.loads(raw))
    if not count:
        return
    # Start clean before forking. No player inherits the context, source
    # strings, worker environment or a live judge object.
    with tempfile.TemporaryFile() as stream:
        stream.write(raw)
        stream.seek(0)
        os.set_inheritable(stream.fileno(), True)
        command = [
            sys.executable, "-I", "-B", str(Path(__file__).with_name("isolated_runtime.py")),
            str(engine), str(stream.fileno()), str(count), str(int(sandbox)),
        ]
        limit = os.getenv("AGP_OUTPUT_LIMIT_BYTES", str(64 * 1024 * 1024))
        os.execve(sys.executable, command, {"AGP_OUTPUT_LIMIT_BYTES": limit})


if __name__ == "__main__":
    sandbox = sys.argv[2:] == ["--sandbox"]
    start_isolated_runtime(Path(sys.argv[1]).resolve(), sandbox)
    if sandbox:
        restrict_game_process()
    execute(sys.argv[1])
