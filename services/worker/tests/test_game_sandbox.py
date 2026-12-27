import json
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

from worker_service import game_runtime
from worker_service.game_sandbox import check_player_code


@pytest.mark.parametrize("source", [
    "def f(a):\n    return a._private",
    "def f(a):\n    return [v._private for v in a]",
    "def f(a):\n    return getattr(a, 'label')",
])
def test_private_access_is_rejected_before_loading(source):
    with pytest.raises(PermissionError) as error:
        check_player_code(compile(source, "<bot>", "exec"))
    assert error.value.lineno == 2


def test_normal_instance_and_imports_are_accepted():
    check_player_code(compile(
        "from random import choice\nclass Bot:\n"
        "    def __init__(self):\n        self.step = choice([1, 2])\n", "<bot>", "exec"
    ))


def test_tic_tac_toe_reports_forbidden_attribute_without_running_player():
    engine = Path(__file__).resolve().parents[3] / "games/tic_tac_toe/engine.py"
    source = "import random\ndef make_choice(field, role):\n    return random._private"
    result = subprocess.run(
        [sys.executable, game_runtime.__file__, str(engine)],
        env={**os.environ, "AGP_RUN_CONTEXT": json.dumps({"codes_by_slot": {"bot": source}})},
        text=True, capture_output=True, check=True, timeout=5,
    )
    errors = [e for e in json.loads(result.stdout)["events"] if e["type"] == "compile_error"]
    assert errors[0]["line"] == 3
    assert "PermissionError" in errors[0]["message"]


@pytest.mark.skipif(sys.platform != "linux", reason="Linux game container only")
def test_game_process_cannot_start_program_or_create_socket(tmp_path):
    from worker_service.main import _build_package_archive

    game = tmp_path / "game"
    game.mkdir()
    engine = game / "engine.py"
    engine.write_text(
        "import json, socket, subprocess\n"
        "denied = 0\n"
        "for action in (socket.socket, lambda: subprocess.run(['/bin/true'], check=True)):\n"
        "    try: action()\n"
        "    except PermissionError: denied += 1\n"
        "print(json.dumps({'denied': denied}))\n"
    )
    with tarfile.open(fileobj=BytesIO(_build_package_archive(game)), mode="r:gz") as archive:
        archive.extractall(tmp_path / "runtime", filter="data")
    result = subprocess.run(
        [sys.executable, ".agp-runtime/supervisor.py", "engine.py", "3"],
        cwd=tmp_path / "runtime", text=True, capture_output=True, check=True, timeout=5,
    )
    assert json.loads(result.stdout) == {"denied": 2}
