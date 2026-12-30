"""Common preparation and final checks for all Arena games, including the test runner."""

import re

from arena_tutor.edits import inspect_draft, inspect_edit
from arena_tutor.inspection import inspect_python
from arena_tutor.retrieval import select_evidence
from arena_tutor.routing import Route, code_follow_up, route_question
from arena_tutor.rules import Guide


def plan_chat(
    guide: Guide, prompt: str, slot: str, character: str | None, local: list[dict],
) -> Route:
    """Only the immediately preceding turn of this conversation can supply an implied subject."""
    previous = local[-1] if local else None
    if previous and (previous.get("slot"), previous.get("character")) != (slot, character):
        previous = None
    return route_question(guide, prompt, previous)


# Compatibility with older clients and saved questions from before structured reviews.
_RESULT = re.compile(
    r"(?P<title>.{1,80}) — (?P<status>пройдено|цель не достигнута|ошибка)"
    r"(?: за \d+ ход\.|, ходов \d+(?: \(раньше (?P<old>пройдено|не пройдено|ошибка), ходов \d+\))?)"
)


def _legacy_scenarios(question: str) -> list[dict]:
    if not question.startswith("Кратко прокомментируй проверки моего черновика."):
        return []
    return [
        {
            "title": item["title"],
            "passed": item["status"] == "пройдено",
            "previous": item["old"] == "пройдено" if item["old"] else None,
        }
        for line in question.splitlines()[2:]
        if (item := _RESULT.fullmatch(line))
    ]


def _review(scenarios: list[dict]) -> dict:
    if not scenarios:
        return {}
    review = {"passed": 0, "total": len(scenarios)}
    for item in scenarios:
        passed = item["passed"]
        review["passed"] += int(passed)
        if item.get("previous") is not None and item["previous"] != passed:
            review.setdefault("now_pass" if passed else "now_fail", []).append(item["title"])
    return review


def _last_check(turn: dict, scenarios: list[dict]) -> dict:
    """Optional evidence for a draft question, not a request to review the suite."""
    keys = ("title", "turn_number", "prompt", "error", "start", "step")
    summary = {key: turn[key] for key in keys if key in turn}
    if move := turn.get("move"):
        summary["move"] = {key: value for key, value in move.items() if key != "after"}
    if review := turn.get("review"):
        summary["scenarios"] = {
            key: value[:8] if isinstance(value, list) else value for key, value in review.items()
        }
        summary["scenarios"]["failed"] = [s["title"] for s in scenarios if not s["passed"]][:8]
    return summary


def prepare_request(guide: Guide, payload: dict) -> dict:
    """Build a fresh envelope from participant-visible data only. Do not change saved history."""
    data = payload.copy()
    turn = (payload.get("turn") or {}).copy()
    code = payload.get("code") or ""
    if turn.get("source") == "local_check":
        scenarios = turn.pop("scenarios", None)
        if scenarios is None and turn.get("action") != "context":
            scenarios = _legacy_scenarios(payload["question"])
        if review := _review(scenarios or []):
            turn["review"] = review
        spec = guide.profile.local_check
        move = turn.get("move") or {}
        if spec and spec.steps_field and move:
            steps = turn["state"].get(spec.steps_field) or {}
            if move["command"] in steps:
                turn["step"] = steps[move["command"]]
        if turn.get("action") == "context":
            # Keep the student's question in charge of chapter selection and code help.
            turn = {"source": "draft", "last_check": _last_check(turn, scenarios or [])}
    if turn and code and payload["mode"] != "reference":
        issue = inspect_draft(code, guide, payload.get("character"))
        if issue and (not turn.get("error") or issue.line == turn["error"].get("line")):
            turn["inspection"] = {"line": issue.line, "issue": issue.message, "reason": issue.reason}
            if issue.given is not None:
                turn["inspection"]["given"] = issue.given
    if turn:
        data["turn"] = turn
    data["chapters"], checks = select_evidence(guide, data)
    if checks and payload["mode"] == "learn" and (turn or payload.get("intent") == "chat"):
        data["turn"] = {**turn, "rule_checks": list(checks)}
    if not turn and not code and payload["mode"] == "learn" and payload.get("intent") == "chat":
        if follow_up := code_follow_up(payload):
            data["turn"] = {**(data.get("turn") or {}), "follow_up": follow_up}
    # Signed, server-built metadata for validation and FAQ caching. Never sent to a model.
    spec = guide.profile.local_check
    data["controls"] = {
        "entrypoints": list(guide.entrypoints),
        "public_faq": payload["question"].strip().casefold()
        in {text.casefold() for text in guide.profile.faq},
        "steps_field": spec.steps_field if spec else None,
    }
    if spec and guide.profile.grid and guide.profile.grid.empty != ".":
        data["controls"]["empty_cell"] = guide.profile.grid.empty
    return data


def check_reply(guide: Guide, payload: dict, reply: dict) -> dict:
    """An approved fragment can still fail a deterministic check. Never expose a broken patch."""
    if reply.get("kind") != "snippet":
        return {key: value for key, value in reply.items() if key != "edit"}
    example = reply.get("example") or ""
    issue = inspect_python(example, guide, payload.get("character"), snippet=True)
    if not issue and reply.get("edit") is not None:
        issue = inspect_edit(guide, payload, example, reply["edit"])
    if not issue:
        return reply
    return {
        **reply,
        "guided": True,
        "kind": "hint",
        "line": None,
        "example": None,
        "edit": None,
        "goal": None,
        "sources": [],
        "answer": "Я не смог подтвердить исправление и убрал фрагмент. " + issue.message,
    }
