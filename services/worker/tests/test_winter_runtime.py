"""Tests use bundled strategies and synthetic players, never live submissions."""

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest
from worker_service import game_runtime
from worker_service import isolated_runtime as runtime

GAMES = Path(__file__).resolve().parents[3] / "games"
SLOTS = ("p1", "p2", "p3")
IDLE = "def make_move(*args): return 'stay'"


def context(slug, count=2):
    return {
        "game_package_dir": slug,
        "seed": "isolation-regression",
        "run_kind": "training_match",
        "debug_trace": True,
        "participants": [
            {"team_id": str(i), "codes_by_slot": dict.fromkeys(SLOTS, IDLE)} for i in range(count)
        ],
    }


def execute(ctx, tmp_path):
    path = tmp_path / "context.json"
    path.write_text(json.dumps(ctx))
    engine = GAMES / ctx["game_package_dir"] / "engine.py"
    args = [sys.executable, game_runtime.__file__, str(engine)]
    if sys.platform == "linux":
        args.append("--sandbox")
    result = subprocess.run(
        args,
        cwd=tmp_path,
        env={**os.environ, "AGP_CONTEXT_PATH": str(path)},
        capture_output=True,
        check=True,
        timeout=15,
    )
    return json.loads(result.stdout)


@pytest.mark.parametrize("slug,count", [("enchanted_forest", 4), ("sleigh_chase", 2)])
def test_matches_reference_per_frame_and_per_event(tmp_path, slug, count):
    game = GAMES / slug
    ctx = context(slug, count)
    for i, team in enumerate(ctx["participants"]):
        source = (game / "bots" / ("medium.py" if i % 2 else "easy.py")).read_text()
        team["codes_by_slot"] = dict.fromkeys(SLOTS, source)
    reference = runpy.run_path(str(game / "engine.py"))["run"](ctx)
    assert not [e for e in reference["events"] if e["type"] == "bot_error"]
    assert execute(ctx, tmp_path) == json.loads(json.dumps(reference))


@pytest.mark.parametrize("slug", ["enchanted_forest", "sleigh_chase"])
def test_random_is_repeatable_and_private_to_each_slot(tmp_path, slug):
    ctx = context(slug)
    ctx["debug_trace"] = False
    code = """import random
from random import randint, choice
print(random.random(), randint(1, 1000000))
def make_move(*args):
    import random as again
    if again is not random:
        raise ValueError("random was reloaded")
    moves = ["left", "right", "stay"]
    random.shuffle(moves)
    print(choice(moves), again.getrandbits(64))
    return "stay"
"""
    for team in ctx["participants"]:
        team["codes_by_slot"] = dict.fromkeys(SLOTS, code)

    def streams(result):
        logs = {}
        for event in result["events"]:
            assert event["type"] not in ("bot_error", "bot_timeout"), event
            if event["type"] == "bot_print":
                logs.setdefault((event["team_id"], event["slot_key"]), []).append(event["message"])
        return logs

    run = runpy.run_path(str(GAMES / slug / "engine.py"))["run"]
    expected = streams(run(ctx))
    assert len(expected) == 6 and len({seq[0] for seq in expected.values()}) == 6
    assert all(len(set(seq[1:])) > 1 for seq in expected.values())
    first = execute(ctx, tmp_path)
    assert streams(first) == expected
    assert streams(run({**ctx, "seed": "another-match"})) != expected

    # Resetting one bot's generator cannot affect teammates, opponents or the board.
    ctx["participants"][0]["codes_by_slot"]["p1"] = "import random\nrandom.seed(123)\n" + code
    after_reset = execute(ctx, tmp_path)
    assert after_reset["frames"] == first["frames"]
    changed = streams(after_reset)
    assert changed.pop(("0", "p1")) != expected.pop(("0", "p1"))
    assert changed == expected


@pytest.mark.parametrize("slug", ["enchanted_forest", "sleigh_chase"])
def test_errors_and_logs_stay_with_their_slot(tmp_path, slug):
    ctx = context(slug)
    ctx["participants"][0]["codes_by_slot"] = {
        "p1": "def make_move(:",
        "p2": "def make_move(*args): return missing",
        "p3": "n = 0\ndef make_move(*args):\n global n\n n += 1\n print(n)\n return 'stay'",
    }
    ctx["participants"][1]["codes_by_slot"]["p1"] = "def make_move(*args): return args._private"
    result = execute(ctx, tmp_path)
    errors = [e for e in result["events"] if e["type"] == "bot_error"]
    assert len(errors) == 3
    assert {e["message"].split(": ")[-2].split()[-1] for e in errors} == {
        "SyntaxError",
        "NameError",
        "PermissionError",
    }
    logs = [e for e in result["events"] if e["type"] == "bot_print"]
    assert [e["message"] for e in logs] == list(map(str, range(1, 61)))
    assert {(e["team_id"], e["slot_key"]) for e in logs} == {("0", "p3")}
    assert result["frames"][0]["frame"]["players"][0]["bot_status"]["reason"] == "compile"
    assert result["frames"][1]["frame"]["players"][1]["bot_status"]["reason"] == "runtime"


def test_legacy_and_board_only_sleigh_players(tmp_path):
    ctx = context("sleigh_chase")
    ctx["participants"][0]["codes_by_slot"].update(
        {
            "p1": "def make_move(x, y, field): return 'stay'",
            "p2": "def make_move(x, y, field, state):\n print(state['loaded'])\n return 'stay'",
            "p3": "def make_move(x, y, field, state):\n print(state['us']['snow'])\n return 'stay'",
        }
    )
    result = execute(ctx, tmp_path)
    assert not [e for e in result["events"] if e["type"] == "bot_error"]
    assert {e["slot_key"] for e in result["events"] if e["type"] == "bot_print"} == {"p2", "p3"}


@pytest.mark.parametrize(
    "reply",
    [
        (100, False, b""),
        (0, False, b"{}"),
        (0, False, b'[["other","invalid"]]'),
        (0, False, b"invalid json"),
        TimeoutError(),
        EOFError(),
    ],
)
def test_bad_reply_disables_only_its_sender(reply):
    class StubChannel:
        closed = False
        calls = 0

        def request(self, message):
            self.calls += 1
            if self.calls == 1:
                return 0, False, b""
            if isinstance(reply, Exception):
                raise reply
            return reply

        def close(self):
            self.closed = True

    channels = [StubChannel(), StubChannel()]
    events = []
    game = runpy.run_path(str(GAMES / "enchanted_forest/engine.py"))
    factory = runtime.bot_factory(game, channels)
    bots = [
        factory(IDLE, {"team_id": "team", "role": "deer", "slot": slot}, events)
        for slot in SLOTS[:2]
    ]
    assert bots[0].choose(0, 0, 0, [["."]], {}) == "stay"
    assert bots[0].disabled and channels[0].closed
    assert not bots[1].disabled and not channels[1].closed
    assert len(events) == 1 and events[0]["slot_key"] == "p1"


def test_player_closes_sparse_descriptors_without_scanning_unused_numbers():
    # Exercise real descriptors in a disposable process, including a large gap.
    script = """
import errno, os
from worker_service.isolated_runtime import close_inherited_fds

def no_range_scan(*args):
    raise AssertionError("range scan on a legacy kernel")

os.closerange = no_range_scan
fd = os.open(os.devnull, os.O_RDONLY)
os.dup2(fd, 200)
close_inherited_fds()
for stream in (0, 1, 2):
    os.fstat(stream)
for inherited in (fd, 200):
    try:
        os.fstat(inherited)
    except OSError as exc:
        assert exc.errno == errno.EBADF
    else:
        raise AssertionError(inherited)
"""
    subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(runtime.__file__).parents[1],
        stdin=subprocess.DEVNULL,
        check=True,
        timeout=5,
    )


@pytest.mark.skipif(sys.platform != "linux", reason="Linux seccomp and fork")
def test_separate_pids_and_no_file_access_after_setup(tmp_path):
    # A trusted test fixture measures the process before any source is used.
    engine = tmp_path / "engine.py"
    engine.write_text("""
import os
COMMANDS = {"stay"}
class Bot:
    disabled = False
    def choose(self, tick, *args):
        return "stay"

    def __init__(self, source, player, events, **kwargs):
        assert "AGP_RUN_CONTEXT" not in os.environ
        assert "AGP_CONTEXT_PATH" not in os.environ
        try:
            open(__file__, 'rb').close()
        except PermissionError:
            events.append(dict(type='bot_print', message=str(os.getpid())))

def run(context, bot_factory):
    events = []
    for i in range(6):
        bot_factory("", dict(team_id="team", role="deer", slot=str(i)), events)
    return dict(judge=os.getpid(), events=events)
""")
    result = subprocess.run(
        [sys.executable, game_runtime.__file__, str(engine), "--sandbox"],
        env={**os.environ, "AGP_RUN_CONTEXT": json.dumps(context("enchanted_forest"))},
        capture_output=True,
        check=True,
        timeout=10,
    )
    data = json.loads(result.stdout)
    assert len(data["events"]) == 6
    assert len({data["judge"], *(int(e["message"]) for e in data["events"])}) == 7


def test_cpu_limit_is_local_to_one_slot(tmp_path):
    ctx = context("enchanted_forest")
    ctx["participants"][0]["codes_by_slot"]["p1"] = "while True: pass"
    result = execute(ctx, tmp_path)
    failures = [e for e in result["events"] if e["type"] != "debug_snapshot"]
    assert [(e["type"], e["team_id"], e["slot_key"]) for e in failures] == [
        ("bot_timeout", "0", "p1")
    ]
    assert result["metrics"]["turns"] == 330
    assert {e["slot_key"] for e in result["events"] if e["team_id"] == "1"} == set(SLOTS)


@pytest.mark.parametrize("slug", ["enchanted_forest", "sleigh_chase"])
def test_worker_without_isolation_cannot_run_new_engine(slug):
    result = subprocess.run(
        [sys.executable, str(GAMES / slug / "engine.py")],
        check=False,
        env={
            **os.environ,
            "AGP_OUTPUT_LIMIT_BYTES": "67108864",
            "AGP_RUN_CONTEXT": json.dumps(context(slug)),
        },
        capture_output=True,
        timeout=5,
    )
    assert result.returncode != 0 and not result.stdout
    assert b"isolated player processes" in result.stderr
