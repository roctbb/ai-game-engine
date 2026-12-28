from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from shared.kernel.replay import ReplayTiming

if TYPE_CHECKING:
    from execution.domain.model import Run


COMPACT_RESULT_PAYLOAD_KEYS = frozenset(
    {
        "status",
        "tie_resolution",
        "score",
        "scores",
        "placement",
        "placements",
        "winner",
        "winners",
        "metrics",
        "match_participants",
        "participants",
        "replay_frame_count",
        "replay_holds",
        "code_error",
        "error",
    }
)


def compact_result_payload(payload: dict[str, object] | None) -> dict[str, object] | None:
    if not isinstance(payload, dict):
        return None
    return {key: value for key, value in payload.items() if key in COMPACT_RESULT_PAYLOAD_KEYS}


def _first_code_error(events: object) -> dict[str, object] | None:
    """One line for the attempt list. The full traceback stays in the replay."""
    if not isinstance(events, list):
        return None
    for event in events:
        if not isinstance(event, dict) or event.get("type") not in ("bot_error", "compile_error", "runtime_error"):
            continue
        message = event.get("message")
        if not isinstance(message, str) or not message.strip():
            continue
        line = event.get("line")
        return {
            "message": message.strip().splitlines()[-1][:240],
            "line": line if type(line) is int and line > 0 else None,
        }
    return None


def result_summary_from_payload(
    payload: dict[str, object] | None, *, single_task: bool = False
) -> dict[str, object] | None:
    if payload is None:
        return None
    compact = compact_result_payload(payload)
    if compact is None:
        return None
    compact.pop("code_error", None)
    if single_task and (error := _first_code_error(payload.get("events"))):
        compact["code_error"] = error
    frames = payload.get("frames")
    if isinstance(frames, list) and frames:
        compact["replay_frame_count"] = len(frames)
        compact.pop("replay_holds", None)
        holds = []
        for i, item in enumerate(frames):
            frame = item.get("frame") if isinstance(item, dict) else None
            extra = frame.get("replay_hold_ms") if isinstance(frame, dict) else None
            if type(extra) is int and 0 < extra <= 2000:
                holds.append([i, extra])
        if holds:
            compact["replay_holds"] = holds
    elif "replay_frame_count" not in compact:
        compact["replay_frame_count"] = 1
    return compact


def replay_timing(run: Run, frame_ms: int) -> ReplayTiming:
    summary = run.result_summary or result_summary_from_payload(run.result_payload) or {}
    count = summary.get("replay_frame_count")
    if type(count) is not int or count < 1:
        count = 1
    holds = []
    raw = summary.get("replay_holds")
    if isinstance(raw, list):
        for pair in raw:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                continue
            index, extra = pair
            if (type(index) is int and type(extra) is int and 0 <= index < count
                    and 0 < extra <= 2000 and (not holds or index > holds[-1][0])):
                holds.append((index, extra))
    return ReplayTiming(count, frame_ms, tuple(holds))


def longest_replay(runs: Iterable[Run], frame_ms: int) -> ReplayTiming:
    return max(
        (replay_timing(run, frame_ms) for run in runs),
        key=lambda timing: timing.duration_ms,
        default=ReplayTiming(1, frame_ms),
    )
