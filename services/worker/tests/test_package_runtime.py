"""Contract tests with judges that are not installed in the catalog."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from worker_service import game_runtime, isolated_runtime


@pytest.mark.skipif(sys.platform != "linux", reason="Linux worker sandbox")
@pytest.mark.parametrize("teams", [1, 2, 4])
def test_isolated_auction_has_no_grid_or_predefined_roles(tmp_path: Path, teams: int):
    judge = tmp_path / "auction" / "judge.py"
    judge.parent.mkdir()
    judge.write_text("""
from arena_bot_runtime import TeamBot

COMMANDS = {"bid", "pass"}
IDLE_COMMAND = "pass"
BOT_FLAGS = ()

class Bot(TeamBot):
    def __init__(self, source, player, events, load_code):
        super().__init__(player, events)
        scope = {"__builtins__": {}}
        self.call(lambda: load_code(compile(source, "<bot>", "exec"), scope), loading=True)
        self.move = scope.get("offer")

    def choose(self, tick, *args):
        self.tick = tick
        return self.call(lambda: self.move(*args))

def run(context, bot_factory):
    events, choices = [], []
    for team in context["participants"]:
        program = team["codes_by_slot"]["bidder"]
        bot = bot_factory(program, {"team_id": team["team_id"], "slot": "bidder"}, events)
        choices.append(bot.choose(1, {"price": 7, "lots": (1, 2)}))
    return {"choices": choices, "events": events}
""")
    (tmp_path / "arena.json").write_text(json.dumps({
        "isolated_bots": {"slots": 1, "min_players": teams, "max_players": teams},
    }))
    context = {
        "engine_entrypoint": "auction/judge.py",
        "participants": [{"team_id": f"team-{i}", "codes_by_slot": {
            "bidder": 'def offer(snapshot): return "bid" if snapshot["price"] < 10 else "pass"'
            if i == 0 else "def offer(snapshot): return missing",
        }} for i in range(teams)],
    }
    assert game_runtime.isolated_processes(judge, context) == teams
    completed = subprocess.run(
        [sys.executable, game_runtime.__file__, str(judge), "--sandbox"],
        env={**os.environ, "AGP_RUN_CONTEXT": json.dumps(context)},
        cwd=tmp_path, check=True, capture_output=True, timeout=15,
    )
    result = json.loads(completed.stdout)
    assert result["choices"] == ["bid"] + ["pass"] * (teams - 1)
    assert [event["team_id"] for event in result["events"]] == [f"team-{i}" for i in range(1, teams)]


def test_legacy_judge_is_still_discovered_in_a_renamed_frozen_package(tmp_path):
    judge = tmp_path / "arbitrary.py"
    judge.write_text("""
class Bot:
    def __init__(self):
        self.flag = False
        self.name = ""

def run(context, *, bot_factory=None):
    pass
""")
    context = {"participants": [{"team_id": name, "codes_by_slot": {"left": "", "right": ""}} for name in "abc"]}
    assert game_runtime.isolated_processes(judge, context) == 6
    assert isolated_runtime.legacy_bot_flags(judge.read_bytes()) == ("flag",)
    judge.write_text("def run(context): pass")
    assert game_runtime.isolated_processes(judge, context) == 0
