from __future__ import annotations

import pytest

from app.features.flow_diagnostics.enums import DiagnosticSeverity
from app.features.flow_diagnostics.rules.http import (
    evaluate_error_success_status_mismatch,
    evaluate_failed_http_completion,
    evaluate_missing_request_completion,
)


@pytest.mark.parametrize(
    ("completion", "http_status_code", "expected_severity"),
    [
        ({"event_phase": "failed"}, None, DiagnosticSeverity.ERROR),
        ({"status": "failed"}, None, DiagnosticSeverity.ERROR),
        ({"status": "error"}, None, DiagnosticSeverity.ERROR),
        ({"event_phase": "completed"}, 404, DiagnosticSeverity.WARNING),
        ({"event_phase": "completed"}, 500, DiagnosticSeverity.ERROR),
    ],
)
def test_failed_http_completion_triggers(
    completion: dict[str, str],
    http_status_code: int | None,
    expected_severity: DiagnosticSeverity,
) -> None:
    completion = {"event_id": "completion-1", **completion}

    item = evaluate_failed_http_completion(
        request={"completion_event_id": "completion-1"},
        timeline=[completion],
        http_status_code=http_status_code,
    )

    assert item is not None
    assert item.rule_id == "http.failed_completion"
    assert item.severity is expected_severity
    assert item.evidence_references[0].record_id == "completion-1"


def test_failed_http_completion_does_not_trigger_for_success() -> None:
    item = evaluate_failed_http_completion(
        request={"completion_event_id": "completion-1"},
        timeline=[
            {
                "event_id": "completion-1",
                "event_phase": "completed",
                "status": "completed",
            }
        ],
        http_status_code=204,
    )

    assert item is None


@pytest.mark.parametrize(
    ("request_data", "timeline"),
    [
        ({}, [{"event_id": "completion-1", "event_phase": "failed"}]),
        ({"completion_event_id": "missing"}, []),
    ],
)
def test_failed_http_completion_requires_selected_timeline_event(
    request_data: dict[str, str],
    timeline: list[dict[str, str]],
) -> None:
    assert evaluate_failed_http_completion(
        request=request_data,
        timeline=timeline,
        http_status_code=500,
    ) is None


def test_missing_request_completion_triggers_when_only_start_exists() -> None:
    item = evaluate_missing_request_completion(
        request={"start_event_id": "start-1"}
    )

    assert item is not None
    assert item.rule_id == "http.missing_request_completion"
    assert item.severity is DiagnosticSeverity.WARNING
    assert item.evidence_references[0].record_id == "start-1"


@pytest.mark.parametrize(
    "request_data",
    [
        {"start_event_id": "start-1", "completion_event_id": "completion-1"},
        {"completion_event_id": "completion-1"},
        {},
    ],
)
def test_missing_request_completion_non_triggers(
    request_data: dict[str, str],
) -> None:
    assert evaluate_missing_request_completion(request=request_data) is None


def test_error_success_status_mismatch_triggers_for_explicit_same_event_error() -> None:
    item = evaluate_error_success_status_mismatch(
        request={"completion_event_id": "completion-1"},
        timeline=[{"event_id": "completion-1"}],
        errors=[
            {
                "event_id": "completion-1",
                "error_type": "ValueError",
                "error_message": "bad value",
            }
        ],
        http_status_code=399,
    )

    assert item is not None
    assert item.rule_id == "http.error_success_status_mismatch"
    assert item.severity is DiagnosticSeverity.WARNING
    assert item.evidence_references[0].record_id == "completion-1"


def test_error_success_status_mismatch_ignores_error_for_different_event() -> None:
    item = evaluate_error_success_status_mismatch(
        request={"completion_event_id": "completion-1"},
        timeline=[{"event_id": "completion-1"}],
        errors=[
            {
                "event_id": "other-event",
                "error_type": "ValueError",
                "error_message": "bad value",
            }
        ],
        http_status_code=200,
    )

    assert item is None


@pytest.mark.parametrize(
    "error",
    [
        {"event_id": "completion-1", "has_error": True},
        {"event_id": "completion-1", "error_type": "ValueError"},
        {"event_id": "completion-1", "error_message": "bad value"},
    ],
)
def test_error_success_status_mismatch_requires_explicit_error_fields(
    error: dict[str, object],
) -> None:
    item = evaluate_error_success_status_mismatch(
        request={"completion_event_id": "completion-1"},
        timeline=[{"event_id": "completion-1"}],
        errors=[error],
        http_status_code=200,
    )

    assert item is None


def test_error_success_status_mismatch_does_not_trigger_for_error_status() -> None:
    item = evaluate_error_success_status_mismatch(
        request={"completion_event_id": "completion-1"},
        timeline=[{"event_id": "completion-1"}],
        errors=[
            {
                "event_id": "completion-1",
                "error_type": "ValueError",
                "error_message": "bad value",
            }
        ],
        http_status_code=400,
    )

    assert item is None


def test_error_success_status_mismatch_requires_completion_event() -> None:
    item = evaluate_error_success_status_mismatch(
        request={},
        timeline=[],
        errors=[
            {
                "event_id": "completion-1",
                "error_type": "ValueError",
                "error_message": "bad value",
            }
        ],
        http_status_code=200,
    )

    assert item is None
