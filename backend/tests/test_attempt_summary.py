from execution.domain.result_payload import compact_result_payload, result_summary_from_payload


def test_attempt_list_includes_only_first_exception_without_traceback():
    payload = {
        "events": [
            {"type": "print", "message": "ignored"},
            {"type": "bot_error", "line": 3, "message": "Traceback\nIndexError: list index out of range"},
            {"type": "bot_error", "line": 7, "message": "later"},
        ],
        "frames": [{}, {}],
    }
    summary = result_summary_from_payload(payload, single_task=True)
    assert compact_result_payload(summary) == {
        "code_error": {"message": "IndexError: list index out of range", "line": 3},
        "replay_frame_count": 2,
    }
    assert result_summary_from_payload(payload) == {"replay_frame_count": 2}


def test_attempt_error_is_bounded_and_tolerates_legacy_data():
    payload = {"events": [None, {"type": "compile_error", "message": "x" * 800, "line": -1}]}
    summary = result_summary_from_payload(payload, single_task=True)
    assert summary["code_error"] == {"message": "x" * 240, "line": None}
    assert "code_error" not in result_summary_from_payload({"events": {}}, single_task=True)
