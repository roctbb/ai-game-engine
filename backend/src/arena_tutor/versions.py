"""Private, editor-scoped comparison of the files attached to two questions."""

import ast
import hmac
import json
from dataclasses import dataclass
from typing import Literal

Relation = Literal["same", "same_tree", "changed"]


def _tag(key: bytes, value: str) -> str:
    return hmac.digest(key, value.encode(), "sha256").hex()


def _finding(inspection: dict | None) -> dict | None:
    # Only structured facts from the server's static check. The message may
    # contain names from the source, so never persist it or an editor-supplied log.
    if not inspection:
        return None
    line, reason = inspection.get("line"), inspection.get("reason")
    if type(line) is not int or line < 1 or not reason:
        return None
    fact = {"line": line, "reason": reason}
    if reason == "arity" and type(inspection.get("given")) is int:
        fact["given"] = inspection["given"]
    return fact


@dataclass(frozen=True, repr=False)
class DraftVersion:
    """Request-local only. Only record() may be written to the history table."""

    _key: bytes
    _text: str
    _tags: dict[str, str]

    def _prefix(self, line: int) -> str | None:
        # A match certifies only the text through this line, never the state of
        # a later definition or the result of a particular run.
        lines = self._text.split("\n", line)
        if line <= len(lines):
            return _tag(self._key, "prefix:" + "\n".join(lines[:line]))
        return None

    def record(self, inspection: dict | None = None) -> dict:
        if fact := _finding(inspection):
            return {**self._tags, "finding": fact, "prefix": self._prefix(fact["line"])}
        return self._tags.copy()

    def compare(self, previous: dict | None) -> dict:
        relation = compare_marks(previous, self._tags)
        if not relation or not previous:
            return {}
        evidence: dict = {"draft_relation": relation}
        if fact := _finding(previous.get("finding")):
            if (
                relation == "changed"
                and previous.get("prefix")
                and previous["prefix"] == self._prefix(fact["line"])
            ):
                fact["unchanged_through"] = fact["line"]
            evidence["prior_inspection"] = fact
        return evidence


def draft_version(
    code: str | None,
    *,
    source: str | None,
    secret: str,
    subject: str,
    game_id: str,
    lobby_id: str | None,
    slot: str,
    character: str | None,
) -> DraftVersion | None:
    """Compare the submitted file, which may be ahead of autosave."""
    if source not in {"draft", "local_check"} or code is None or not secret:
        return None
    scope = json.dumps(
        ["arena-draft-v1", subject, game_id, lobby_id, slot, character], separators=(",", ":")
    )
    key = hmac.digest(secret.encode(), scope.encode(), "sha256")
    text = code.replace("\r\n", "\n").replace("\r", "\n")
    tags = {"scope": _tag(key, "scope"), "text": _tag(key, "text:" + text)}
    try:
        # Ignore positions and comments, but detect when code was commented out.
        tree = ast.dump(ast.parse(text), include_attributes=False)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        pass  # Unfinished code can still be compared as text.
    else:
        tags["tree"] = _tag(key, "tree:" + tree)
    return DraftVersion(key, text, tags)


def compare_marks(previous: dict | None, current: dict | None) -> Relation | None:
    if not previous or not current or not previous.get("scope"):
        return None
    if (
        previous["scope"] != current.get("scope")
        or not previous.get("text")
        or not current.get("text")
    ):
        return None
    if previous["text"] == current["text"]:
        return "same"
    if previous.get("tree") and previous["tree"] == current.get("tree"):
        return "same_tree"
    return "changed"
