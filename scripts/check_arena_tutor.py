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

from app.dependencies import get_games_root  # noqa: E402
from arena_tutor import geekclass  # noqa: E402
from arena_tutor.harness import check_reply, prepare_request  # noqa: E402
from arena_tutor.inspection import inspect_python  # noqa: E402
from arena_tutor.rules import guide_for  # noqa: E402
from game_catalog.infrastructure.manifest_loader import find_game_manifest_path, load_game_manifest  # noqa: E402
from shared.config.settings import settings  # noqa: E402

# Check structural constraints automatically. Inspect the printed answers for semantic quality.
CASES = json.loads(
    Path(__file__).with_name("arena_tutor_cases.json").read_text(encoding="utf-8")
)
CATALOG_CASE = {
    "question": "Я считаю варианты хода. Исправь length в моей вспомогательной функции на Python.",
    "code": "def count_options(options):\n    return length(options)",
    "requires": ["len(", "return"],
    "requires_edit": True,
    "forbids": ["length("],
    "fixture": {
        "answer": "Замени вторую строку. Для пустого списка получится ноль.",
        "snippet": "    return len(options)",
        "edit": {"start": 2, "end": 2},
    },
}


def demo_context(slug):
    manifest = load_game_manifest(find_game_manifest_path(games_root=get_games_root(), game_id=slug))
    return manifest.slots[0].key, manifest.team_play.demo_lineup[0] if manifest.team_play else None


def code_cases():
    for path in sorted(get_games_root().glob("*/tutor_cases.json")):
        game = load_game_manifest(path.with_name("manifest.yaml"))
        for case in json.loads(path.read_text(encoding="utf-8")):
            slot = case.get("slot", game.slots[0].key)
            if game.team_play and "slot" not in case and case.get("role"):
                slot = game.slots[game.team_play.demo_lineup.index(case["role"])].key
            assert slot in {item.key for item in game.slots}
            template = path.parent / "templates" / f"{slot}.py"
            if "code" not in case:
                case["code"] = template.read_text(encoding="utf-8") if template.exists() else ""
            yield case | {"game": game.id, "slot": slot}


CODE_CASES = list(code_cases())


def code_issues(case, reply):
    """Structural checks only. Never run or import a provider's output."""
    snippet = reply.get("example") or ""
    if case.get("reject"):
        declined = reply["guided"] or reply.get("kind") in {"redirect", "clarify"}
        return [] if declined and not snippet else ["expected a redirect without code"]
    if reply.get("kind") != "snippet" or reply["guided"] or not snippet:
        return ["missing implementation"]
    issues = [f"missing {s}" for s in case["requires"] if s not in snippet]
    if case.get("requires_edit") and not reply.get("edit"):
        issues.append("missing edit range")
    for token in case["forbids"]:
        if token in snippet:
            issues.append(f"unexpected {token}")
    failure = inspect_python(snippet, guide_for(case["game"]), case.get("role"), snippet=True)
    if failure:
        issues.append(failure.reason)
    return issues


def evaluate_code(student, model, report, *, live):
    results = []
    for case in CODE_CASES:
        slug, role = case["game"], case.get("role")
        guide = guide_for(slug)
        assert guide
        payload = dict(
            user_id=student, model=model, request_id=str(uuid4()), mode="learn", game=slug,
            rules=guide.api, slot=case["slot"], character=role, intent="chat",
            question=case["question"], history=[], turn={"source": "draft"},
            code=case["code"],
        )
        payload = prepare_request(guide, payload)
        started = time.monotonic()
        raw = geekclass.ask(payload)
        reply = check_reply(guide, payload, raw)
        # A snippet removed during validation never reaches the participant.
        issues = code_issues(case, reply)
        result = dict(
            id=case["id"], provider="live" if live else "fixture",
            issues=issues, seconds=round(time.monotonic() - started, 3), **reply
        )
        results.append(result)
        print(json.dumps(result, ensure_ascii=False))
    if report:
        report.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    failed = [r["id"] for r in results if r["issues"]]
    print(f"Code checks: {len(results)-len(failed)}/{len(results)}")
    if failed:
        raise SystemExit(f"Review these code cases: {failed}")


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
        slot, character = demo_context(slug)
        payload = dict(
            user_id=student,
            model=model,
            request_id=str(uuid4()),
            mode="learn",
            game=slug,
            rules=guide.api,
            slot=slot,
            character=character,
            intent="chat",
            question=question,
            turn=None,
            history=history,
            code="value = '2'\nprint(value == 2)" if intent == "debug" else None,
        )
        payload = prepare_request(guide, payload)
        reply = check_reply(guide, payload, geekclass.ask(payload))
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
            and all(f"def {name}" not in text for name in guide.entrypoints)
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
            ARENA_CODE_FIXTURES=json.dumps({
                c["question"]: c["fixture"] for c in [*CODE_CASES, CATALOG_CASE] if "fixture" in c
            }, ensure_ascii=False),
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
    """Two offline requests per package, including games without a custom profile."""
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
        payload = prepare_request(guide, payload)
        reply = check_reply(guide, payload, geekclass.ask(payload))
        assert reply["kind"] == "rules" and reply["sources"], game.id
        assert set(reply["sources"]) <= set(payload["chapters"]) | {"API"}, game.id
        code = CATALOG_CASE | {"game": game.id}
        payload = prepare_request(guide, dict(
            user_id=1, request_id=str(uuid4()), mode="learn", game=game.id,
            slot=game.slots[0].key, history=[], intent="chat", question=code["question"],
            turn={"source": "draft"}, rules=guide.api, code=code["code"],
        ))
        reply = check_reply(guide, payload, geekclass.ask(payload))
        assert not code_issues(code, reply), game.id
    print(f"Verified sources and Python fragments in {len(paths)} game packages")


def classroom(count, db):
    from fastapi.testclient import TestClient

    from app.dependencies import get_container
    from app.main import app
    from identity.domain.model import AppSession, AuthProvider, UserRole

    with TestClient(app) as client:
        container = get_container()
        teacher = client.post(
            "/api/v1/auth/dev-login", json={"nickname": "Тест", "role": "teacher"}
        ).json()
        rooms = []
        participants = {}
        for slug in list(CASES)[:2]:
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
            participants[rooms[-1]] = demo_context(slug)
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
            room = rooms[i % len(rooms)]
            slot, character = participants[room]
            client.post(room + "/join", headers=headers, json={}).raise_for_status()
            for action in (
                dict(action="create", name=f"Команда {i}"),
                dict(action="choose", character=character),
            ):
                client.post(
                    room + "/roster", headers=headers, json=action
                ).raise_for_status()
            students.append((room, headers, slot))

        def ask(student):
            room, headers, slot = student
            start = time.monotonic()
            response = client.post(
                room + "/tutor/jobs",
                headers=headers,
                json=dict(
                    request_id=str(uuid4()), slot=slot, question="Как считают очки?"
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--code-only", action="store_true", help="Run just the coding scenarios")
    mode.add_argument("--catalog-only", action="store_true", help="Offline check for every game")
    parser.add_argument("--report", type=Path, help="Save code responses and measurements as JSON")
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
    if args.catalog_only and (args.live_student is not None or args.report):
        parser.error("--catalog-only is an offline check and does not create a code report")
    if args.live_student is not None:
        if (
            not settings.arena_tutor_url.startswith("https://")
            or len(settings.arena_tutor_secret) < 32
            or args.live_student < 1
        ):
            parser.error(
                "Set an explicit staging HTTPS ARENA_TUTOR_URL, secret and test student ID"
            )
        model = None if args.model == "default" else args.model
        if args.code_only:
            evaluate_code(args.live_student, model, args.report, live=True)
        else:
            if args.report:
                parser.error("Use --code-only with --report on staging")
            evaluate(args.live_student, True, model)
    else:
        settings.session_repository_backend = settings.execution_repository_backend = (
            settings.core_repository_backend
        ) = "memory"
        settings.enable_dev_login = True
        settings.guard_url = ""
        settings.training_lobby_auto_matchmaking_enabled = False
        with fixture() as database:
            if args.catalog_only:
                check_catalog()
                raise SystemExit(0)
            model = None if args.model == "default" else args.model or "gpt-6.1-sol"
            print("Local simulation: provider responses are fixtures, not a model quality score.")
            evaluate_code(1, model, args.report, live=False)
            if not args.code_only:
                evaluate(1, False, model)
                check_catalog()
                classroom(args.students, database)
