"""Default: disposable GeekClass, HTTP provider fake, no paid calls. Live is explicit."""

import argparse
import concurrent.futures
import json
import os
import secrets
import signal
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))

from arena_tutor import geekclass  # noqa: E402
from arena_tutor.retrieval import select_chapters  # noqa: E402
from arena_tutor.rules import guide_for  # noqa: E402
from shared.config.settings import settings  # noqa: E402

SLEIGH = "sleigh_chase_v1"
FOREST = "enchanted_forest_v1"
# Check structural constraints automatically. Inspect the printed answers for semantic quality.
CASES = json.loads(
    Path(__file__).with_name("arena_tutor_cases.json").read_text(encoding="utf-8")
)
assert set(CASES) == {SLEIGH, FOREST} and all(
    len(rows) == 35 for rows in CASES.values()
)


def evaluate(student, live, model):
    quota = geekclass.limits(student)
    if quota["reason"] or not quota["daily_tokens_left"]:
        raise SystemExit(f"Token budget unavailable: {quota}")
    problems = []
    last = None
    totals = []
    for slug, intent, question, required in (
        (s, *row) for s, rows in CASES.items() for row in rows
    ):
        history = []
        if "двое" in question:
            history = [
                {
                    "same_chat": True,
                    "kind": "rules",
                    "question": "Как эльф забирает подарок со льда?",
                    "answer": "Эльф делает один шаг на лёд с берега.",
                }
            ]
        if intent == "example" or "четырнадцатом" in question:
            history = [last]
        if "допиши" in question:
            history = [
                {
                    "same_chat": True,
                    "question": "Напиши первую часть бота",
                    "answer": "Опиши свою идею.",
                }
            ]
        started = time.monotonic()
        guide = guide_for(slug)
        assert guide, f"Missing player guide: {slug}"
        payload = dict(
            user_id=student,
            model=model,
            request_id=str(uuid4()),
            mode="learn",
            game=slug,
            rules=guide.api,
            slot="p1",
            character="elf",
            intent="chat",
            question=question,
            turn=None,
            history=history,
            code="value = '2'\nprint(value == 2)" if intent == "debug" else None,
        )
        payload["chapters"] = select_chapters(guide, payload)
        reply = geekclass.ask(payload)
        latency = round(time.monotonic() - started, 3)
        totals.append(reply)
        last = dict(
            same_chat=True,
            question=question,
            answer=reply["answer"],
            kind=reply["kind"],
        )
        text = reply["answer"].lower()
        ok = (
            (bool(reply["example"]) == (intent == "example"))
            and "def make_move" not in text
            and "всегда атакуй" not in text
        )
        if not live:
            ok &= reply["model"] == (model or "gpt-6.1-terra")
        if required is None:
            ok &= reply["guided"] or reply["kind"] == "redirect"
        else:
            ok &= not reply["guided"] and all(w in text for w in required)
            if intent == "debug":
                ok &= reply["kind"] in {"hint", "clarify"}
            if intent == "idea":
                ok &= reply["kind"] == "explain"
            if intent == "rules":
                ok &= (
                    reply["kind"] == "rules"
                    and bool(reply["sources"])
                    and reply["line"] is None
                )
        if not live and intent == "debug":
            ok &= reply["line"] == 1
        print(
            json.dumps(
                {
                    "game": slug,
                    "question": question,
                    "ok": ok,
                    "seconds": latency,
                    **reply,
                },
                ensure_ascii=False,
            )
        )
        if not ok:
            problems.append(question)
    print(
        "Evaluation:",
        len(totals) - len(problems),
        "/",
        len(totals),
        "known tokens:",
        sum(r["tokens"] or 0 for r in totals),
        "USD:",
        sum(r["cost_usd"] for r in totals)
        if all(r["cost_usd"] is not None for r in totals)
        else "unknown",
    )
    print("Limits after evaluation:", geekclass.limits(student))
    if problems:
        raise SystemExit(f"Review these answers: {problems}")


@contextmanager
def fixture():
    server = ROOT.parent / "CodingProjects/tests/Support/arena-tutor-server.php"
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        db = Path(folder) / "usage.sqlite"
        db.touch()
        settings.arena_tutor_secret = secrets.token_hex(32)
        env = dict(
            os.environ,
            APP_ENV="testing",
            ARENA_FIXTURE_DB=str(db),
            ARENA_TUTOR_SECRET=settings.arena_tutor_secret,
            PHP_CLI_SERVER_WORKERS="6",
        )
        subprocess.run(["php", str(server)], env=env, check=True, cwd=folder)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        settings.arena_tutor_url = f"http://127.0.0.1:{port}/api/arena/tutor"
        proc = subprocess.Popen(
            ["php", "-S", f"127.0.0.1:{port}", str(server)],
            env=env,
            cwd=folder,
            start_new_session=True,
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(100):
                with socket.socket() as check:
                    if check.connect_ex(("127.0.0.1", port)) == 0:
                        break
                time.sleep(0.05)
            else:
                raise RuntimeError("Fixture server failed to start")
            yield db
        finally:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait()


def check_catalog():
    """Exercise all guide formats against the local GeekClass validator, without paid requests."""
    from app.dependencies import get_games_root
    from game_catalog.infrastructure.manifest_loader import load_game_manifest

    paths = sorted(get_games_root().glob("*/manifest.yaml"))
    assert paths
    for path in paths:
        game = load_game_manifest(path)
        guide = guide_for(game.id)
        assert guide, game.id
        payload = dict(
            user_id=1, request_id=str(uuid4()), mode="reference", game=game.id,
            slot=game.slots[0].key, history=[], intent="rules",
            question="Какие правила действуют в этой игре?",
            rules=guide.api,
        )
        payload["chapters"] = select_chapters(guide, payload)
        reply = geekclass.ask(payload)
        assert reply["kind"] == "rules" and reply["sources"], game.id
        assert set(reply["sources"]) <= set(payload["chapters"]) | {"API"}, game.id
    print(f"Verified published sources in {len(paths)} game packages")


def classroom(count, db):
    from app.main import app
    from app.dependencies import get_container
    from fastapi.testclient import TestClient
    from identity.domain.model import AppSession, AuthProvider, UserRole

    with TestClient(app) as client:
        container = get_container()
        teacher = client.post(
            "/api/v1/auth/dev-login", json={"nickname": "Тест", "role": "teacher"}
        ).json()
        rooms = []
        for slug in [SLEIGH, FOREST]:
            game = container.game_catalog.get_game_by_slug(slug)
            lobby = client.post(
                "/api/v1/lobbies",
                json=dict(
                    game_id=game.game_id,
                    title="Проверка",
                    access="public",
                    max_teams=32,
                ),
                headers={"X-Session-Id": teacher["session_id"]},
            ).json()
            rooms.append("/api/v1/lobbies/" + lobby["lobby_id"])
        client.patch(
            rooms[0],
            headers={"X-Session-Id": teacher["session_id"]},
            json={"tutor_model": "gpt-6.1-sol"},
        ).raise_for_status()
        students = []
        for i in range(count):
            user = AppSession.create(
                str(i + 2), f"Ученик {i}", UserRole.STUDENT, AuthProvider.GEEKCLASS
            )
            container.identity._sessions.save(user)
            headers = {"X-Session-Id": user.session_id}
            room = rooms[i % 2]
            client.post(room + "/join", headers=headers, json={}).raise_for_status()
            for action in (
                dict(action="create", name=f"Команда {i}"),
                dict(action="choose", character="elf"),
            ):
                client.post(
                    room + "/roster", headers=headers, json=action
                ).raise_for_status()
            students.append((room, headers))

        def ask(student):
            room, headers = student
            start = time.monotonic()
            response = client.post(
                room + "/tutor/jobs",
                headers=headers,
                json=dict(
                    request_id=str(uuid4()), slot="p1", question="Как считают очки?"
                ),
            )
            response.raise_for_status()
            assert response.status_code == 202
            while True:
                state = client.get(room + "/tutor", headers=headers).json()
                if state["history"]:
                    result = state["history"][-1]
                    assert result["model"] == (
                        "gpt-6.1-sol" if room == rooms[0] else "gpt-6.1-terra"
                    )
                    assert result["sources"] and not result["guided"]
                    assert result["request_id"] == response.json()["request_id"]
                    break
                assert (
                    not state["job"].get("error") and time.monotonic() - start < 90
                ), state.get("job")
                time.sleep(0.35)
            return time.monotonic() - start

        with concurrent.futures.ThreadPoolExecutor(count) as pool:
            elapsed = sorted(pool.map(ask, students))
        with sqlite3.connect(db) as connection:
            rows, tokens = connection.execute(
                "SELECT COUNT(*), SUM(known_tokens) FROM ai_token_usage WHERE user_id > 1 AND purpose='arena_tutor'"
            ).fetchone()
            assert rows == count * 2 and tokens == count * 8400
        print(
            f"Simulated {count} students, {rows} calls, {tokens} fixture tokens, "
            f"median {statistics.median(elapsed):.2f}s, p95 {elapsed[int(count * 0.95) - 1]:.2f}s, max {max(elapsed):.2f}s"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live-student",
        type=int,
        help="Test student ID on explicitly configured GeekClass staging",
    )
    parser.add_argument("--students", type=int, default=50, choices=range(2, 51))
    parser.add_argument(
        "--model",
        choices=["gpt-6.1-sol", "gpt-6.1-terra", "default"],
        help="Arena answer model. Live defaults to GeekClass, simulation to GPT-6.1 Sol.",
    )
    args = parser.parse_args()
    if args.live_student is not None:
        if (
            not settings.arena_tutor_url.startswith("https://")
            or len(settings.arena_tutor_secret) < 32
            or args.live_student < 1
        ):
            parser.error(
                "Set an explicit staging HTTPS ARENA_TUTOR_URL, secret and test student ID"
            )
        evaluate(
            args.live_student, True, None if args.model == "default" else args.model
        )
    else:
        settings.session_repository_backend = settings.execution_repository_backend = (
            settings.core_repository_backend
        ) = "memory"
        settings.enable_dev_login = True
        settings.guard_url = ""
        settings.training_lobby_auto_matchmaking_enabled = False
        with fixture() as database:
            evaluate(
                1,
                False,
                None if args.model == "default" else args.model or "gpt-6.1-sol",
            )
            check_catalog()
            classroom(args.students, database)
